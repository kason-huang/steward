# 会话技能配置验收

四项任务都从 Firefox 的机器人聊天框发送自然语言目标。世界使用 Steward 迁入的 MuJoCo 场景和 PandaOmron 本体。会话选择 `kitchen-hybrid`、`policy-first`，S2 发现并调用 `kitchen_manipulation / xiaomi_kitchen_policy`，模型版本为 `Xiaomi-Robotics-1-RoboCasa365 BF16`。World 独立检查任务条件，模型作业返回与物理达标分别记录。

## 已完成的在线回合

| 场景 | Steward 世界检查 | 成功回合的模型执行帧 | 记录 |
| --- | --- | ---: | --- |
| 打开柜门 | 2/2，初始世界未编辑，两扇门达到开度阈值 | 468 | [评分和作业](../../../var/steward/session-skills-acceptance/evidence/round-3/open-cabinet/result.json) |
| 装洗碗机 | 3/3，杯和碗都在上层搁架，门已关闭 | 691 | [评分和作业](../../../var/steward/session-skills-acceptance/evidence/round-2/load-dishwasher/result.json) |
| 存放剩菜 | 4/4，指定的两种食物、碗的放置和夹爪状态均满足；持碗连续移动 4.800 米 | 1398 | [评分和作业](../../../var/steward/session-skills-acceptance/evidence/round-3/store-leftovers-in-bowl/result.json) |
| 煮咖啡 | 5/5，杯子在出液口下，启动时杯位正确，夹爪离开按钮 | 798 | [世界评分](../../../var/steward/session-skills-acceptance/evidence/round-3/prepare-coffee/goal.json) · [模型分段终态](../../../var/steward/session-skills-acceptance/runs/20261207-195459/ego-robot-1/policy-jobs.jsonl) |

同目录的 `chat.json` 保存会话、技能目录、操作员输入和 Harness 工具调用，`console.png` 保存结果画面。开柜门的初次尝试在两段 2550、750 帧后仍为 1/2，咖啡的初次有效尝试为 3/5。第一次跨场景联跑复现了同本体沿用旧会话的问题。Host 现在在加载有效新 Episode 时关闭旧机器人会话，Runtime 首次绑定前同步新 Episode 的传感器帧，浏览器验收等待新会话创建成功。四个固定任务各有成功回合，未测量随机初态总体成功率。[开柜门初次尝试](../../../var/steward/session-skills-acceptance/evidence/round-1/open-cabinet/result.json) · [咖啡初次尝试](../../../var/steward/session-skills-acceptance/evidence/round-2/prepare-coffee/result.json)

## 复跑记录

在独立的 7557 Console 再次从聊天发起四项任务。开柜门达到 2/2，作业执行 441 帧。存放剩菜达到 4/4，作业执行 1403 帧。煮咖啡达到 5/5，作业执行 2190 帧。[开柜门评分](../../../var/steward/session-skills-acceptance/evidence/final/open-cabinet/goal.json) · [开柜门作业](../../../var/steward/session-skills-acceptance/runs/20261207-201231/ego-robot-1/policy-jobs.jsonl) · [剩菜评分和作业](../../../var/steward/session-skills-acceptance/evidence/final/store-leftovers-in-bowl/result.json) · [咖啡评分和作业](../../../var/steward/session-skills-acceptance/evidence/final/prepare-coffee/result.json)

装洗碗机有一次只达成关门，评分 1/3。这次 S2 改写了模型指令。复验时在同一条中文聊天中附上模型技能描述给出的英文原指令。S2 发现厨房操作实现并提交原指令，模型两段分别执行 679 帧和 1 帧，杯、碗和洗碗机门三项全部达标，运动状态恢复就绪。共享模型在空闲时恢复测试前的种子 11。[未完成回合](../../../var/steward/session-skills-acceptance/evidence/final/load-dishwasher/result.json) · [成功评分](../../../var/steward/session-skills-acceptance/evidence/dishwasher-confirmation/load-dishwasher/result.json) · [两段作业](../../../var/steward/session-skills-acceptance/runs/20261207-202936/ego-robot-1/policy-jobs.jsonl) · [服务恢复记录](../../../var/steward/session-skills-acceptance/evidence/dishwasher-confirmation/service.jsonl)

