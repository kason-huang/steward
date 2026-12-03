# S2 任务工具实施与验收清单

从 `steward/` 执行，按[任务步骤和注册条件](design.md)核对结果。[规格](specs/ego-tool-visibility/spec.md)定义各构型共享的行为。两项 G1 任务验证任务间复用，跨构型验证同一套规则能按不同能力生成工具清单。

## 1. 固定两条任务路径

- [x] 1.1 在当前锁定的 DSH 版本，分别保存普通 G1 首个模型请求的顶层工具名、系统提示中的 `tools:sdk` 声明和同会话的 `steward_tool_catalog` 摘要。检查顶层仅有 `run_code`，程序绑定包含 `ego_state`、`ego_predict`、`skill_run`，并逐项比对 `ego_predict.skill` 的枚举。验证程序内读取成功、将 `ego_state` 作为顶层函数调用返回 `UNKNOWN_TOOL`。用两条任务指令核对同一组注册可复用，将调用示例写入操作说明。
- [x] 1.2 用离线会话逐步验证 `cup_to_table`：环视、读取杯和桌的感知 ID、按需靠近、为抓取和放置分别申请并执行收据、重新观察支撑关系。覆盖异步 `skill_status` 和缺少放置后观测时的未知结果，记录实际工具名及输入类型。
- [x] 1.3 用带 Alex 家庭记忆的 `host_guests` 指令验证相同接口对三组物体和支撑面复用；原版布局中加入托盘尚未看到、需向沙发附近导航和重新环视的分支。检查 S2 在全程仅使用机器人观测，通用 Harness 管理入口不充当任务步骤。

- [x] 1.4 在隔离的机器人能力库验收 S2 自迭代。记录 S2 在 `cup_to_table` 中把已运行的搬运与核验保存为 v1，在共享该库的新 `host_guests` 会话中发现、读取、传入新目标并执行，再加入托盘落点参数保存为 v2。分别核对版本和统计、实际子调用与放置后观测。验证保存前后 SDK 工具名和 S1 枚举一致，保护复查中旧程序不能下发运动，带原因淘汰后无法再次读取。

## 2. 统一感知、S1 与可选 S0 的注册

- [x] 2.1 在任务工具提供方声明用途和条件，按实际模式、本体、路由及作用域形成有效集合。用 `off/toy`、有无 `look_around`、预测交集为空和仅支持作业查询的用例核对。回归区分旧描述缺失、显式空描述与非法字段，更新插件说明。
- [x] 2.2 按本体核对可选直控。验证 G1 左右臂及共用升降、XLeRobot 的 TCP 与夹爪、PiPER 调试开关两态和无直控适配器的场景。验证 G1 分别在满足 20 Hz、未开启 `--freeze-idle`、步长不能整分 50 ms 时上报的原因和工具名；对合法调用使用 `/ego/rab/observation` 取得的同次观测身份。运行 `uv run --locked python -m pytest -q tests/test_agibot_g1_s0.py tests/test_rab_g1_action_stream.py`。
- [x] 2.3 统一普通与保护复查的任务目录和可执行入口。比较普通任务与复查首个模型请求的 SDK 声明、Console 报告和程序实际可用的绑定。验证复查可以观察与查询已有作业，运动绑定从 SDK 移除，猜名和旧程序调用 `ego_explore`、`skill_run`、`body_stop`、S0 运动均无下发。普通会话另测过期收据、丢失控制权和失效动作流观测的执行拒绝。构建 DSH 后运行 `node --test dsh/test/runtime-profile.test.mjs dsh/test/tools.test.mjs`。

## 3. 对齐机器人 Console

- [x] 3.1 将任务分类、当前技能选项、调用方式和会话身份随原目录上报，保留旧字段可读。验证普通与复查切换、同一会话 ID 新轮、换本体或 Episode、重复和迟到上报；检查诊断开关不改变 S2 权限。运行 `uv run --locked python -m pytest -q tests/test_chat.py`。
- [x] 3.2 按感知与核验、S1 技能和可选 S0 渲染任务面板。验证新增具名任务工具无需补前端名单，未开放的 G1 动作流、PiPER 调试开关和保护复查各有原因。区分旧格式、预览和已确认空目录，并在操作指南中给出两项任务的查找示例。运行 `node --test tests/console-navigation.test.mjs`。

- [x] 3.3 在「S1 技能」与「S0 直控」之间加入一级「S2 能力库」。核对程序数量、可展开行的类型、版本、状态、参数、条件与依赖，以及栏底按会话开放的能力库接口。覆盖空库、旧记录、预览、缺少 `capability_get` 和可读取但运动受限的会话，验证桌面及窄屏的栏目顺序。运行 `node --test tests/console-navigation.test.mjs` 与 `.venv/bin/python -m pytest -q tests/test_chat.py`。

## 4. 用任务结果验证整条链路

- [ ] 4.1 在已配置 G1 资产的 MuJoCo 厨房复跑 `uv run --locked python -m pytest -q tests/test_e2e.py::test_g1_cup_to_table_end_to_end tests/test_e2e.py::test_robot_port_exposes_no_world_state`。另从真实 `ego` profile 使用任务工具路径，保存会话目录、抓放作业和观察结果，再由世界侧确认杯子受桌面支撑。
- [ ] 4.2 运行 `uv run --locked python -m pytest -q tests/test_host_guests.py tests/test_host_guests_original.py` 检验场景与评分规则。对原版 `phase0-rab-host-guests-original` 单独记录 S2 实际调用、三件物体的释放与支撑、托盘内区和货架库存结果；紧凑布局单列。记录感知、导航或操作受阻的具体步骤，区分真实搬运、离线回放与直接设置终态的评分测试。
- [x] 4.3 在该变更的 `validation.md` 分别记录 OpenSpec 严格校验、工具注册测试、Console 测试和两项任务的行为证据。记录版本、构型、模式及资产条件，标出跳过或尚未通过的项目。
