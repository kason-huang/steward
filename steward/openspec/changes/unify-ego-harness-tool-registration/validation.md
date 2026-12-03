# Console 任务工具面板

2026-12-03 验证第 3.2 项。以下命令从 `steward/` 执行，双语配对检查从仓库根目录执行。

| 检查 | 结果 |
| --- | --- |
| `openspec validate unify-ego-harness-tool-registration --strict` | 通过 |
| `node --test tests/console-navigation.test.mjs` | 21 项通过。覆盖本体预览、会话实报、旧格式、空目录、保护复查、G1 时序和 PiPER 调试条件。 |
| `.venv/bin/python -m pytest -q tests/test_chat.py` | 20 项通过。预测选项与当前本体能力相交，复查期间可以单独报告预测选项。 |
| `.venv/bin/python -m pytest -q tests/test_rab_g1_action_stream.py` | 3 项通过。MuJoCo 执行检查与 Console 时序诊断一致。 |
| `.venv/bin/python -m pytest -q tests/test_host.py::test_console_appearance_applies_on_load_and_survives_reset` | 1 项通过。非 G1 构型省略 RAB 诊断。 |
| `pnpm run verify-translation-pairing steward/README.md` | 中英文操作说明配对通过。 |

使用 Chrome 打开运行中的 `phase0-rab-host-guests-original`。AgiBot G1、`ego` profile、`--freeze-idle`、尚未启动会话时，面板显示本体预览。1440 像素宽时三栏并排，390 像素宽时纵向排列。展开 `pick` 说明后，轮询刷新保留展开状态。

两项任务的 S2 端到端执行以及提供方统一注册仍待按任务清单验收。

## S2 首次发现工具的历史会话证据

复核已有 G1 `host-guests-original-agent.G1v2A7` 运行的会话 `972e409e-a6a0-4e2f-b197-51654f7fa85e`。在 `session.v4.jsonl.zstd` 中按 `seq` 核对三个事件：

| 序号 | 事件 | 观测 |
|---|---|---|
| 7 | `system/message` | TypeScript SDK 声明包含 `ego_predict.skill`，其中列出 `navigate`、`pick`、`place` 等可选值。 |
| 12 | `request/header` | `data.header.tools` 只有 `run_code`。 |
| 19 | `tool/ptc-dispatch` | `ego_state` 作为程序子调用执行，`isError` 为 `false`。 |

这次核对覆盖一次普通请求的发现与调用方式。两条指令的目录对比、保护复查时收窄的模型请求和执行拒绝仍由任务 1.1、2.3 验收。

## 已有 capability 机制

- `node --test --test-name-pattern='saved capability|code naming objects|runs of a fetched capability|forgotten capability' dsh/test/tools.test.mjs` 通过 4 项，覆盖保存与取回、跨存储实例读取、拒绝硬编码对象 ID、运行统计、改版和淘汰。
- `.venv/bin/python -m pytest -q tests/test_chat.py::test_robot_chat_takes_control_for_the_turn_and_gives_it_back` 通过 1 项，验证机器人新会话的首轮输入和 Console 可读取已保存程序的摘要。
- `openspec validate unify-ego-harness-tool-registration --strict --no-interactive` 通过。由 S2 在两个具身任务间实际编写、复用和改版的验收留在任务 1.4。

## 一级 S2 能力库

- 第 3.3 项通过。 `node --test tests/console-navigation.test.mjs` 通过 24 项，`.venv/bin/python -m pytest -q tests/test_chat.py` 通过 20 项。覆盖工具栏顺序、程序详情、权限、旧记录和保存程序的元数据投影。
- Chrome 打开正在运行的 G1 原版会客场景，当前能力库显示 0 项。1440、960、390 像素宽时分别按四栏、两栏、一栏排布，栏目顺序一致。
- 在浏览器中使用测试会话数据展示两条程序，核对管理接口折叠、读取权限、运动受限、旧记录缺少版本和参数的表现。轮询更新版本和权限时，已展开的程序及其键盘焦点保留。测试数据仅用于浏览器会话。

## 通用注册实现与验收