## 同一个导航任务，两份技能配置

固定开柜门初态，分别选择 `body-native` 和 `kitchen-hybrid`，编排规则均为 `policy-first`。机器人收到同一句「用 S1 导航到 x=1.12 米、y=-5.42 米，保持当前朝向，停稳后报告位置」。两个会话都通过 `ego_predict` 取得收据，用 `skill_run` 执行 `native_navigate / v1`，停在 (1.0991, −5.4191) 米，误差 2.09 厘米。第二份配置同时开放厨房模型。[原生配置执行记录](../../../var/steward/session-skills-acceptance/evidence/navigation-final/body-native/result.json) · [导航与操作配置执行记录](../../../var/steward/session-skills-acceptance/evidence/navigation-final/kitchen-hybrid/result.json)

在已有会话中切换下拉框，Firefox 核对了 S1 卡片标识集合、数量、模型接口显隐和所选配置逐项一致，并在轮询刷新后再次确认。7527 的 Steward 本体两份预设各有相同的 15 项，PandaOmron 在仅导航与厨房配置间切换为 1 项和 2 项；选择预览期间后台会话标识和已应用配置均保持一致。[Steward 选择记录](../../../var/steward/session-skills-acceptance/evidence/console-selection/7527.json) · [PandaOmron 选择记录](../../../var/steward/session-skills-acceptance/evidence/console-selection/7577.json)

通用原生预设在文件中显式列了 16 项，包括 `complete_assembly`。此次 Steward 本体上报其中 15 项，PandaOmron 上报其中 1 项 `navigate`。在读取新清单的 7557，Firefox 验证了原生预设显示 1 项，切换厨房预设立即显示 2 项并开放模型接口。首次直接发送消息也会采用当时的选择。[预设文件](../../../config/session-skills/presets/body-native.json) · [新版 Console 对照](../../../var/steward/session-skills-acceptance/evidence/console-selection/7557.json) · [首次发送记录](../../../var/steward/session-skills-acceptance/evidence/console-selection/first-send.json)

另一独立 Console 加载了仅供验收的 `items: []` 预设。Firefox 从 PandaOmron 聊天框发送「请只列出当前已开放的技能，不要移动」。本体能力仍有 `navigate`，当前会话上报 `sessionSkills: []`，Console 显示「0 项」。当轮目录中没有 `ego_predict`、`skill_run`、`ego_explore` 或 `policy_run`。[实际目录和页面读数](../../../var/steward/session-skills-acceptance/evidence/console-selection/empty-active.json) · [页面截图](../../../var/steward/session-skills-acceptance/evidence/console-selection/empty-active.png)

## 实际 Prompt 与技能可见性

独立 PandaOmron 实例通过 `POST /console/chat/reset` 与 `POST /console/chat` 分别发起三个首轮，只要求列出技能。读取 `GET /console/prompts` 返回的 Harness 实际首轮输入，并与 `GET /console/chat` 上报的预测技能和模型实现逐项核对。本体在三轮均提供 `navigate`，空预设的 Prompt 和工具目录均无导航或厨房操作。原生预设只开放坐标导航，厨房预设开放坐标导航和 Xiaomi 厨房操作。[空配置](../../../var/steward/session-skills-acceptance/evidence/prompt-visibility/empty-check.json) · [原生配置](../../../var/steward/session-skills-acceptance/evidence/prompt-visibility/body-native.json) · [厨房配置](../../../var/steward/session-skills-acceptance/evidence/prompt-visibility/kitchen-hybrid.json)

## 复跑方法

