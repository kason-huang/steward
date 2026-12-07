# 验证记录

## 规格检查

| 命令 | 规划阶段结果 |
| --- | --- |
| `openspec status --change add-robocasa365-world-scenes` | 4/4 规划产物齐全 |
| `openspec validate add-robocasa365-world-scenes --strict --no-interactive` | 通过 |
| `openspec validate --all --strict --no-interactive` | 19 项通过，0 项失败 |

## 仓库资产与聊天入口修订

此前以本地 `imports/` 和专用按钮运行的记录保留为底层仿真及策略基线。

### 从聊天框导航到指定坐标

打开运行中的 `/console`，选择 `robocasa365-open-cabinet` 和 `robot-1`。在场景初态发送「用 S1 导航到 x=1.12 米、y=-5.42 米，保持当前朝向，停稳后报告位置」。展开「机器人工具 → S1 技能与工具 → 导航」可查看预测和执行参数。坐标属于当前场景，朝向以弧度表示。

在 7527 的代码模式会话，S2 调用 `ego_predict` 和 `skill_run`。底盘从 `(0.824, -5.419)` 出发，驱动 54 步、制动 4 步，在 `(1.099, -5.419)` 停稳，距离目标 2.1 厘米。Firefox 实测该窗口的 S1 列表显示「导航」。[7527 聊天及底盘记录](../../../var/steward/robocasa-native-navigation/20261207-165602/7527-console-navigation.json)

从同一场景初态另建 `xiaomi-kitchens` 混合会话，发送相同的坐标目标。S2 发现并执行 `navigate`，底盘也在距目标 2.1 厘米处停稳。另一次先用机器人端口闭合夹爪，再切换至 S1 导航，终态保留闭合指令。[混合会话记录](../../../var/steward/robocasa-native-navigation/20261207-165602/hybrid-navigation.json) · [夹爪指令记录](../../../var/steward/robocasa-native-navigation/20261207-165602/gripper-preservation.json)

四个迁入场景的 Ego API 均上报 `navigate`。开柜门的另一目标包含约 15.5° 的转向，停稳后朝向误差约 0.21°。洗碗机和咖啡场景的坐标导航位置误差分别为 2.1、2.6 厘米。剩菜先按原工位路线驱动 69 步、制动 4 步，随后驶至另一坐标，停稳误差 2.3 厘米。本轮验收对象为底盘导航；厨房操作的任务评分见下文。[四个场景的预测与执行记录](../../../var/steward/robocasa-native-navigation/20261207-165602/four-scene-navigation.json)

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 规格 | `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` | 20 项通过 |
| 导航、策略作业和机器人端口隔离 | `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_robocasa_control.py tests/test_policy_segments.py tests/test_g1_floor_cover_planning.py tests/test_e2e.py::test_robot_port_exposes_no_world_state` | 26 项通过。环境缺少 robotagentbench，跳过 1 项 InternVLA 编解码测试 |
| Console | `node --test tests/console-navigation.test.mjs` | 31 项通过 |

### 随附资产