| 检查 | 结果 |
| --- | --- |
| DSH `0.2.1-rc.3`，`pnpm run build` 与 `node --test test/runtime-profile.test.mjs test/tools.test.mjs test/task-tool-catalogue.test.mjs test/profile-interface.test.mjs`（从 `dsh/` 运行） | 构建通过，56 项测试通过。覆盖 `off/toy` 技能交集、空描述与旧格式、非法描述、G1、XLeRobot、PiPER、保护复查和未公开运动入口。 |
| 默认 Ego profile 的离线会话回放 | 真实 Harness 请求顶层只有 `run_code`，系统提示的 SDK、会话报告和程序实际绑定一致。直接调用 `ego_state` 被拒绝。两项任务通过模拟的 Ego HTTP 服务完成调用序列，覆盖异步作业状态、看不到托盘后补观测、放置证据不足和 `move_to_support` 的跨任务复用、改版与淘汰。关闭诊断上报时，复查权限保持一致。 |
| `node --test tests/console-navigation.test.mjs` 和 `.venv/bin/python -m pytest -q tests/test_chat.py` | 分别通过 25 项和 20 项，覆盖提供方的新分类、调用方式、同一 session 的新轮、旧上报、重复上报和更换构型。 |
| 实体构型的 MuJoCo 直控 | G1 测试覆盖双臂与共用升降、两种时序错误、动作流观测和控制权。XLeRobot 与 PiPER 定向直控复跑通过 2 项。两个构型的完整主动仿真套件有 2 项失败，分别是 XLeRobot 橙子放托盘和 PiPER 关节零上限。 |
| G1 物理回归与评分 | 设置 `STEWARD_AGIBOT_G1_MJCF` 后运行 G1 S0、RAB、`test_g1_cup_to_table_end_to_end`、机器人端口隔离和两种会客场景测试，12 项通过，1 项紧凑布局评分跳过。补上 `STEWARD_RAB_HOST_GUESTS_ASSETS` 后复跑两种会客场景，6 项全部通过。杯子上桌由脚本通过 Ego API 搬运，紧凑会客评分用例直接设置终态检查评分。 |
| 规格、迁移指南和文档 | OpenSpec 严格校验、双语配对和升级指南门禁通过。全仓 Markdown 链接检查报告了已有的 benchmark 模板占位符和本地报告链接。 |

Python 的 `test_profile_runtime_surface.py` 与原有基线有差异，涉及已加入的 G1 RAB 接口及夹爪姿态参数。DSH 源码和构建产物的 `profile-interface.test.mjs` 均通过。

### 真实模型与物理结果

在隔离的 MuJoCo 服务中使用已配置的 DeepSeek 模型与 `ego` profile，G1 启用 `--freeze-idle`。两项任务都做了初次运行和一次 Episode 重置后的复跑。每次首请求顶层都只有 `run_code`。以下会话 ID 对应各自的第二次运行。

| 任务 | S2 的实际工具调用 | 世界侧结果 |
| --- | --- | --- |
| `phase0-kitchen`，种子 11，会话 `session-a3486e79-59fd-467e-9cd7-aceefe9e52e6` | `ego_explore` 1 次、`ego_state` 6 次、`ego_predict` 4 次、`skill_run` 2 次。抓取执行后进入保护复查。会话日志第 104 条系统消息有 `ego_predict`，已移除 `skill_run` 和 `body_set_lift`。用 Chrome 核对 Console 展示同一会话的只读目录。 | 杯子仍由 `w:counter-1` 支撑。 |
| 原版 `phase0-rab-host-guests-original`，种子 1，会话 `session-e71b05db-37f9-4088-b0c3-08dc0161b83c` | `ego_explore` 2 次、`ego_state` 24 次、`ego_predict` 151 次、`skill_run` 6 次。S2 从厨房到达客厅并定位目标，后续运动受保护限制。 | 奥利奥、雪碧和书均未由指定目标支撑，前两件也未进入托盘内区。库存仍在架上，Observer 泄漏数为 0，终止原因是 `motion-protection`。 |

这两次复跑验证了真实模型请求和工具调用，真实模型的物理任务验收 4.1、4.2 仍未通过。会话日志、Console 响应和世界侧结果保存在本机的临时运行目录 `steward-tool-registration-vexxek03` 下，分别位于 `cup/` 和 `guests/`。紧凑招待布局及原版布局的 pytest 用例另外核对场景和评分。
