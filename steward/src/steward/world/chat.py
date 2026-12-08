"""Operator chat with the World Harness and the robots' Ego Harnesses.

Each console message goes to one harness (``world`` or ``robot``) and runs one
``dsh --profile <profile> --json`` process in that harness's own DSH home. The first turn opens a
Session; later turns pass ``--session-id`` so each harness keeps its own conversation. A
``--patch`` overlay points the harness's provider at this host's World Control API or at the
robot's Ego API. Progress is read from the NDJSON run events and kept as one transcript that the
console polls.

A robot turn takes exclusive control of the robot through the Ego API first (stopping the running
skill and pausing other clients such as the scripted shuttle) and releases it when the turn ends.
The Ego Harness keeps its robot-only tool set and empty workspace; the operator's words are its
only extra input.
"""

from __future__ import annotations

from steward.session_skills import SkillCatalog, available_items
from steward.assembly_profile import enabled as _assembly_enabled, harness_environment

import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from steward.ego.identity import EgoIdentity, EgoTarget
from steward.ego.skill_catalog import PUBLIC_SKILLS
from steward.embodiments import EMBODIMENTS
from steward.net import HttpError, call
from steward.world.preferences import OperatorPreferences
from steward.world.thinking import session_skill_arguments, session_skill_calls

WORLD_BRIEF = (
    "你是 Steward 的 World Harness 操作员助手。一个世界仿真正在运行（机器人正在执行任务），"
    "操作员会用自然语言要求对 World State 做运行中的增量修改：移动、添加或删除物体与家具。\n"
    "规则：先用 world_scene 查看当前实体 id 与位置，再用 world_edit 执行修改；"
    "需要新物体时用 asset_search 选资产；不要启动、停止或重载 episode，不要读写文件或运行 shell 命令。"
    "world_edit 被拒绝时（例如穿模、物体正被机器人拿着），说明原因并给出可行的替代方案。"
    "完成后用一两句中文说明做了什么。\n\n操作员请求："
)

_STEWARD_BODY_BRIEF = (
    "本体：你是 Steward 单手移动厨房机器人——平面底盘、升降柱、直线伸出臂，只有一个平行爪。"
    "规划动作和写 run_code 时必须充分利用这一只手：能用手完成的拿、放、拧、翻、对准、固定都要主动做，"
    "不要只导航观察而不动手；同一只手串行处理的多个步骤写进同一个程序循环里做完。\n"
)

_ROBOT_CONTROL_BRIEF = (
    "操作员通过控制台给你下达新任务；在这一轮对话期间你独占控制机器人，"
    "原来的后台任务会暂停，等你这一轮结束后再继续。\n"
)

if _assembly_enabled():
    ROBOT_BRIEF_BODY = (
        "做法：先用 ego_state 看看你已经知道哪些物体；找不到或不确定时用 ego_explore 环顾，或导航靠近观察。"
        "按物体的 role 理解操作员说的「餐边柜」「柜子」「咖啡杯」等指称：role 是结合整个场景推断出的用途标签，"
        "category 只是单个视角下最像的类别，局部视角下家具和相似餐具容易混淆。"
        "每个动作先用 ego_predict 得到收据，风险超限就先靠近观察再预测，然后用 skill_run 执行；"
        "组装带螺丝孔的零件时，先看 ego_state / ego_observe 的 screwHoles（相机看到的为 observed，否则是类别先验）；"
        "place 要对准螺丝孔：把零件放到对应本体上（on=本体），或放到桌面上并设 alignTo=本体；"
        "多组孔用 hole 指定族（如 wing / gear / wheel_0）；不要靠手估 offset 碰运气。"
        "组装顺序：一次只装一个零件——摆准并立刻用螺丝和螺丝刀拧紧固定，确认后再装下一个；"
        "不要先堆齐所有零件再统一拧螺丝。"
        "电动螺丝刀桌上是横放的；拧螺丝前先把它立起来（刀头朝下、机身竖直），对准螺丝孔自上而下拧，"
        "不要横着拿着刀头去顶螺丝；立起可用 place 的 roll=π/2（或先放下再按竖直姿态拿起）。"
        "装配汽车时先把车身侧面立起，让该侧轮位螺丝孔朝上（可用 place 的 roll=π/2 翻侧）；"
        "放每个轮子前先看清该侧车身 screwHoles 的位置，place 时把轮子中央孔精确对准车身孔，"
        "再把一颗螺丝插入孔中并用立起的螺丝刀拧紧，确认后再装下一个轮子；一侧装完再翻到另一侧同样操作。"
        "执行后用 ego_state 自查结果。宣布完成之前，如果任务要求结果和某个参照图或参照物一致（例如按盒盖图案拼图），"
        "必须用独立证据核对最终状态：把摆好的排列合成图或逐块 ego_match_face 得分与参照比较，相关系数要明显高于随机排列，"
        "达不到就继续修正或调用 reflect，不要只数格位是否占满、正反面是否朝上。完成或无法完成时，用一两句中文向操作员汇报。\n"
        "新视角生成通过 rgbd-video-gen 或 novelanything skill 及其工具调用；明确指定模型时不得替换。"
        "模型输入输出保存在机器人工作空间 inputs/outputs；使用工具返回的真实路径和 local_manifest_path，勿猜文件名。"
        "运动过程取证先用 ego_rgb_recording_start 按要求fps录制 head_camera RGB，运动结束后用 ego_rgb_recording_stop；"
        "录制按仿真时钟采样，不用重复快照模拟帧率。成功后用 rgbd_video_gen_prepare_recording 或"
        " novelanything_prepare_gripper_view 准备输入，位姿来自机器人里程计、编码器和标定。"
        "机器人现有 head_camera 与 wide_camera 的布局和感知分工保持原样；生成的 RGBD 是预测，不是真实传感器观测。\n"
        "不要反复试错：ego_predict 的 issues 里给出建议时（例如「原地放下」的参数）先照做；同一个目标连续 3 次预测都不可行，"
        "或同一个技能失败 2 次，就停止尝试并调用 report_problem，然后向操作员说明。遇到工具报错或异常且无法绕过时，同样调用 report_problem。"
        "报告前先回看你自己这一轮的工具调用记录做诊断：哪个技能或预测失败、报错原文、重复了几次、失败时你在哪里、"
        "和 blockers、不确定度、Ego State 里缺失或重复的物体有什么关系；报告里写清你要达成的目标、卡在哪一步、"
        "诊断出的原因和依据、已经尝试过什么、需要操作员做什么。\n"
        "感知给物体起的名字不一定是操作员的叫法：分割网络按外观命名（印着图案的盒子可能叫 picture），分类器只认识它有形状先验的类别。"
        "找不到指令里的物体、或一步失败时，先对照指令里的描述（大小、颜色、位置、和其他物体的关系）想一想是不是认错了物体，"
        "用 ego_candidates 传入指令里的名字和大小找出可能的对象，核实后用 ego_annotate 改正。"
        "感知也可能留下根本不存在的物体：ego_state 里标着 unsupported 的物体悬在空中、下面没有任何东西托着，或者嵌在别的物体里，"
        "这在物理上不可能。遇到这种物体，先别拿它做计划，走到能看清它所在位置的地方，用 ego_observe 再看几次（必要时换个角度）；"
        "重新看到了，就以新的观测为准；它所在的位置已经清楚可见、却一直感知不到（lastSeenAgoS 一直在增长），"
        "就用 ego_forget 把它从 Ego State 删除，reason 里写明它为什么不合理、你是怎样复查的。\n"
        "机器人工具或程序失败后，你会收到一条【反思】消息，里面有原始指令、之前的失败、失败归类和相关物体的证据；"
        "同类失败再次出现或多次反思仍受阻时，收到的是【深度反思】，还附有场景摘要；连续多个程序没有反思时，会收到【阶段回顾】。"
        "【反思】和【阶段回顾】逐条回答，每条一句话；【深度反思】先在思考中充分推敲（先宏观：任务、场景和指令的措辞；再微观：物理原因；"
        "最后是方法和效率），再分层逐条作答。回答完再决定下一步。没有工具报错、但结果和目标不符或一直没有进展时，"
        "在程序里调用 reflect 描述困难并打印返回的问题；认为做不到、或想改用低于指令要求的做法（例如不按图案对位）之前，"
        "也先调用 reflect 深度反思，核实这个结论的依据没有被你自己的动作改变（例如参照物被压住或翻面）。\n"
        "先想清楚为什么不可行：预测结果的 blockers 列出挡路的物体；如果是可搬动的（movable，例如椅子），"
        "先把它搬到 parkAt 给出的不碍事位置，再重新预测原来的动作；不可搬动的障碍才需要换做法或报告。\n"
        "放下任何东西之前（放置、暂放、倾倒、放回腾空的容器、搬开挡路的物体），先想它对后面的动作有什么影响："
        "列出剩下的步骤各要用哪块台面或地面、要多大地方（主要的工作区、倒出的东西摊开的范围、之后还要放下的容器和盖子），"
        "按 ego_state 里的尺寸和位置先给它们分好地方，再决定这一次放在哪里。暂时不用的东西靠边、靠角、彼此挨紧，占地越少越好，"
        "把最大的一块连续空白留给主要工作；倾倒时让倒出的范围偏向一侧，给之后要放下的容器留出位置。"
        "台面确实放不下时可以放到地面：放在墙角或贴墙，避开家具前面的停靠位和机器人要走的路线（预测给出的 parkAt 就是这样的位置）。"
        "放下后用 ego_state 核实剩下的地方还够后面的步骤用；不够就先挪开刚放的东西，不要把后面的东西硬塞进去。"
        "这条对任何任务都适用：选位置时既看这一步能不能做成，也看会不会妨碍之后的动作。\n"
        "工具都在 run_code 程序里调用。每个程序结束后你都要停下来思考，这段时间机器人原地不动，思考越多任务越慢，所以：\n"
        "一个程序完成一整段工作：用循环处理一组物体（例如逐个拿起、检查、放好），每一轮从 ego_state 或上一步的结果里取得这一轮的参数"
        "（下一个物体、目标位置、备选的做法），每一步检查预测和技能结果；程序能判断的情况（换备选位置、跳过已完成的物体、重试一次）"
        "在程序里处理，只有需要你重新判断时才打印原因并结束程序。不要每个动作单独调用一次 run_code，也不要为同一段工作反复生成相似的程序；"
        "长的循环可以把 timeoutMs 设到上限。\n"
        "程序里声明的函数和变量会留在内存里，同一轮对话的后续程序可以直接用：第一次把常用操作写成函数（导航、预测并执行、坐标换算、比对图案），"
        "之后直接调用，不要重写。函数用 function 声明或赋给 var 变量；一次性的变量放进 { ... } 块里，避免重复声明 const 或 let 报错。"
        "操作员发来新消息后内存会清空，用 typeof 检查，不存在再定义。\n"
        "数值计算、颜色比对和坐标换算都写进程序里算，只打印结论；不要把颜色网格或大量坐标打印出来，再在思考里逐个比较或心算。"
        "思考和回复都要简短：只写决定和关键依据，不复述工具结果、之前的计划或指令；程序的 description 用一句话。\n"
        "任务没有现成技能能直接完成时（例如需要比对图案、按图摆放许多物体），先用 capability_list 查你以前保存的能力："
        "有合适的 recipe 就直接用 capability_get 取出来运行（code 是以 tools 和 args 为参数的 async 函数体："
        "var AsyncFunction = (async () => {}).constructor; var run = new AsyncFunction('tools', 'args', cap.code); "
        "await run(tools, {...})，不要重写它）；没有就自己写程序，把 ego_inspect（看清物体顶面）、"
        "ego_match_face（找出物体的图案在参考图上的位置和转向；机器人会记住看到过的物体顶面，先走到能看清所有物体的地方，再一次传入全部物体比对；小物体的图案要走近才看得清："
        "ego_inspect 结果的 sourcePx 是顶面在相机图像里的像素宽，带 detailHint 时说明还不够清楚并给出要走到多近，"
        "先按提示走近再看、再比对，不要用看不清的图案硬配；图案比对用 ego_match_face 时把 px 提到 24–32（上限 32），"
        "让相机分辨率真正用到匹配上；卡片、拼图块、照片这类扁平物体可能背面朝上，背面通常是均匀的单一颜色，"
        "判断正反面用 ego_inspect 的 plain（true）或 interiorColors（约 20 以下即背面硬纸板）；"
        "不要用 spread / interiorSpread——桌面光照会让单色背面的 RGB 标准差达到 25–35，看起来像有图案；"
        "拼图块挨着时边缘格还会混进邻块颜色；"
        "判断前先把互相压着的摊开、再走近看清，判定背面朝上的用 place 的 flip 翻过来再比对，侧放用 place 的 roll=π/2）、ego_annotate（标注你认出的物体类别与可供性）"
        "和 ego_predict / skill_run 组合起来，并尽量复用已有的 skill。做成之后用 capability_save 保存："
        "把每个能用在别的物体上的操作存成 skill（例如把一堆物体摊开、把扁平物体翻成正面、按网格摆放），"
        "再存一个只负责组合这些 skill 的 recipe；物体 id、位置和尺寸都放进参数，做不到预期结果时让代码抛出错误。"
        "任务结束前整理一次能力库：删掉被更通用的版本取代的、重复的和标为 deprecated 的能力。\n\n"
    )