四个场景和 780 份共用资源位于 `assets/robocasa365/`，目录约 173 MiB。`uv build --wheel` 构建的 wheel 约 148 MiB。分别从用独立 Git index 物化的工作树快照和 `uv pip install --no-deps --target` 安装的 wheel 启动，使用空数据根，并通过 Bubblewrap 隐藏原版仿真工作区。四项均能用 `steward world --scenario ...` 启动，经 `POST /wca/episode` 装载和重置，并由 `GET /console/state` 确认场景与三路相机一致。直接推进 25 个物理子步，确认世界画面、各路相机、评分及重置后的 qpos。将测试副本的 `model.xml` 移除并放置同名旧包，装载报出缺失文件且活动 Episode 保持。没有运行时资产下载。[来源与许可](../../../assets/robocasa365/NOTICE.md) · [部署命令](design.md#目标运行命令)

### 机器人会话与回归

Firefox 通过原有机器人聊天框进入 Xiaomi 混合会话，S2 在同一会话读取技能并通过 `run_code` 调用 `ego_capabilities`、`ego_predict`、`skill_run` 或 `policy_run`。Ego Runtime 的完成事件唤回同一会话。World Host 独立展示停稳后的评分。咖啡首轮执行中在第 16950 个物理步暂停、刷新页面并核对会话和物理步均未变化，再继续至第 17100 步。首轮在第 1727 个策略帧后由 Console 停止，保护状态确认为 `held`，该轮评分未通过。

修正了 PandaOmron 自我态模型的固定连接、关节限位和惯量表达。最新 Console 的 Firefox 检查获取了活动 Episode 的 Ego-State JPEG 和三路相机目录，截图为 `var/steward/robocasa-chat/evidence/latest-console.png`。

本体下拉框按场景列出选项。Firefox 实测厨房显示锁定的 PandaOmron。切换到普通场景会恢复可选构型，选择 G1 后切入厨房再切回，恢复原先的 G1 选择。Console 回归 `node --test tests/console-navigation.test.mjs` 共 31 项通过。

洗碗机场景的操作台告警用实际资产和报出的中心、尺寸复现。部分台面观测用可见台面验证。透明占位几何不计入迁入场景的 Observer 可见范围，仍保留在物理模型中。回归另验证抬高 0.5 米且无台面佐证的同一观测仍会报告。PandaOmron 里程计改用当前机器人底盘姿态。对同一条洗碗机实跑轨迹进行配对抽样，旧里程计重建的相机位置偏差最高约 2.44 米，修正后抽样偏差低于 1 毫米。独立 Console/Ego API 实测移动后朝向更新，停稳后两次读取的仿真时间与 Ego-State 版本一致。Python 感知、Observer、Host 和机器人端口隔离回归共 37 项通过。

后续洗碗机回合 `20261207-151814` 在 39.5–48.0 秒多次报告 e:198 的包围盒覆盖机器人。旧进程的 `/wca/scene` 仍发布 PandaOmron 初始底盘位置，而机器人端口的里程计已随运动更新。World State 改用迁入本体的实时 MuJoCo 位姿。迁入设备的活动部件独立生成匿名实例掩码，并供 Observer 分件计算包围盒。回归确认洗碗机机身、门和两层架分属四个实例，门与把手归于同一实例。用用户记录的前 1100 个动作回放，按 0.6 秒抽样，原告警时段未再出现 `robot-inside`，早期仍出现一个未知大物体的告警。原在线回合先后执行 2550 和 750 帧后停止，两件餐具未上架，评分为 1/3。回放只验收感知修正。[回放结果](../../../var/steward/robocasa-chat-preview/evidence/robot-inside-151814-replay.log)

软件 EGL 下运行主机、Phase 0 隔离与杯子任务、G1 及 Xiaomi 作业回归，24 项通过、1 项跳过。补充的 Xiaomi 回归以可控 HTTP 推理检查三路相机历史、分段去重、非法输出和迟到响应，1 项通过。聊天回归覆盖失败或返回后在同会话续轮、事件去重、机器人切换和停止，5 项通过。Console Node 回归 31 项通过。DSH 全套 126 项通过、12 项跳过、2 项新视角快照失败。用更改前的 `dsh-ego-runtime-client` 在隔离目录重编后，独立复现同两项快照失败。

### 从聊天框实跑四个任务

Steward 使用 MuJoCo 4.0.1 和随附资产。浏览器从机器人聊天框提交中文任务，S2 选用标定的英文操作指令。前 3 项共用启动 seed 为 7 的 BF16 服务，其随机流已消耗且跨任务延续。剩菜在空爪导航停稳后预热 102 次。咖啡首轮中止，重建 BF16 服务并以 seed 11 从初态重跑通过。

| 场景 | 源回合 seed | 主操作段策略帧 | 停稳后 Steward 判据 |
| --- | ---: | ---: | --- |
| 开柜门 | 257 | 474 | 2/2，通过 |
| 装洗碗机 | 1058 | 1110 | 3/3，通过 |
| 存放剩菜 | 1607 | 1600 | 4/4，通过。S2 按预测收据导航共 69 个控制步，再制动 4 步。持碗双指接触 492 帧，连续底盘净位移约 5.253 米 |
| 煮咖啡 | 1208 | 980 | 5/5，通过 |

浏览器对话、截图、停稳事件、评分 JSON 和录像放在 `var/steward/robocasa-chat/evidence/`。开柜门和剩菜的视频由成功动作轨迹独立回放生成，复核了相同的成功终态。另两项录像由实跑时的 Console 世界视图录制。动作逐帧日志与作业记录位于 `var/steward/robocasa-chat*/runs/*/ego-robot-1/`。这四次成功支持固定回合的闭环验收。严格的原版动作逐步配对和容差基线继续在任务 1.3 与 5.1 跟踪。

最终执行 `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive`，19 项通过、0 项失败。已执行 `uv run --locked python -m pytest -q tests/test_host.py tests/test_e2e.py::test_robot_port_exposes_no_world_state tests/test_e2e.py::test_cup_to_table_end_to_end`，15 项通过。

## 原版对照

独立 RoboCasa 验证入口已有四个固定回合的成功记录。这些轨迹作为离线对照。Steward 原生世界的结果需从迁入场景重新采集。[历史运行结果](../validate-robocasa365-policy-handoff/validation.md#变基后重跑)

## Steward 原生世界验收

验收机仅安装 Steward 运行依赖和迁移资产包，隔离原版源码、资产树及世界服务。独立部署与回放可以在模型离线时验收，在线任务另接 Harness 和 Xiaomi 推理。下表记录各项检查的当前结果。[验收方法与目标命令](design.md#配对验收)

| 原任务 | 源回合 seed | 干净环境中装载、重置与渲染 | WorldSim 动作回放及评分对照 | 主 Console 真实 S2 → S1 与 Steward 最终判定 |
| --- | ---: | --- | --- | --- |
| `OpenCabinet` | 257 | 通过 | 末步评分不同 | Console 通过 |
| `StoreLeftoversInBowl` | 1607 | 通过 | 末步评分不同 | 修复相机后 Console 通过 |
| `LoadDishwasher` | 1058 | 通过 | 末步评分不同 | Console 通过 |
| `PrepareCoffee` | 1208 | 通过 | 最终通过，首次成功提前 2 步 | Console 通过 |

每个结果记录资产包指纹、Steward 与 MuJoCo 版本、命令、控制步数、物理轨迹、评分证据和录像路径。失败及重试按回合保留。

## 首批实现检查

离线导出工具使用已验证的原版环境，逐一重置四个回合，核对历史初态和三路相机指纹，再回放原动作逐步比较评分。全程无需推理服务。四条轨迹分别在 417、1543、742、828 个控制步通过原版评分。

| 检查 | 实测结果 |
| --- | --- |
| Steward MuJoCo 4.0.1 本地装配 | 四个资产包各装载一个 `WorldSim`，均推进 25 个物理子步（50 ms），四个回合重置后 qpos 与迁入初态逐元素相等。进程未导入原版包。 |
| WCA 与相机 | 四个场景均通过 `POST /wca/episode` 切换和重置，`GET /wca/render` 分别返回世界主视图和三路 256 × 256 机器人图像。 |
| 开柜门本地评分 | 关闭初态判为待完成，将两个铰链分别置于开度阈值内后通过，重置后恢复待完成。该检查直接设置状态用于验证评分条件。 |
| 普通场景回归 | `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py tests/test_e2e.py::test_robot_port_exposes_no_world_state tests/test_e2e.py::test_cup_to_table_end_to_end`，15 项通过。 |

资产包在本机 `var/steward/robocasa-native-console/imports/`，画面和 HTTP 记录在 `var/steward/robocasa-native-verify/evidence/`。PandaOmron 的策略动作驱动、其余三个评分器和真实在线执行在首批检查时待验，结果见下文。

四个回合各做两次原版回放，动作、步数、逐步成功状态、底盘位置与姿态、末端相对位置和夹爪位置序列完全一致。设备、物体和接触的独立容差与反例仍待登记。

Steward 的 `GET /pandaomron/state` 从当前回合返回 14 维状态。四个回合初态与原版相比分量最大绝对误差为 `4.03e-7`，符合本次观测核对阈值 `8e-6`。咖啡回合三路 RGB 初态的平均绝对像素差（0–255）依次为 2.611、3.901、0.072。当前场景缺少引用文件或请求不兼容本体时，WCA 都返回 400，并保留活动场景。恢复文件后可加载对应回合。

### 本地预览命令

命令在 Steward 应用目录执行。这里使用独立数据根和端口，运行 Steward 原生世界和主 Console。

```bash
MUJOCO_GL=egl .venv/bin/steward --root var/steward/robocasa-native-console world \
  --scenario robocasa365-open-cabinet --appearance textured --freeze-idle \
  --wca-port 7501 --robot-port 7502
```

打开 `http://127.0.0.1:7501/console`。本机包可以整体移动到其他 Steward 数据根的 `imports/` 下，保留四个目录名。

开柜门另做低层装配检查。具名铰链的轴和限位与源模型一致，保留把手碰撞体。施加正向底盘执行器指令后底盘前移，令双指目标位置归零后夹爪开度缩小。三路相机初态内参、外参在 `1e-5` 内匹配。场景导入为 Steward 实体与具名 MJCF 素材索引，补充了原生模型绑定、初始关节速度和执行器初值。运行截图为 `evidence/steward-console.png`，Firefox 已确认世界主视图和三路相机加载。

### 复现离线转换

在固定版本环境采集原版输入，`WORK` 指向准备好的原版工具目录，`REFERENCE` 指向该回合的历史动作与初态目录。

```bash
PYTHONPATH="$PWD/src:$WORK/robocasa:$WORK/robosuite:$WORK/Xiaomi-Robotics-1" MUJOCO_GL=egl \
  "$WORK/.sim-venv/bin/python" tools/export_robocasa_reference.py OpenCabinet "$REFERENCE" \
  var/steward/robocasa-native-reference/OpenCabinet
.venv/bin/python tools/import_robocasa_scene.py var/steward/robocasa-native-reference/OpenCabinet \
  var/steward/robocasa-native-preview/imports/robocasa365-open-cabinet
```

第二条可在有源资产的转换机上执行。复制其输出目录即可供 Steward 运行。同一版本重复转换会校验已安装包并返回成功。

## PandaOmron 驱动与任务实跑

Steward 的 20 Hz 策略动作现在由 `WorldSim` 每次执行 25 个 2 ms 子步。底盘、躯干、手臂和夹爪写入同一世界模型的执行器。安装时保存源模型实际生效的质量和转动惯量，避免新版 MuJoCo 重新从网格计算。开柜门第一个控制周期的 13 路执行器输入在记录精度内与原版一致。状态票据携带 Episode 和物理步，Console 启动的策略还在导航、S1 接管和制动时更新独占控制票据。

| 任务 | 原动作回放最终判定 | 首个逐步评分差异 | 命令行发起的真实 S2 → Xiaomi 与交还 |
| --- | --- | ---: | --- |
| 开柜门 | 未通过 | 417 | 434 个策略步，制动 13 步，Steward 通过 |
| 存放剩菜 | 未通过，制动前夹爪离碗条件未达到 | 1543 | 首次运行到 2550 步未通过，已完成 69 步空爪导航和 4 步制动交接，但鸡腿仍留在餐台 |
| 装洗碗机 | 未通过 | 742 | 708 个策略步，制动 8 步，Steward 通过 |
| 煮咖啡 | 通过 | 826 | 875 个策略步，制动 10 步，Steward 通过 |

回放使用 `tools/replay_steward_kitchen.py` 经机器人端口逐步送原动作。证据位于 `var/steward/robocasa-native-physics/evidence/*-replay.jsonl`。MuJoCo 4.0.1 下开柜门回放的末端最大偏差约 273 mm。同一迁移包和驱动在 MuJoCo 3.3.1 的诊断环境中末端最大偏差约 4.32 mm，两扇门的末态达到开度阈值。Steward 交付环境采用 4.0.1。切换凸体碰撞标志或提高迭代次数的诊断均未使该回放通过。四条轨迹另用 MuJoCo 3.3.1 诊断，截至末步开柜门、洗碗和咖啡通过，剩菜仍缺夹爪离碗条件。

普通场景和交接回归用 `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py tests/test_e2e.py::test_robot_port_exposes_no_world_state tests/test_e2e.py::test_cup_to_table_end_to_end tests/test_robocasa_control.py` 执行，23 项通过。实际 HTTP 检查拒绝了旧控制权、重复动作、暂停中的动作和重置前的票据。咖啡机先启动后放杯的定向检查未通过任务评分，重置后设备记忆清空。

### 从主 Console 启动策略

Xiaomi 原版推理服务在本机端口独立运行，Steward 侧只使用推理客户端和迁移包。启动 Host 前按既有 Steward 配置加载 Harness 所需的运行环境。为 WCA 进程设置 `STEWARD_KITCHEN_POLICY_CONFIG` 指向 JSON 文件。文件中的相对路径从文件所在目录解析。

```json
{
  "python": "/path/to/xiaomi-deployment-env/bin/python",
  "xiaomi": "/path/to/Xiaomi-Robotics-1",
  "checkpoint": "/path/to/checkpoint",
  "dsh": "/path/to/dsh",
  "navigation_map": "/path/to/config/robocasa365-leftovers-aisle.json",
  "port": 19186,
  "leftovers_warmup": 102
}
```

使用上文的离线转换工具重新生成含原版惯量和评分参数的四个迁移包。启动 Steward，连接已配置的 Harness 和 Xiaomi 推理服务，打开 `/console`，选择场景并点击 **运行 S2 → S1**。重置场景可以重新开始。

```bash
STEWARD_KITCHEN_POLICY_CONFIG=/path/to/kitchen-policy.json MUJOCO_GL=egl \
  .venv/bin/steward --root var/steward/robocasa-native-solver up \
  --scenario robocasa365-open-cabinet --appearance textured --freeze-idle \
  --no-dispatch-task --wca-port 7517 --robot-port 7518 --api-port 7519
```

### 隔离源资产的本地部署

将四个资产包复制至另一数据根，并用 Bubblewrap 将原版工具和资产目录挂为空目录。Steward 锁定环境分别装载、评分、执行 25 个物理子步、渲染世界和三路相机，再重置至逐元素相同的 qpos。四个场景均通过，进程没有导入 RoboCasa 与 robosuite。重复转换同一版本校验现有包并成功结束。离线输入故意引用缺失文件时，转换失败且原有清单未改变。

### 主 Console 实跑记录

从 Firefox 点击 **运行 S2 → S1**，由同一 Host 启动实际策略进程。开柜门 434 个策略步并制动 14 步，装洗碗机 728 个策略步并制动 7 步，两项交还后均通过。剩菜第二轮使用新启动的 seed 7 推理服务，预热请求为 0。S2 导航 69 步、制动 4 步后交给 S1。Observer 记录双指接触 595 帧，最大连续持碗底盘净位移约 5.272 m。到 2550 个策略步后制动，蔬菜在碗中、碗在冰箱层架区域、夹爪已远离，鸡腿仍未入碗，整轮判失败。任何启动或任务问题均由真实结果显示。

Console 截图和各回合结果位于 `var/steward/robocasa-native-physics/evidence/console-verified/`，策略进程的动作、三路相机拼接录像和控制事件在同一数据根的 `runs/` 中。页面行为验收 `node --test tests/console-navigation.test.mjs` 通过 31 项，`MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_views.py` 通过 15 项。

Console 首轮咖啡运行在第 1800 个策略步结束，制动 7 步。设备已启动，但启动时杯子未在出液口下，最终杯位也未达标，Steward 判失败。保留该轮录像与状态。它和较早在同一原生世界经机器人端口完成的 875 步在线成功轮使用各自的判据记录。

### 修正渲染后的复跑

源仿真重置会隐藏夹爪调试标记。完整精度模型导出在 Steward 呈现了原版画面没有的标记。迁入包保存源模型在重置时的站点颜色和控制目标，Steward 同步隐藏夹爪调试站点，并在咖啡设备启动时更新可见状态。

使用现有地图和原始指令，model seed 7，102 次预热请求。从主 Console 点击运行后，剩菜回合 S2 导航 69 步、制动 4 步，在 73 个控制周期后交给 Xiaomi。S1 使用实时图像与 14 维状态执行 1400 步，制动 10 步并归还控制权。Steward 最终四项均通过。持碗期间记录到 493 帧双指接触，最长连续底盘净位移 4.800 m。最终结果及截图在 `var/steward/robocasa-native-physics/evidence/console-camera-fixed/`，策略轨迹与三路视频在 `var/steward/robocasa-native-solver/runs/20261207-115743/kitchen-8198d1596a314128bb71feb3a76f4893/`。

开柜门、装洗碗机和煮咖啡的三条 Steward 成功在线轨迹，在各自相同环境重开后独立复放，逐步评分无差异，制动后仍通过。此复放使用 Steward 自身成功运行的动作记录。原版跨版本回放结果仍见上表。

装洗碗机判据还用合成接触样本核对了实际具名几何的归属。两件餐具只接触机身时失败，单件接触层架时仍失败，两件都接触上层架且门已闭合才通过。剩菜的多轮在线失败作为缺鸡腿反例，开柜门关闭初态和咖啡先启动后放杯分别覆盖关节与设备时序反例。

### 四项主 Console 最终在线验收

同一个 Steward 4.0.1 原生世界入口，以 Firefox 从主 Console 逐项启动真实 DeepSeek Harness 与 Xiaomi。使用修正后的相机遮罩、原任务指令和固定 PandaOmron 场景。四项均有制动交还后通过的世界侧评分。

| 任务 | Xiaomi 服务 seed | S1 策略步 | 交还前制动步 | 最终判定 |
| --- | ---: | ---: | ---: | --- |
| 开柜门 | 7 | 464 | 13 | 2/2 通过 |
| 存放剩菜 | 7 | 1400 | 10 | 4/4 通过 |
| 装洗碗机 | 7 | 679 | 7 | 3/3 通过 |
| 煮咖啡 | 11 | 798 | 10 | 5/5 通过 |

剩菜保留原版 102 次预热，S2 在空爪导航停稳后于第 73 个控制步交权。咖啡的相机修正后 seed 7 重跑在 1800 步内将杯子移至出液口下但未启动设备，另用 seed 11 从固定初态重跑通过。成功与失败保存在各自回合。结果 JSON 和截图位于 `var/steward/robocasa-native-physics/evidence/console-camera-fixed/` 与 `var/steward/robocasa-native-physics/evidence/console-coffee-seed11/`。本机 Console 地址为 `http://127.0.0.1:7517/console`。

实际回归合计 Python 38 项、Console 31 项、OpenSpec 19 项通过。跨版本原动作回放仍有逐步判定差异，原版与迁入世界的物理容差和严格回放验收继续留在活动变更。
