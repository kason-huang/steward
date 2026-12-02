# Tasks

## 1. G1 资产转换实验

- [x] 1.1 核对 RobotAgentBench 引用的 G1 模型和依赖，尝试用 Steward USD 导入器转换。在 `validation.md` 记录输入资产版本、校验值、MuJoCo 版本、转换命令、报告及项目锁定环境中的模型加载结果。
- [x] 1.2 在 MuJoCo 中检查初始姿态、底盘直行与转向、选定机械臂的关节方向与可达范围、夹爪联动与接触抓放。记录可重放的输入和观测，确认原厨房布局的出生点净空及相机能看到杯子和放置区域。

## 2. 本体与 Ego 接入

- [x] 2.1 注册 `agibot-g1`，接通原生 MJCF 转换、模型挂载和 `phase0-kitchen` 的 `--body` 选择，验证四个闭链约束保留。更新本体配置与 README，记录资产获取、转换和启动方式，并验证有效资产可启动、不可用资产返回具体错误、未选 G1 时可继续启动默认本体。
- [x] 2.2 接入底盘、选定机械臂、夹爪及任务相机，复用 Ego API 的现有技能入口。验证相机帧能够用于定位，夹爪靠物理接触保持并释放杯子，重置 Episode 后 Ego State 随新 Episode 重建。

## 3. 端到端验收

- [x] 3.1 用真实 G1 转换产物新增 `test_g1_cup_to_table_end_to_end`。以 `uv run --locked python -m pytest -q tests/test_e2e.py::test_g1_cup_to_table_end_to_end` 验证现有任务脚本仅经 Ego API 执行，结束时夹爪已释放、杯子由桌面支撑且 Observer 泄漏数为零。
- [x] 3.2 运行 `uv run --locked python -m pytest -q tests/test_host.py tests/test_e2e.py::test_cup_to_table_end_to_end tests/test_e2e.py::test_robot_port_exposes_no_world_state` 复验现有行为。运行 `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` 校验规格，在 `validation.md` 分别记录规格与行为检查的命令、环境和结果，注明未执行项及原因。