else:
    ROBOT_BRIEF_BODY = (
        "做法：先用 ego_state 看看你已经知道哪些物体；找不到或不确定时用 ego_explore 环顾，或导航靠近观察。"
        "按物体的 role 理解操作员说的「餐边柜」「柜子」「咖啡杯」等指称：role 是结合整个场景推断出的用途标签，"
        "category 只是单个视角下最像的类别，局部视角下家具和相似餐具容易混淆。"
        "每个动作先用 ego_predict 得到收据，风险超限就先靠近观察再预测，然后用 skill_run 执行；"
        "组装带螺丝孔的零件时，先看 ego_state / ego_observe 的 screwHoles（相机看到的为 observed，否则是类别先验）；"
        "摆放或翻侧零件后，必须用 ego_screw_holes 读出世界系孔位；只有 tipSource=observed 且 holesFaceUp 才可信"
        "（place 的 wristRoll 不能当朝上证据，相机会刷新 tip）。holesFaceUp 为 false 时先 place roll=±π/2 再查，"
        "不要去拿下一个零件。place 要对准螺丝孔：把零件放到对应本体上（on=本体），"
        "或放到桌面上并设 alignTo=本体；多组孔用 hole 指定族（如 wing / gear / wheel_0）；不要靠手估 offset。"
        "装到螺丝孔朝侧面的本体上时，ego_predict 会拒绝，直到本体孔朝上。"
        "组装顺序：一次只装一个零件——摆准并立刻用螺丝和螺丝刀拧紧固定，确认后再装下一个；"
        "不要先堆齐所有零件再统一拧螺丝。"
        "把螺丝插入孔用 insert_screw_into_hole（手持 toy_screw，on=带孔零件，可选 hole / maxAttempts）："
        "pick 之后必须先 ego_observe / ego_screw_holes 到 tipSource=observed，分清尖头与螺丝帽；"
        "未观测 tip 时 ego_predict 会拒绝（否则会把未知朝向当成已竖直）。"
        "技能在手里按 tip 把螺丝立成尖端朝下再对准孔放下，松手后稍停并先抬起再回撤，避免碰倒；"
        "再感知确认是否竖直入孔、螺丝帽朝上；若倒了或未入孔会重新拿起再放，直到成功或次数用尽。"
        "拧紧已入孔的螺丝用 drive_screw（target=该螺丝）：须先 insert_screw_into_hole（或等价的尖端朝下 place）把螺丝插好，"
        "再 ego_observe / ego_screw_holes 确认 tipSource=observed 且螺丝竖直入孔；然后 pick 电动螺丝刀"
        "（刀平放且刀身尽量平行靠近机器人的桌边，从侧面抓让刀身横过夹爪；不要端对抓，也不要先 place roll 立刀），"
        "直接 drive_screw 让技能腕滚转刀头朝下按下。"
        "若 drive_screw 报 shaft along the gripper reach，放下并把刀身改成平行近边后再侧面 pick。"
        "侧躺的螺丝也必须让螺杆横过夹爪再 insert；若预测报 shaft along the gripper reach，先放下再直立抓取，"
        "不要反复 place roll=±π/2（端对抓时腕滚转只会自旋，放下后仍横躺）。"
        "技能会把刀身转到侧向再 roll 立起（必须刀头朝下；单靠 roll 立不起来），对准螺丝帽按下拧紧，刀留在手里。"
        "螺丝未竖直入孔或 tip 未观测确认时 ego_predict 会拒绝。不要用普通 place 代替 insert_screw_into_hole，也不要用 place 代替拧紧。"
        "装配汽车时把车身放到桌上：place 会强制/自动 roll=±π/2 使侧孔朝上；摆好后必须用 ego_screw_holes 确认 "
        "holesFaceUp。在车身孔朝上之前，ego_predict 会拒绝 pick 车轮。车轮中央是通孔（through）：平放轴线竖直即可"
        "从上插入，facing 读到 down 也不必 flip 轮子。装每个轮：先 insert_screw_into_hole 把螺丝尖端朝下插入轮子中央孔"
        "（on=轮，勿 flip/横放）；ego_predict 会拒绝非竖直插入。"
        "再把带螺丝的轮子对准车身孔 place（alignTo/hole），然后用立起的螺丝刀拧紧；一侧装完再翻到另一侧同样操作。"
        "执行后用 ego_state 自查结果。宣布完成之前，如果任务要求结果和某个参照图或参照物一致（例如按盒盖图案拼图），"
        "必须用独立证据核对最终状态：把摆好的排列合成图或逐块 ego_match_face 得分与参照比较，相关系数要明显高于随机排列，"
        "达不到就继续修正或调用 reflect，不要只数格位是否占满、正反面是否朝上。完成或无法完成时，用一两句中文向操作员汇报。\n"
        "新视角生成通过 rgbd-video-gen 或 novelanything skill 及其工具调用；明确指定模型时不得替换。"
        "模型输入输出保存在机器人工作空间 inputs/outputs；使用工具返回的真实路径和 local_manifest_path，勿猜文件名。"
        "运动过程取证先用 ego_rgb_recording_start 按要求fps录制 head_camera RGB，运动结束后用 ego_rgb_recording_stop；"
        "录制按仿真时钟采样，不用重复快照模拟帧率。成功后用 rgbd_video_gen_prepare_recording 或"
        " novelanything_prepare_gripper_view 准备输入，位姿来自机器人里程计、编码器和标定。"
        "机器人现有 head_camera 与 wide_camera 的布局和感知分工保持原样；生成的 RGBD 是预测，不是真实传感器观测。\n"
        "不要反复试错：ego_predict 的 issues 里给出建议时（例如「原地放下」的参数）先照做；同一个目标连续 3 次预测都不可行，"
        "或同一个技能失败 2 次，就停止尝试并调用 report_problem，然后向操作员说明。遇到工具报错或异常且无法绕过时，同样调用 report_problem。"
        "报告前先回看你自己这一轮的工具调用记录做诊断：哪个技能或预测失败、报错原文、重复了几次、失败时你在哪里、"
        "和 blockers、不确定度、Ego State 里缺失或重复的物体有什么关系；报告里写清你要达成的目标、卡在哪一步、"
        "诊断出的原因和依据、已经尝试过什么、需要操作员做什么。\n"
        "感知给物体起的名字不一定是操作员的叫法：分割网络按外观命名（印着图案的盒子可能叫 picture），分类器只认识它有形状先验的类别。"
        "找不到指令里的物体、或一步失败时，先对照指令里的描述（大小、颜色、位置、和其他物体的关系）想一想是不是认错了物体，"
        "用 ego_candidates 传入指令里的名字和大小找出可能的对象，核实后用 ego_annotate 改正。"
        "感知也可能留下根本不存在的物体：ego_state 里标着 unsupported 的物体悬在空中、下面没有任何东西托着，或者嵌在别的物体里，"
        "这在物理上不可能。遇到这种物体，先别拿它做计划，走到能看清它所在位置的地方，用 ego_observe 再看几次（必要时换个角度）；"
        "重新看到了，就以新的观测为准；它所在的位置已经清楚可见、却一直感知不到（lastSeenAgoS 一直在增长），"
        "就用 ego_forget 把它从 Ego State 删除，reason 里写明它为什么不合理、你是怎样复查的。\n"
        "机器人工具或程序失败后，你会收到一条【反思】消息，里面有原始指令、之前的失败、失败归类和相关物体的证据；"
        "同类失败再次出现或多次反思仍受阻时，收到的是【深度反思】，还附有场景摘要；连续多个程序没有反思时，会收到【阶段回顾】。"
        "【反思】和【阶段回顾】逐条回答，每条一句话；【深度反思】先在思考中充分推敲（先宏观：任务、场景和指令的措辞；再微观：物理原因；"
        "最后是方法和效率），再分层逐条作答。回答完再决定下一步。没有工具报错、但结果和目标不符或一直没有进展时，"
        "在程序里调用 reflect 描述困难并打印返回的问题；认为做不到、或想改用低于指令要求的做法（例如不按图案对位）之前，"
        "也先调用 reflect 深度反思，核实这个结论的依据没有被你自己的动作改变（例如参照物被压住或翻面）。\n"
        "先想清楚为什么不可行：预测结果的 blockers 列出挡路的物体；如果是可搬动的（movable，例如椅子），"
        "先把它搬到 parkAt 给出的不碍事位置，再重新预测原来的动作；不可搬动的障碍才需要换做法或报告。\n"
        "放下任何东西之前（放置、暂放、倾倒、放回腾空的容器、搬开挡路的物体），先想它对后面的动作有什么影响："
        "列出剩下的步骤各要用哪块台面或地面、要多大地方（主要的工作区、倒出的东西摊开的范围、之后还要放下的容器和盖子），"
        "按 ego_state 里的尺寸和位置先给它们分好地方，再决定这一次放在哪里。暂时不用的东西靠边、靠角、彼此挨紧，占地越少越好，"
        "把最大的一块连续空白留给主要工作；倾倒时让倒出的范围偏向一侧，给之后要放下的容器留出位置。"
        "台面确实放不下时可以放到地面：放在墙角或贴墙，避开家具前面的停靠位和机器人要走的路线（预测给出的 parkAt 就是这样的位置）。"
        "放下后用 ego_state 核实剩下的地方还够后面的步骤用；不够就先挪开刚放的东西，不要把后面的东西硬塞进去。"
        "这条对任何任务都适用：选位置时既看这一步能不能做成，也看会不会妨碍之后的动作。\n"
        "工具都在 run_code 程序里调用。每个程序结束后你都要停下来思考，这段时间机器人原地不动，思考越多任务越慢，所以：\n"
        "一个程序完成一整段工作：用循环处理一组物体（例如逐个拿起、检查、放好），每一轮从 ego_state 或上一步的结果里取得这一轮的参数"
        "（下一个物体、目标位置、备选的做法），每一步检查预测和技能结果；程序能判断的情况（换备选位置、跳过已完成的物体、重试一次）"
        "在程序里处理，只有需要你重新判断时才打印原因并结束程序。不要每个动作单独调用一次 run_code，也不要为同一段工作反复生成相似的程序；"
        "长的循环可以把 timeoutMs 设到上限。\n"
        "程序里声明的函数和变量会留在内存里，同一轮对话的后续程序可以直接用：第一次把常用操作写成函数（导航、预测并执行、坐标换算、比对图案），"
        "之后直接调用，不要重写。函数用 function 声明或赋给 var 变量；一次性的变量放进 { ... } 块里，避免重复声明 const 或 let 报错。"
        "操作员发来新消息后内存会清空，用 typeof 检查，不存在再定义。\n"
        "数值计算、颜色比对和坐标换算都写进程序里算，只打印结论；不要把颜色网格或大量坐标打印出来，再在思考里逐个比较或心算。"
        "思考和回复都要简短：只写决定和关键依据，不复述工具结果、之前的计划或指令；程序的 description 用一句话。\n"
        "任务没有现成技能能直接完成时（例如需要比对图案、按图摆放许多物体），先用 capability_list 查你以前保存的能力："
        "有合适的 recipe 就直接用 capability_get 取出来运行（code 是以 tools 和 args 为参数的 async 函数体："
        "var AsyncFunction = (async () => {}).constructor; var run = new AsyncFunction('tools', 'args', cap.code); "
        "await run(tools, {...})，不要重写它）；没有就自己写程序，把 ego_inspect（看清物体顶面）、"
        "ego_match_face（找出物体的图案在参考图上的位置和转向；机器人会记住看到过的物体顶面，先走到能看清所有物体的地方，再一次传入全部物体比对；小物体的图案要走近才看得清："
        "ego_inspect 结果的 sourcePx 是顶面在相机图像里的像素宽，带 detailHint 时说明还不够清楚并给出要走到多近，"
        "先按提示走近再看、再比对，不要用看不清的图案硬配；图案比对用 ego_match_face 时把 px 提到 24–32（上限 32），"
        "让相机分辨率真正用到匹配上；卡片、拼图块、照片这类扁平物体可能背面朝上，背面通常是均匀的单一颜色，"
        "判断正反面用 ego_inspect 的 plain（true）或 interiorColors（约 20 以下即背面硬纸板）；"
        "不要用 spread / interiorSpread——桌面光照会让单色背面的 RGB 标准差达到 25–35，看起来像有图案；"
        "拼图块挨着时边缘格还会混进邻块颜色；"
        "判断前先把互相压着的摊开、再走近看清，判定背面朝上的用 place 的 flip 翻过来再比对，侧放用 place 的 roll=π/2）、ego_annotate（标注你认出的物体类别与可供性）"
        "和 ego_predict / skill_run 组合起来，并尽量复用已有的 skill。做成之后用 capability_save 保存："
        "把每个能用在别的物体上的操作存成 skill（例如把一堆物体摊开、把扁平物体翻成正面、按网格摆放），"
        "再存一个只负责组合这些 skill 的 recipe；物体 id、位置和尺寸都放进参数，做不到预期结果时让代码抛出错误。"
        "任务结束前整理一次能力库：删掉被更通用的版本取代的、重复的和标为 deprecated 的能力。\n\n"
    )

