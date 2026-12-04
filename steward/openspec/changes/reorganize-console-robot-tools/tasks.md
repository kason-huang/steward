# Tasks

## 1. 栏目结构与上下文状态

- [x] 1.1 将「机器人工具」栏调整为 S2、S1、S0，保留同一机器人和会话内的展开状态。用浏览器场景核对初次打开、轮询刷新、切换机器人和新建会话的布局。
- [x] 1.2 将现有调用方式说明与能力库放入 S2。用 PTC、原生工具及模式未上报的会话数据核对说明，并回归确认空库、旧记录和程序详情的显示。

## 2. 技能与直控详情

- [x] 2.1 按技能组织 S1，并在下方放置默认收起的「通用工具」。验证本体预览、会话目录替换、空目录和旧报告不会串到新会话。用抓取卡核对接口、参数和调用顺序，确认通用工具没有重复出现。
- [x] 2.2 将 S0 拆为「控制」「读取反馈」和折叠的「不可用接口」。用已有 G1 时序限制、PiPER 调试开关或保护复查数据验证接口去向和原因，并核对查看说明不会下发动作。
- [x] 2.3 更新 README 中「机器人工具」栏的使用说明，逐项核对文档的分组及卡片名称和 Console 一致。

## 3. 联动验收

- [x] 3.1 运行 `uv run --locked python -m pytest -q tests/test_chat.py tests/test_console_navigation.py tests/test_rab_g1_action_stream.py tests/test_motion_hold.py`，并在浏览器核对 S2 / S1 / S0 与会话切换。将规格校验和实际行为结果分别记入 `validation.md`。

## Workflow follow-up

- 归档前确认 `ego-tool-visibility` 的基线 Requirement 已通过 `unify-ego-harness-tool-registration` 进入主规格，再同步此变更的增量。