在仓库根目录构建 Harness。为 Xiaomi 模型和 HTTP 桥部署相同 checkpoint，将 `STEWARD_POLICY_CONFIG` 指向部署 JSON。此文件声明推理端点、帧预算和预热参数。会话预设另存于仓库，并随 wheel 分发。[部署命令和 JSON](../add-robocasa365-world-scenes/design.md) · [厨房会话预设](../../../config/session-skills/presets/kitchen-hybrid.json) · [编排规则](../../../config/session-skills/rules/policy-first.json)

```bash
pnpm --dir dsh run build
MUJOCO_GL=egl .venv/bin/steward --root var/steward-kitchens up \
  --scenario robocasa365-open-cabinet --appearance textured --freeze-idle \
  --no-dispatch-task --no-pause-on-perception-fault --segmentation-config '' \
  --wca-port 7557 --robot-port 7558 --api-port 7559
```

安装 Firefox 和 geckodriver 后可运行以下命令。命令会替换指定 Console 的当前 Episode。每次使用新的输出目录。服务使用持久随机流，本机复现开柜门和剩菜时用空闲模型服务的初始种子 7，咖啡使用 11，剩菜保留 102 次模型预热。手动操作时可在「操作员对话 → robot-1」选择「PandaOmron · 导航与厨房操作」及「操作优先使用模型」，点击「新会话」，输入对应目标。[浏览器验收脚本](../../../tools/verify_kitchen_chat.py)

```bash
for scene in open-cabinet load-dishwasher store-leftovers-in-bowl prepare-coffee; do
  .venv/bin/python tools/verify_kitchen_chat.py "$scene" \
    --console-url http://127.0.0.1:7557 --output "var/kitchen-check/$scene"
done
```

洗碗机复验使用 `--message '请把台面上的杯子和碗放进洗碗机，然后关门。原任务指令：Pick up the cup and bowl from the counter, place them in the dishwasher, and close the dishwasher door.'`。

## 规格和软件检查

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量 OpenSpec | `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` | 21 项通过 |
| 文档 | 仓库根目录运行 `pnpm run verify-upgrade-guides`、`pnpm run verify-md-links`，对 Steward README 和工具迁移指南运行 `pnpm run verify-translation-pairing` | 升级指南格式、相对链接与两对双语文档均通过 |
| Console | `node --test tests/console-navigation.test.mjs` | 34 项通过，包含从已有技能的会话预览空配置 |
| 首轮 Prompt | `.venv/bin/python -m pytest -q tests/test_chat.py tests/test_session_skills.py` | 35 项通过，包含本体额外支持抓取时的原生导航和空配置 |
| World 与 RoboCasa | `.venv/bin/python -m pytest -q tests/test_host.py tests/test_robocasa_control.py tests/test_robocasa_preview.py tests/test_console_navigation.py` | 26 项通过 |
| 构建与打包 | `pnpm --dir dsh run build`、`uv build --wheel` | 均通过，wheel 包含 3 份技能目录、5 份预设和 2 套规则 |
| 会话、Runtime 和 Phase 0 | `.venv/bin/python -m pytest -q tests/test_chat.py tests/test_session_skills.py tests/test_policy_segments.py tests/test_thinking.py tests/test_stock_wooden_tray.py tests/test_cobot_console_chat.py tests/test_e2e.py::test_cup_to_table_end_to_end tests/test_e2e.py::test_robot_port_exposes_no_world_state` | 70 项通过，3 项跳过 |
| DSH 全套 | `pnpm --dir dsh run test` | 126 项通过，12 项跳过，2 项 RGB-D 视频生成快照失败。这两项在此前独立基线也失败。配置目录、嵌套调用、只读回合和普通厨房杯子任务均通过。[既有快照基线](../add-robocasa365-world-scenes/validation.md#机器人会话与回归) |

Python 和 DSH 仿真回归使用 `MUJOCO_GL=egl`、`__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json` 和 `LIBGL_ALWAYS_SOFTWARE=1`。在线厨房验收使用硬件 EGL 和真实 Xiaomi 推理服务。