ROBOT_FOLLOW_UP = "操作员任务："


def robot_brief(identity: EgoIdentity | None, *, available_native: set[str] | None = None) -> str:
    """Build the first user-message prefix from the selected Ego API's identity and capabilities."""
    if identity is None:
        return ("你是当前连接的机器人。" + _ROBOT_CONTROL_BRIEF
                + "按当前提供的工具和已确认的能力执行任务。\n\n" + ROBOT_FOLLOW_UP)

    label = identity.robot_id.removeprefix("w:")
    skills = tuple(skill for skill in identity.skills if available_native is None or skill in available_native)
    full_body_access = skills == identity.skills
    if (full_body_access and identity.embodiment == "steward-bot" and not identity.arms and identity.prediction
            and identity.head_recording and set(PUBLIC_SKILLS) <= set(skills)):
        return (f"你是家用服务机器人 {label}。" + _ROBOT_CONTROL_BRIEF + _STEWARD_BODY_BRIEF
                + ROBOT_BRIEF_BODY + ROBOT_FOLLOW_UP)

    if full_body_access and identity.embodiment == "phyagent-piper" and identity.prediction and {"pick", "place"} <= set(skills):
        return (
            f"你控制固定在工作台上的 PiPER 机械臂 {label}。" + _ROBOT_CONTROL_BRIEF
            + "先用 ego_observe 和 ego_state 查看物体、左右托盘"
            "及当前夹持状态。机器人左侧是基座坐标的 +y。只用机器人观测中的 e: 对象 ID。"
            "对 pick 使用 target，对 place 使用 on 和可选的托盘坐标 offset。每步先用 ego_predict 检查可行性，"
            "再用 skill_run 执行预测回执。等待技能结果后重新看现场。放置结束调用 ego_verify_placement，"
            "按操作员最新指定的托盘与落点核验。证据不足就补看或报告未知。"
            "若用户改口，查夹持状态，保留已确认的抓取并为最新目标重新预测。"
            "如果控制保持，查看保护事件与本体状态。\n\n" + ROBOT_FOLLOW_UP
        )

    opening = f"你是当前任务的机器人 {label}。" + _ROBOT_CONTROL_BRIEF
    body = EMBODIMENTS.get(identity.embodiment)
    lines = []
    if body is not None:
        lines.append(f"本体：{body['label']}。{body['description']}。")
    if identity.fixed_base and getattr(identity, "fixed_heading", False):
        lines.append("你的底座固定在原地，既不能移动也不能转动：没有导航；每只手臂只能沿它现在朝向的那条线伸缩工作，"
                     "目标要在某只手臂的这条线上，用 arm 参数选那只手臂；相机固定，没有环视（look_around）；"
                     "够不到的物体如实汇报，不要尝试走过去或转过去。")
    elif identity.fixed_base:
        lines.append("你的底座固定在原地，不能移动：没有导航，只能转动手臂、在手臂从这里够得到的范围内工作；"
                     "相机固定、不随手臂转动，没有环视（look_around）；够不到的物体如实汇报，不要尝试走过去。")
    if skills and available_native is None:
        lines.append("当前运行时技能：" + "、".join(skills) + "。")
    if identity.arms:
        lines.append("需要指定手臂时，使用技能支持的 arm 参数，可选值：" + "、".join(identity.arms) + "。")
    if identity.prediction and (available_native is None or any(skill != "look_around" for skill in skills)):
        lines.append("先用 ego_state 了解场景。动作先用 ego_predict 检查，再用 skill_run 执行，完成后核实结果。")
    if identity.head_recording:
        lines.append("任务需要运动录像时，用 ego_rgb_recording_start 和 ego_rgb_recording_stop 录制 head_camera。")
    lines.append("按当前工具的参数和实际能力规划。遇到阻碍时说明尝试和结果。用简短中文汇报。")
    return opening + "\n".join(lines) + "\n\n" + ROBOT_FOLLOW_UP


ROBOT_OWNER = "operator"
TURN_BUDGET_S = 24 * 24 * 3600.0


_CAPABILITY_COMMENT = r"//[^\n]*|/\*[\s\S]*?\*/"
_CAPABILITY_STRING = r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`'''
_CAPABILITY_CALL = re.compile(rf"""
    (?<![\w$.])tools\s*(?:\.\s*(?P<member>[A-Za-z_$][\w$]*)
      |\[\s*(?P<quote>['"])(?P<key>[\w$-]+)(?P=quote)\s*\])\s*\(
    | {_CAPABILITY_COMMENT} | {_CAPABILITY_STRING}
""", re.VERBOSE)
_CAPABILITY_ARG = re.compile(rf"(?P<comment>{_CAPABILITY_COMMENT})|{_CAPABILITY_STRING}|[\w$]+|\S")
_CAPABILITY_SKILL = re.compile(r"""(['"])([a-z][a-z0-9_]*)\1""")


def _prediction_skill(code: str, start: int) -> str | None:
    """Read a literal top-level skill argument without evaluating the program."""
    tokens = (m[0] for m in _CAPABILITY_ARG.finditer(code, start) if m["comment"] is None)
    if next(tokens, None) != "{":
        return None
    depth = 1
    previous = "{"
    for token in tokens:
        if depth == 1 and previous in ("{", ",") and token in ("skill", '"skill"', "'skill'"):
            if next(tokens, None) != ":":
                return None
            value = _CAPABILITY_SKILL.fullmatch(next(tokens, ""))
            return value[2] if value and next(tokens, None) in (",", "}") else None
        if token in ("{", "[", "("):
            depth += 1
        elif token in ("}", "]", ")"):
            depth -= 1
            if depth == 0:
                break
        previous = token
    return None


def _capability_catalog(home: Path | None) -> list[dict]:
    """Read saved program metadata and recognizable direct calls for Console discovery."""
    if home is None:
        return []
    entries = []
    for path in sorted((home / "steward-capabilities").glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(record, dict) or not isinstance(record.get("name"), str) or not record["name"]:
            continue
        metadata = {key: value if isinstance(value := record.get(key), str) else default
                    for key, default in (("name", ""), ("layer", "?"), ("status", "?"),
                                         ("description", ""), ("requires", ""), ("ensures", ""))}
        code = record.get("code")
        tools, skills = {}, {}
        if isinstance(code, str):
            for match in _CAPABILITY_CALL.finditer(code):
                name = match["member"] or match["key"]
                if name is None:
                    continue
                tools[name] = None
                if name == "ego_predict" and (skill := _prediction_skill(code, match.end())):
                    skills[skill] = None
        entry = {**metadata, "tools": list(tools), "skills": list(skills)}
        version = record.get("version")
        if type(version) is int and version > 0:
            entry["version"] = version
        parameters = record.get("parameters")
        if isinstance(parameters, dict) and all(isinstance(description, str) for description in parameters.values()):
            entry["parameters"] = parameters
        entries.append(entry)
    return entries


def capabilities_digest(home: Path | None, *, max_description: int = 120) -> str:
    """A short list of saved capabilities to prepend to the first robot turn, so the model sees
    what it can reuse without calling ``capability_list`` first.

    :param home: the robot's DSH home (``DSH_HOME``); ``None`` or a missing library yields "".
    :param max_description: longest description kept per capability.
    :returns: a Chinese paragraph ending with a blank line, or "" when there is nothing to list."""
    lines = []
    for entry in _capability_catalog(home):
        description = entry["description"]
        if len(description) > max_description:
            description = description[: max_description - 1] + "…"
        lines.append(f"- {entry['name']}（{entry['layer']}，{entry['status']}）：{description}")
    if not lines:
        return ""
    return ("你已保存的能力（本轮开始时的清单；有合适的先用 capability_get 取出来运行，不要重写）：\n"
            + "\n".join(lines) + "\n\n")


def _terminate(proc: subprocess.Popen) -> None:
    """End a harness run and any process it started (its whole process tree)."""
    try:
        if os.name == "nt":  # os.killpg is POSIX-only; taskkill /T takes the launcher cmd and node down together
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=10)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except OSError:  # the run already exited
        pass


def load_env_file(path: Path) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines of a dotenv file; missing files yield no variables."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip().removeprefix("export ").strip()] = value.strip().strip("'\"")
    return out


@dataclass
class ChatConfig:
    """Where the harnesses live. ``robot_home`` / ``ego_api`` may be unset to disable robot chat."""

    dsh: Path
    cwd: Path
    env_file: Path
    world_home: Path | None = None
    robot_home: Path | None = None
    ego_api: str | None = None  # standalone chat clients without a World Host
    timeout_s: float = TURN_BUDGET_S  # wall seconds a turn may run before it is ended
    stop_wait_s: float = 15.0  # how long a stopped turn may take to end before a new task gives up on it


@dataclass
class _RobotTask:
    instruction: str
    original_instruction: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    ended: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class _SessionTools:
    names: frozenset[str]
    prediction_skills: frozenset[str] | None
    read_only: bool
    prediction_choices_reported: bool
    groups: dict[str, str] | None
    invocation: str | None
    turn_id: str
    policy_implementations: tuple[str, ...] = ()

    def prediction_choices(self, supported: list[str]) -> list[str] | None:
        """Return the reported prediction enum for this body, including during motion review."""
        if "ego_predict" not in self.names:
            return []
        if not self.prediction_choices_reported or self.prediction_skills is None:
            return None
        return [skill for skill in supported if skill in self.prediction_skills]

    def skills(self, supported: list[str]) -> list[str]:
        predicts_and_runs = {"ego_predict", "skill_run"} <= self.names
        return [skill for skill in supported
                if ("ego_explore" in self.names if skill == "look_around" else
                    predicts_and_runs and (self.prediction_skills is None or skill in self.prediction_skills))]


@dataclass
class _Agent:
    key: str
    label: str
    profile: str
    home: Path | None
    cwd: Path
    brief: str
    follow_up: str
    patch: Callable[[], str]
    before_turn: Callable[[], None] | None = None
    after_turn: Callable[[], None] | None = None
    on_failure: Callable[[str], None] | None = None
    extra_reason: Callable[[], str | None] | None = None
    session_id: str | None = None
    skill_config: dict | None = None
    rule: dict | None = None
    skill_session_id: str | None = None
    policy_results: dict[str, dict] = field(default_factory=dict)
    busy: bool = False
    turn_error: str | None = None
    cancellation: threading.Event | None = None
    read_only: bool = False
    session_tools: _SessionTools | None = None
    turn_id: str | None = None
    proc: subprocess.Popen | None = None
    cancelled: bool = False
    termination_reason: str | None = None
    intent_revision: str | None = None
    revising: bool = False
    task: _RobotTask | None = None
    # What the harness is waiting on during a busy turn: ``llm`` while the model answers,
    # ``run_code`` / ``tool`` while a tool call is open. Cleared when the turn ends.
    wait_kind: str | None = None
    wait_since: float | None = None
    wait_tool: str | None = None
    wait_detail: str | None = None

    @property
    def last_policy_result(self):
        return next(reversed(self.policy_results.values()), None)

    def has_active_task(self, control: dict) -> bool:
        """An independently running motion still belongs to the parent task after S2 yields."""
        return self.task is not None and (control.get("activeTaskId") == self.task.id or bool(control.get("policyJob")))


@dataclass
class _Entry:
    id: int
    agent: str
    role: str  # user | assistant | tool | error | system
    text: str
    t: float = field(default_factory=time.time)
    tool: str | None = None
    input: object = None
    status: str | None = None
    call_id: str | None = None

    def to_dict(self) -> dict:
        d = {"id": self.id, "agent": self.agent, "role": self.role, "text": self.text, "t": self.t}
        if self.tool is not None:
            d |= {"tool": self.tool, "input": self.input, "status": self.status}
        return d


class HarnessChat:
    def __init__(self, config: ChatConfig | None, wca_url: Callable[[], str], *,
                 assess_policy: Callable[[dict], str | None] | None = None):
        self.config = config
        self.skill_catalog = SkillCatalog()
        self.assess_policy = assess_policy
        self._lock = threading.Lock()
        self._entries: list[_Entry] = []
        self._next_id = 1
        self.agents: dict[str, _Agent] = {}
        self._seen_alerts: set[int] = set()
        self._robot_target = EgoTarget(config.ego_api, None) if config and config.ego_api else None
        self._robot_suspended = False
        self._closed = threading.Event()
        self.preferences = OperatorPreferences(config.robot_home) if config and config.robot_home else None
        self._robot_target = EgoTarget(config.ego_api, None) if config and config.ego_api else None
        self._robot_suspended = False
        if config is None:
            return
        self.agents["world"] = _Agent(
            key="world", label="World Harness", profile="world-task", home=config.world_home, cwd=config.cwd,
            brief=WORLD_BRIEF, follow_up="操作员请求：",
            patch=lambda: f"- id: steward-world-api\n  config:\n    endpoint: '{wca_url()}'\n")
        robot_home = config.robot_home
        self.agents["robot"] = _Agent(
            key="robot", label="机器人", profile="ego", home=robot_home,
            cwd=(robot_home / "workspace") if robot_home else config.cwd,
            brief=robot_brief(None), follow_up=ROBOT_FOLLOW_UP,
            patch=lambda: (f"- id: steward-ego-runtime\n  config:\n    endpoint: {json.dumps(self.robot_endpoint)}\n"
                           f"    owner: {ROBOT_OWNER}\n"),
            before_turn=lambda: self._robot_control("acquire"),
            after_turn=lambda: self._robot_control("release"),
            on_failure=lambda message: self._robot_alert(message),
            extra_reason=self._robot_unavailable)

    @property
    def robot_endpoint(self) -> str | None:
        """The current console target's API URL, if attached."""
        target = self._robot_target
        return target.task_url if target else None

    def bind_robot(self, target: EgoTarget | None) -> None:
        """Bind robot chat to one API and start a new conversation when its identity changes."""
        if "robot" not in self.agents:
            return
        with self._lock:
            if self._robot_target == target:
                return
            agent = self.agents["robot"]
            if agent.busy or agent.revising:
                raise HttpError(409, "cannot change robot while a turn is running")
            identity = target.identity if target else None
            self._robot_target = target
            agent.label = identity.robot_id.removeprefix("w:") if identity else "机器人"
            agent.brief = robot_brief(identity)
            self._clear_robot_session(agent)

    def _clear_robot_session(self, agent):
        agent.session_id = agent.turn_id = agent.turn_error = None
        agent.skill_config = agent.rule = agent.skill_session_id = None
        agent.policy_results.clear()
        agent.session_tools = None
        agent.intent_revision = agent.termination_reason = None
        self._seen_alerts.clear()
        return self._end_robot_task(agent)

    def end_robot_episode(self):
        """Close the old session even when both episodes use the same Ego API."""
        with self._lock:
            agent = self.agents.get("robot")
            if agent is None:
                return
            endpoint = self.robot_endpoint
            task = self._clear_robot_session(agent)
        if task is not None:
            self._stop_robot_job(endpoint, agent, task)

    def suspend_robot(self) -> None:
        """Stop admitting robot turns while the host replaces or resets the world."""
        with self._lock:
            self._robot_suspended = True

    def resume_robot(self) -> None:
        """Allow robot turns after the world and its runtime bindings have been reconciled."""
        with self._lock:
            self._robot_suspended = False

    def _robot_unavailable(self) -> str | None:
        if self._robot_suspended:
            return "the robot is changing episodes"
        target = self._robot_target
        if target is None:
            return "the robot's Ego API is not known to this host"
        if target.identity is not None and not target.identity.skills and not target.identity.prediction:
            return "the robot's Ego API publishes Ego State but has no task skills"
        return None

    # ------------------------------------------------------------ public API
    def operator_preferences(self, *, history: bool = False) -> dict:
        if self.preferences is None:
            raise HttpError(503, "there is no robot workspace for operator preferences")
        return {"preferences": self.preferences.read(history=history)}

    def change_operator_preference(self, key: str, value: str | None) -> dict:
        if self.preferences is None:
            raise HttpError(503, "there is no robot workspace for operator preferences")
        try:
            return self.preferences.change(key, value)
        except ValueError as exc:
            raise HttpError(400, str(exc)) from exc

    def unavailable_reason(self, key: str) -> str | None:
        agent = self.agents.get(key)
        if agent is None or self.config is None:
            return "operator chat is disabled"
        if not self.config.dsh.exists():
            return f"DSH launcher not found at {self.config.dsh}; run steward/scripts/setup-dsh-profiles.sh"
        if agent.home is None or not (agent.home / "profiles" / agent.profile).exists():
            return f"profile {agent.profile!r} missing in {agent.home}; run steward/scripts/setup-dsh-profiles.sh"
        return agent.extra_reason() if agent.extra_reason else None

    def state(self, since: int = 0, activity_since: int = 0) -> dict:
        robot = {}
        robot_home = None
        target = self._robot_target
        if "robot" in self.agents and target is not None:
            control = self._robot_control_state(target.task_url)
            caps = control.get("capabilities", {})
            robot = {"robotId": target.identity.robot_id if target.identity else None,
                     "skillConfigs": self.skill_catalog.choices(caps),
                     "orchestrationRules": list(self.skill_catalog.rules.values()),
                     "defaultSkillConfigId": self.skill_catalog.default(caps.get("body")),
                     "control": control.get("owner"),
                     "policyJob": control.get("policyJob"),
                     "policyConfigurations": control.get("capabilities", {}).get("policyConfigurations", []), "alerts": self._robot_alerts(target),
                     "plan": self._robot_plan(target.task_url, activity_since),
                     "savedCapabilities": _capability_catalog(self.agents["robot"].home)}
        with self._lock:
            agents = {key: {"label": a.label, "available": self.unavailable_reason(key) is None,
                            "reason": self.unavailable_reason(key), "busy": a.busy, "sessionId": a.session_id,
                            "wait": self._wait_of(a), "revising": a.revising, "readOnly": a.read_only}
                      for key, a in self.agents.items()}
            messages = [e.to_dict() for e in self._entries if e.id > since]
            if robot and target == self._robot_target:
                agent = self.agents["robot"]
                robot_home = agent.home
                terminal_jobs = agent.policy_results.copy()
                tools = agent.session_tools
                plan = robot["plan"]
                supported = plan.get("availableSkills") if isinstance(plan, dict) else None
                has_skill_catalog = (tools is not None and isinstance(supported, list)
                                     and all(isinstance(skill, str) for skill in supported))
                s0_tools = plan.get("availableS0Tools") if isinstance(plan, dict) else None
                read_only = agent.read_only or (tools is not None and tools.read_only)
                agents["robot"].update(robot, profile=agent.profile, skillConfig=agent.skill_config,
                                       skillConfigId=(agent.skill_config or {}).get("id"),
                                       orchestrationRuleId=(agent.rule or {}).get("id"),
                                       taskActive=agent.has_active_task(control),
                                       lastPolicyResult=agent.last_policy_result,
                                       readOnly=read_only,
                                       sessionTools=sorted(tools.names) if tools is not None else None,
                                       sessionToolGroups=tools.groups if tools is not None else None,
                                       sessionToolInvocation=tools.invocation if tools is not None else None,
                                       sessionToolTurnId=tools.turn_id if tools is not None else None,
                                       sessionPolicyImplementations=list(tools.policy_implementations) if tools else None,
                                       sessionSkills=tools.skills(supported) if has_skill_catalog else None,
                                       sessionPredictionSkills=tools.prediction_choices(supported) if has_skill_catalog else None)
                agents["robot"]["sessionS0Tools"] = (
                    [{"name": name, "enabled": access == "read" or not read_only}
                     for name, access in s0_tools.items()
                     if name in tools.names and access in ("read", "control")]
                    if tools is not None and isinstance(s0_tools, dict) else None
                )
        if robot_home is not None and (session_id := agents["robot"]["sessionId"]):
            try:
                agents["robot"]["skillCalls"] = session_skill_calls(str(robot_home), session_id, terminal_jobs)
            except (OSError, RuntimeError, TimeoutError, json.JSONDecodeError):
                agents["robot"]["skillCalls"] = None
        return {"agents": agents, "messages": messages}

    def robot_turn_termination(self) -> str | None:
        """Return the last finished robot turn's result in the current conversation."""
        with self._lock:
            agent = self.agents.get("robot")
            return agent.termination_reason if agent and not (agent.busy or agent.revising) else None

    def prompts(self, after: str = "") -> dict:
        """Inspect logged prompts for the current robot chat."""
        from steward.world.thinking import session_prompts

        with self._lock:
            agent = self.agents.get("robot")
            home, session = (agent.home, agent.session_id) if agent is not None else (None, None)
        if home is None or session is None:
            return {"sessionId": None, "ready": False}
        try:
            return session_prompts(str(home), session, after)
        except (OSError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
            raise HttpError(503, "无法读取当前会话的 Prompt，请重试") from exc

    def skill_arguments(self, session_id: str, call_id: str) -> dict:
        """Read full call arguments for the current robot conversation."""
        with self._lock:
            agent = self.agents.get("robot")
            home = agent.home if agent is not None and agent.session_id == session_id else None
        if not session_id or not call_id:
            raise HttpError(400, "需要指定会话和技能调用")
        if home is None:
            raise HttpError(404, "这条技能调用已不可用")
        try:
            text = session_skill_arguments(str(home), session_id, call_id)
        except KeyError as exc:
            raise HttpError(404, "这条技能调用已不可用") from exc
        except (OSError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
            raise HttpError(503, "无法读取技能参数，请重试") from exc
        return {"arguments": text}

    def send(self, key: str, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise HttpError(400, "message is empty")
        if key not in self.agents:
            raise HttpError(400, f"unknown chat target {key!r}; use one of {sorted(self.agents)}")
        agent = self.agents[key]
        with self._lock:
            reason = self.unavailable_reason(key)
            if reason:
                raise HttpError(503, reason)
            if agent.busy or agent.revising:
                raise HttpError(409, f"{agent.label} is still working on the previous message")
            if key == "robot" and agent.skill_config is None and self.robot_endpoint:
                caps = self._robot_control_state(self.robot_endpoint).get("capabilities", {})
                self._select_skills(agent, caps, self.skill_catalog.default(caps.get("body")), "verify-goal")
            entry = self._add(key, "user", text)
            if key == "robot":
                self._remember_robot_task(agent, text)
            self._start_turn(agent, text)
        return {"accepted": True, "id": entry.id}

    def turn_status(self, key: str) -> tuple[bool, str | None, str | None]:
        """Return whether the target is busy, its latest turn error, and its session ID."""
        with self._lock:
            agent = self.agents[key]
            return agent.busy, agent.turn_error, agent.session_id

    def _remember_robot_task(self, agent: _Agent, text: str) -> _RobotTask:
        if agent.task is None:
            agent.task = _RobotTask(text, original_instruction=text)
            threading.Thread(target=self._watch_job_events, args=(agent, agent.task, self.robot_endpoint),
                             name="chat-robot-events", daemon=True).start()
        else:
            agent.task.instruction = text
        return agent.task

    @staticmethod
    def _end_robot_task(agent: _Agent) -> _RobotTask | None:
        task = agent.task
        if task is not None:
            task.ended.set()
            agent.task = None
        return task

    def _start_turn(self, agent: _Agent, text: str, *, read_only: bool = False) -> None:
        """Claim a turn while holding the chat lock."""
        agent.busy = True
        agent.read_only = read_only
        agent.session_tools = None
        agent.turn_id = uuid.uuid4().hex
        agent.cancelled = False
        agent.cancellation = None
        agent.turn_error = None
        self._set_wait(agent, "llm")
        threading.Thread(target=self._run,
                         args=(agent, text, agent.session_id is None, agent.intent_revision, agent.task, read_only, agent.turn_id),
                         name=f"chat-{agent.key}", daemon=True).start()

    def revise_robot_intent(self, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise HttpError(400, "an updated instruction is required")
        with self._lock:
            reason = self.unavailable_reason("robot")
            if reason:
                raise HttpError(503, reason)
            agent = self.agents["robot"]
            if agent.revising:
                raise HttpError(409, "an intent revision is already being applied")
            agent.revising = True
            task = agent.task
            endpoint = self.robot_endpoint
        try:
            transition = call("POST", f"{endpoint}/ego/intent/revise",
                              {"owner": ROBOT_OWNER, "instruction": text})
            with self._lock:
                agent.intent_revision = transition["intentRevision"]
                if task is not None and task.ended.is_set():
                    raise HttpError(409, "the robot task ended while applying its new instruction")
                task = self._remember_robot_task(agent, text)
                entry = self._add("robot", "user", text)
        except Exception:
            with self._lock:
                agent.revising = False
            raise
        prompt = f"最新目标为：{text}\n请先重新观察，核验已经完成的步骤，再按最新目标继续。"
        threading.Thread(target=self._continue_turn, args=(agent, task, prompt, transition["interrupted"]),
                         name="chat-robot-revision", daemon=True).start()
        return {"accepted": True, "id": entry.id, "intentRevision": transition["intentRevision"]}

    def _continue_turn(self, agent: _Agent, task: _RobotTask, prompt: str, interrupted: dict | None,
                       *, read_only: bool = False) -> None:
        try:
            deadline = time.monotonic() + self.config.stop_wait_s
            stopped = None
            while agent.busy and not (self._closed.is_set() or task.ended.is_set()):
                proc = agent.proc
                if proc is not None and proc is not stopped:
                    agent.cancelled = True
                    _terminate(proc)
                    stopped = proc
                if time.monotonic() >= deadline:
                    raise HttpError(504, "previous Ego turn did not terminate")
                time.sleep(0.05)

            if self._closed.is_set() or task.ended.is_set():
                return
            if interrupted is not None:
                self._resume_after_handoff(interrupted, "intent-revision", deadline)
            with self._lock:
                if not (self._closed.is_set() or task.ended.is_set()):
                    self._start_turn(agent, prompt, read_only=read_only)
        except (HttpError, OSError) as exc:
            self._report(agent, f"新目标已记录，机器人等待处理：{exc}")
        finally:
            with self._lock:
                agent.revising = False

    def _select_skills(self, agent, caps, config_id, rule_id):
        if rule_id not in self.skill_catalog.rules:
            raise HttpError(400, f"unknown orchestrationRuleId {rule_id}")
        try:
            config = self.skill_catalog.resolve(config_id, caps)
        except ValueError as exc:
            raise HttpError(400, str(exc)) from exc
        agent.skill_config = config
        agent.rule = self.skill_catalog.rules[rule_id]
        agent.skill_session_id = uuid.uuid4().hex

    def reset(self, key: str, skill_config_id: str | None = None, rule_id: str | None = None) -> dict:
        agent = self.agents.get(key)
        if agent is None:
            raise HttpError(400, f"unknown chat target {key!r}")
        endpoint, turn_id, selection = self.robot_endpoint, agent.turn_id, agent.skill_session_id
        control = {}
        if key == "robot" and endpoint:
            control = call("GET", f"{endpoint}/ego/control", timeout=1)
            if skill_config_id or rule_id:
                motion = call("GET", f"{endpoint}/ego/motion", timeout=1)
                if motion.get("state") not in ("ready", "held"):
                    raise HttpError(409, "机器人尚未确认停稳")
        with self._lock:
            if agent.busy or agent.revising or agent.has_active_task(control):
                raise HttpError(409, "先停止当前任务，再创建新会话")
            if key == "robot":
                if endpoint != self.robot_endpoint or turn_id != agent.turn_id or selection != agent.skill_session_id:
                    raise HttpError(409, "机器人或聊天回合已更新，请重试")
                caps = control.get("capabilities", {})
                config_id = skill_config_id or self.skill_catalog.default(caps.get("body"))
                self._select_skills(agent, caps, config_id, rule_id or "verify-goal")
            task = self._end_robot_task(agent)
            agent.session_id = None
            agent.policy_results.clear()
            agent.session_tools = None
            agent.termination_reason = None
            self._add(key, "system", f"已开始新的 {agent.label} 会话")
        if task is not None:
            self._stop_robot_job(endpoint, agent, task)
        return {"reset": True}

    def clear(self) -> None:
        """Empty the transcript of every harness and start each idle one on a new conversation (an
        episode reset). A harness still running keeps its conversation for the rest of its turn."""
        with self._lock:
            self._entries.clear()
            for agent in self.agents.values():
                self._end_robot_task(agent)
                agent.session_tools = None
                agent.turn_id = None
                if not agent.busy:
                    agent.skill_config = agent.rule = agent.skill_session_id = None
                    agent.policy_results.clear()
                    agent.intent_revision = None
                    agent.session_id = None
                    agent.termination_reason = None

    def configured_task(self) -> tuple[str, str] | None:
        with self._lock:
            robot = self.agents.get("robot")
            if robot and robot.task and robot.skill_config:
                return robot.task.id, robot.skill_config["id"]
        return None

    def cancel(self, key: str, *, expected_task: str | None = None, completion_note: str | None = None) -> dict:
        """Stop the running turn of one harness; robot control is released when the turn ends."""
        agent = self.agents.get(key)
        if agent is None:
            raise HttpError(400, f"unknown chat target {key!r}")
        with self._lock:
            if expected_task is not None and (agent.task is None or agent.task.id != expected_task):
                return {"stopped": False}
            proc = agent.proc
            active = agent.busy or agent.revising
            stopping_handoff = agent.revising
            if active and agent.cancellation is not None:
                return {"stopped": False}
            cancellation = threading.Event() if active else None
            if active:
                agent.cancelled = True
                agent.cancellation = cancellation
            endpoint = self.robot_endpoint
            task = self._end_robot_task(agent)
            task_cancelled = task is not None
        try:
            if active and proc is not None and proc.poll() is None:
                _terminate(proc)
            job_stopped = (self._stop_robot_job(endpoint, agent, task, hold_during_handoff=stopping_handoff)
                           if key == "robot" and (active or task) else False)
        finally:
            if cancellation is not None:
                cancellation.set()
        if active or job_stopped or task_cancelled or completion_note:
            with self._lock:
                self._add(key, "system", completion_note or f"已停止 {agent.label} 的本轮任务")
        return {"stopped": active or job_stopped or task_cancelled}

    def _stop_robot_job(self, endpoint: str | None, agent: _Agent, task: _RobotTask | None, *, hold_during_handoff: bool = False) -> bool:
        if not endpoint:
            return False
        try:
            body = {"taskId": task.id} if task is not None else {}
            if hold_during_handoff:
                body["holdDuringHandoff"] = True
            return bool(call("POST", f"{endpoint}/skill/stop", body)["stopped"])
        except (HttpError, OSError) as exc:
            self._report(agent, f"停止机器人动作失败：{exc}")
            return False

    def stop_turn(self, key: str) -> None:
        """Stop the running turn of ``key``, if any, and return once it has ended; raises
        ``HttpError(504)`` when it is still running after ``stop_wait_s``."""
        agent = self.agents.get(key)
        if agent is None:
            raise HttpError(400, f"unknown chat target {key!r}")
        deadline = time.monotonic() + self.config.stop_wait_s
        cancelling = False
        while agent.busy or agent.revising:
            if not cancelling:
                self.cancel(key)
                cancelling = True
            if time.monotonic() > deadline:
                raise HttpError(504, f"{agent.label} did not end its running turn within {self.config.stop_wait_s:g} s")
            time.sleep(0.05)

    def assign(self, key: str, text: str) -> dict:
        """Give ``key`` the task ``text`` in a new conversation, its running turn stopped first.

        Returns:
            What :meth:`send` returns for the task message.
        """
        self.stop_turn(key)
        self.reset(key)
        return self.send(key, text)

    def stop(self) -> None:
        self._closed.set()
        with self._lock:
            for agent in self.agents.values():
                self._end_robot_task(agent)
            processes = [agent.proc for agent in self.agents.values()]
        for proc in processes:
            if proc is not None and proc.poll() is None:
                _terminate(proc)

    # -------------------------------------------------------------- internals
    def _robot_control(self, action: str) -> None:
        target = self._robot_target
        if target is None:
            raise HttpError(503, "the robot's Ego API is not known to this host")
        api = target.task_url
        if target.identity is not None and action == "acquire":
            if EgoIdentity.read(target.url) != target.identity:
                raise HttpError(409, "Ego API identity or capabilities changed; reconnect the robot before sending tasks")
        body = {"action": action, "owner": ROBOT_OWNER}
        agent = self.agents["robot"]
        if action == "acquire" and agent.task and agent.skill_config:
            body["skillSession"] = {"sessionId": agent.skill_session_id, "taskId": agent.task.id,
                                    "skillConfigId": agent.skill_config["id"], "revision": agent.skill_config["revision"],
                                    "instruction": agent.task.original_instruction}
        result = call("POST", f"{api}/ego/control", body)
        if action == "acquire" and result.get("handoff") is not None:
            try:
                self._resume_after_handoff(result["handoff"], "control-handoff",
                                           time.monotonic() + self.config.stop_wait_s)
            except (HttpError, OSError):
                call("POST", f"{api}/ego/control", {"action": "release", "owner": ROBOT_OWNER})
                raise

    def _resume_after_handoff(self, interrupted: dict, reason: str, deadline: float) -> None:
        api = self.robot_endpoint
        requested = interrupted["motion"]
        if requested["reason"] != reason:
            raise HttpError(409, "robot remains under another motion hold")
        job_id = None if interrupted.get("direct") else interrupted["stopped"]
        while True:
            motion = call("GET", f"{api}/ego/motion", timeout=3)
            if motion["epoch"] != requested["epoch"]:
                raise HttpError(409, "motion hold changed while waiting for standstill")
            terminal = (job_id is None or
                        call("GET", f"{api}/skill/status?job={job_id}", timeout=3)["state"] != "running")
            if motion["state"] == "held" and terminal:
                call("POST", f"{api}/ego/motion/resume", {"epoch": motion["epoch"], "owner": ROBOT_OWNER})
                return
            if time.monotonic() >= deadline:
                raise HttpError(504, "standstill or job termination could not be confirmed")
            time.sleep(0.05)

    def _robot_alerts(self, target: EgoTarget) -> list[dict]:
        """Unacknowledged robot alerts; each new one is also added to the transcript as an error."""
        try:
            active = call("GET", f"{target.task_url}/ego/alerts", timeout=0.5)["active"]
        except (HttpError, OSError, KeyError, TypeError):  # no API, or an answer we do not understand
            # A robot-side fault is not the operator console's fault: the console polls this
            # endpoint continuously, and an exception here takes the whole chat down with it.
            return []
        with self._lock:
            if target != self._robot_target:
                return []
            for alert in active:
                if alert["id"] in self._seen_alerts:
                    continue
                self._seen_alerts.add(alert["id"])
                source = {"agent": "机器人智能体", "skill": "技能执行", "runtime": "感知", "api": "Ego API",
                          "harness": "Ego Harness", "mission": "家务任务"}.get(alert["source"], alert["source"])
                context = "".join(f"\n{label}：{alert[key]}" for key, label in
                                  (("goal", "目标"), ("step", "当前步骤"), ("diagnosis", "自我诊断")) if alert.get(key))
                self._add("robot", "error", f"⚠ 机器人遇到无法自行处理的情况（{source}）：{alert['message']}{context}")
        return active

    def _robot_plan(self, endpoint: str, activity_since: int = 0) -> dict | None:
        """The plan the robot last published, the skill it is running and its activity entries
        newer than ``activity_since``; ``None`` when unknown."""
        try:
            return call("GET", f"{endpoint}/ego/plan?since={int(activity_since)}", timeout=0.5)
        except (HttpError, OSError):  # the robot's Ego API is down or predates plans; nothing to show
            return None

    def acknowledge_alerts(self) -> dict:
        endpoint = self.robot_endpoint
        if endpoint is None:
            raise HttpError(503, "the robot's Ego API is not known to this host")
        return call("POST", f"{endpoint}/ego/alerts/ack", {})

    def _robot_alert(self, message: str) -> None:
        try:
            call("POST", f"{self.robot_endpoint}/ego/alert", {"message": message, "source": "harness", "level": "error"})
        except (HttpError, OSError):  # the alert stays visible in the transcript as an error entry
            pass

    def _robot_control_state(self, endpoint: str) -> dict:
        try:
            return call("GET", f"{endpoint}/ego/control", timeout=0.5)
        except (HttpError, OSError):
            return {}

    def _robot_owner(self, endpoint: str) -> str | None:
        return self._robot_control_state(endpoint).get("owner")

    def _add(self, agent: str, role: str, text: str, **extra) -> _Entry:
        entry = _Entry(self._next_id, agent, role, text, **extra)
        self._next_id += 1
        self._entries.append(entry)
        del self._entries[:-400]
        return entry

    def post_error(self, agent: str, text: str) -> None:
        """Add an error line to the transcript under ``agent`` (for example a perception fault the
        world found), so the operator reads every alert in the chat."""
        with self._lock:
            self._add(agent, "error", text)

    def post_note(self, agent: str, text: str) -> None:
        """Add a system line to the transcript under ``agent``: something the operator should know
        that is not a fault."""
        with self._lock:
            self._add(agent, "system", text)

    def _report(self, agent: _Agent, text: str) -> None:
        with self._lock:
            agent.turn_error = text
            self._add(agent.key, "error", text)

    def _watch_job_events(self, agent: _Agent, task: _RobotTask, api: str | None) -> None:
        """Consume task events between turns as well as while a model is running."""
        if api is None:
            return
        source, cursor = None, 0
        pending: list[dict] = []
        seen_policy_jobs: set[str] = set()
        completion_events = {"skill-finished", "policy-finished"}
        while not task.ended.wait(0.25):
            if self._closed.is_set():
                return
            try:
                packet = call("GET", f"{api}/ego/events?since={cursor}", timeout=0.5)
            except HttpError as exc:
                if exc.status == 404:
                    return  # This runtime predates job events.
                continue
            except OSError:
                continue
            packet_source = (api, packet["boot"])
            if source is not None and source != packet_source:
                source, cursor = packet_source, 0
                pending.clear()
                continue
            source, cursor = packet_source, packet["last"]
            pending.extend(e for e in packet["events"]
                           if e.get("taskId") == task.id and (e["kind"] != "skill-finished" or
                               e.get("notifyCompletion") and e.get("state") in ("succeeded", "failed")))
            with self._lock:
                if task.ended.is_set():
                    return
                if agent.revising or agent.session_id is None:
                    continue
                pending = [e for e in pending if e["kind"] != "skill-finished" or
                           e.get("intentRevision") == agent.intent_revision]
                pending = [e for e in pending if e["kind"] != "policy-finished" or (
                    e.get("sessionId") == agent.skill_session_id and e.get("intentRevision") == agent.intent_revision
                    and e.get("job") not in seen_policy_jobs and e.get("state") in ("returned", "failed"))]
                event = next((e for e in pending if e["kind"] not in completion_events
                              or e.get("reason") == "standstill-unconfirmed"), None)
                protection = event is not None
                if event is None and pending and not agent.busy:
                    event = pending[0]
                if event is None:
                    continue
                pending.remove(event)
                if event["kind"] == "policy-finished":
                    seen_policy_jobs.add(event["job"])
                    agent.policy_results[event["job"]] = {
                        key: event.get(key) for key in ("job", "state", "reason", "segmentId", "executedFrames", "implementationId", "skillId", "version")
                    }
                agent.revising = True
                instruction = task.instruction
                self._add("robot", "system", f"Ego Runtime 事件 {event['kind']}，作业 {event['job']}")
                assessment = self.assess_policy(event) if self.assess_policy and event["kind"] == "policy-finished" else None
                if assessment:
                    self._add("robot", "system", assessment)
            details = json.dumps(event, ensure_ascii=False)
            guidance = (
                "请先用 ego_motion_status 核对是否停稳，再用只读工具观察。保持暂停，报告现场、"
                "作业状态和是否需要协助。只引用已观测的事实，场景变化的成因写未知。"
                if protection else
                ("世界请求停稳复核。用 policy_status 和最新观测核验；如果机器人视角无法确认，"
                 "报告已停稳并提示操作员查看独立评分。此轮只核验，勿发起新的操作。")
                if event.get("reason") == "motion-review" else
                "策略分段已停稳。用 policy_status 和最新观测核验完成条件，再继续或选择适用的回退技能。"
                if event["kind"] == "policy-finished" else "后台技能已返回。查原作业和最新观测，核验任务结果，再决定下一步。"
            )
            self._continue_turn(agent, task, f"当前任务：{instruction}\nEgo Runtime 事件：{details}\n{guidance}",
                                None, read_only=protection)

    def _run(self, agent: _Agent, text: str, first: bool, intent_revision: str | None,
             task: _RobotTask | None, read_only: bool, turn_id: str) -> None:
        cfg = self.config
        fd, name = tempfile.mkstemp(prefix=f"steward-{agent.key}-", suffix=".yml")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(agent.patch())
            if agent.key == "robot":
                if intent_revision is not None:
                    fh.write(f"    intentRevision: {json.dumps(intent_revision)}\n")
                if task is not None:
                    fh.write(f"    taskId: {json.dumps(task.id)}\n")
                if agent.skill_session_id:
                    fh.write(f"    skillSessionId: {json.dumps(agent.skill_session_id)}\n")
                if read_only:
                    fh.write("    readOnly: true\n")
        patch = Path(name)
        args = [str(cfg.dsh), "--profile", agent.profile, "--patch", str(patch), "--json"]
        if agent.session_id:
            args += ["--session-id", agent.session_id]
        args.append("-")
        if _assembly_enabled():
            env = harness_environment(load_env_file(cfg.env_file)) | {"DSH_HOME": str(agent.home)}
        else:
            env = os.environ | load_env_file(cfg.env_file) | {"DSH_HOME": str(agent.home)}
        if agent.key == "robot":
            env["STEWARD_CONSOLE_SESSION_TOOLS"] = "1"
            env["STEWARD_CONSOLE_TURN_ID"] = turn_id
        stderr_tail: list[str] = []
        controlled = False
        termination_reason = "harness-failed"
        try:
            if agent.before_turn is not None and not read_only:
                agent.before_turn()
                controlled = True
            agent.cwd.mkdir(parents=True, exist_ok=True)
            with self._lock:
                if agent.cancelled or self._closed.is_set() or (task is not None and task.ended.is_set()):
                    return
                proc = agent.proc = subprocess.Popen(args, cwd=agent.cwd, env=env, stdin=subprocess.PIPE,
                                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                                     encoding="utf-8", errors="replace", start_new_session=True)
            prefix = agent.brief if first else agent.follow_up
            skills = available_items(agent.skill_config)
            if first and agent.key == "robot":
                if agent.skill_config is not None:
                    target = self._robot_target
                    native = {i["native"] for i in skills if i["type"] == "CaP" and not read_only}
                    prefix = robot_brief(target.identity if target else None, available_native=native)
                # Reflection quotes the text after the last follow_up marker as the instruction.
                prefix = prefix.removesuffix(agent.follow_up) + capabilities_digest(agent.home) + agent.follow_up
            if agent.key == "robot" and self.preferences is not None and self.preferences.path.is_file():
                preferences = json.dumps(self.preferences.read(), ensure_ascii=False)
                prefix = (prefix.removesuffix(agent.follow_up) +
                          f"操作员当前保存的默认偏好（只采用这份记录，以本轮指令和现场观测为先）：{preferences}\n\n" +
                          agent.follow_up)
            if agent.skill_config and agent.rule and not read_only:
                details = [f"{i['name']} ({i['skillId']}, {i['type']}, {i['implementationId']}, {i['version']})"
                           f"：{i['description']} {i.get('guidance', '')}" for i in skills]
                preamble = ("先读取 ego_capabilities，按本轮目录和能力描述选择实现。\n"
                            + "\n".join(details) + "\n编排规则：" + agent.rule["instruction"] + "\n")
                if not skills:
                    preamble += "当前配置没有可用任务技能，请说明缺少的能力。\n"
                prefix = prefix.removesuffix(agent.follow_up) + preamble + "\n" + agent.follow_up
            err_reader = threading.Thread(target=lambda: stderr_tail.extend(proc.stderr), daemon=True)
            err_reader.start()
            timed_out = False

            def _on_timeout() -> None:
                nonlocal timed_out
                timed_out = True
                _terminate(proc)

            timer = threading.Timer(cfg.timeout_s, _on_timeout)
            timer.start()
            try:
                try:
                    with proc.stdin as stdin:
                        stdin.write(prefix + text)
                except BrokenPipeError:
                    if not timed_out and not agent.cancelled:
                        raise
                last_text: str | None = None
                for line in proc.stdout:
                    last_text = self._ingest(agent, line, last_text, turn_id)
                code = proc.wait()
            finally:
                timer.cancel()
            err_reader.join(2)
            if timed_out:
                termination_reason = "turn-budget"
                with self._lock:
                    self._add(agent.key, "system",
                              f"{agent.label} 回合预算（{cfg.timeout_s:.0f} 秒）到时，本轮已按设计结束，非异常")
            elif code != 0 and code != -15 and not agent.cancelled:
                detail = "".join(stderr_tail[-6:]).strip() or f"exit code {code}"
                self._report(agent, f"{agent.label} 运行失败：{detail}")
                if agent.on_failure is not None:
                    agent.on_failure(f"{agent.label} 运行失败：{detail[-400:]}")
            elif code == 0:
                termination_reason = "turn-ended"
        except HttpError as exc:
            self._report(agent, f"无法接管机器人：{exc}")
        except OSError as exc:
            self._report(agent, f"无法启动 {agent.label}：{exc}")
        finally:
            patch.unlink(missing_ok=True)
            with self._lock:
                cancellation = agent.cancellation
            if cancellation is not None:
                cancellation.wait()
            if controlled and agent.after_turn is not None:
                try:
                    agent.after_turn()
                except (HttpError, OSError) as exc:
                    self._report(agent, f"交还机器人控制失败：{exc}")
            with self._lock:
                agent.busy = False
                agent.termination_reason = "cancelled" if agent.cancelled else termination_reason
                agent.read_only = False
                agent.proc = None
                self._clear_wait(agent)

    def _wait_of(self, agent: _Agent) -> dict | None:
        """Live wait state for the console progress bar, or ``None`` when the agent is idle."""
        if not agent.busy or agent.wait_kind is None or agent.wait_since is None:
            return None
        out: dict = {"kind": agent.wait_kind, "since": agent.wait_since}
        if agent.wait_tool:
            out["tool"] = agent.wait_tool
        if agent.wait_detail:
            out["detail"] = agent.wait_detail
        return out

    @staticmethod
    def _set_wait(agent: _Agent, kind: str, tool: str | None = None, detail: str | None = None) -> None:
        agent.wait_kind = kind
        agent.wait_since = time.time()
        agent.wait_tool = tool
        agent.wait_detail = detail

    @staticmethod
    def _clear_wait(agent: _Agent) -> None:
        agent.wait_kind = None
        agent.wait_since = None
        agent.wait_tool = None
        agent.wait_detail = None

    @staticmethod
    def _tool_wait_detail(inp: object) -> str | None:
        """A short label for an open tool call, taken from its common description fields."""
        if not isinstance(inp, dict):
            return None
        for key in ("description", "goal", "summary", "title"):
            value = inp.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:80]
        return None

    def _ingest(self, agent: _Agent, line: str, last_text: str | None, turn_id: str) -> str | None:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return last_text
        if not isinstance(event, dict):
            return last_text
        kind = event.get("type")
        with self._lock:
            if kind == "session":
                if agent.key == "robot" and agent.turn_id != turn_id:
                    return last_text
                if event.get("sessionId") and event["sessionId"] != agent.session_id:
                    agent.session_tools = None
                agent.session_id = event.get("sessionId") or agent.session_id
            elif kind == "steward_tool_catalog" and agent.key == "robot":
                names, skills = event.get("tools"), event.get("predictSkills", [])
                if (agent.busy and not agent.cancelled and agent.session_id
                        and agent.turn_id == turn_id and event.get("turnId", turn_id) == turn_id
                        and event.get("sessionId") == agent.session_id
                        and isinstance(names, list) and all(isinstance(name, str) for name in names)
                        and (skills is None or isinstance(skills, list) and all(isinstance(s, str) for s in skills))):
                    raw_groups = event.get("groups")
                    groups = ({name: group for name, group in raw_groups.items()
                               if name in names and group in ("perception", "skill", "direct")}
                              if isinstance(raw_groups, dict) else None)
                    invocation = event.get("invocation")
                    agent.session_tools = _SessionTools(frozenset(names), None if skills is None else frozenset(skills),
                                                        event.get("readOnly") is True, "predictSkills" in event,
                                                        groups, invocation if invocation in ("ptc", "native") else None,
                                                        turn_id,
                                                        tuple(i for i in (event.get("policyImplementations") or []) if isinstance(i, str)))
            elif kind == "text" and event.get("text", "").strip():
                last_text = event["text"].strip()
                self._add(agent.key, "assistant", last_text)
            elif kind == "tool_call":
                tool = event.get("tool")
                self._add(agent.key, "tool", "", tool=tool, input=event.get("input"), status="running",
                          call_id=event.get("callId"))
                wait_kind = "run_code" if tool == "run_code" else "tool"
                self._set_wait(agent, wait_kind, tool=tool, detail=self._tool_wait_detail(event.get("input")))
            elif kind == "tool_result":
                for entry in reversed(self._entries):
                    if entry.role == "tool" and entry.call_id == event.get("callId"):
                        entry.status = event.get("status")
                        entry.text = str(event.get("result", ""))[:1200]
                        break
                self._set_wait(agent, "llm")
            elif kind == "final":
                if event.get("sessionId") and event["sessionId"] != agent.session_id:
                    agent.session_tools = None
                agent.session_id = event.get("sessionId") or agent.session_id
                final = (event.get("text") or "").strip()
                if final and final != last_text:
                    self._add(agent.key, "assistant", final)
                    last_text = final
        return last_text
