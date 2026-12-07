# Proposal

## Why

Steward 已有 G1 的 RAB 观测和动作接口，以及独立调用 InternVLA 的示例。操作者需要让 Ego Agent 按子任务类型选择执行方式。独立的路径规划和到位由现有导航负责，移动操作与纯操作优先交给学习策略，策略未能完成时由 S2 核验并决定如何恢复。

## What Changes

- Console 创建机器人会话时可选择「代码策略」或「混合策略」。混合会话绑定操作者选定的兼容模型配置，刷新和续聊保留模式，切换模式开启新 Session。旧客户端和旧 Session 默认使用代码策略。
- 混合会话通过现有 Ego Harness 向 S2 暴露获准的感知、核验、S1 技能和 S0 接口，并增加策略分段执行入口。Console 显示与本轮实际工具绑定一致的目录。
- S2 根据任务和机器人观测拆分子任务。独立的路径规划、避障和到位优先复用导航技能。与操作耦合的移动和纯操作优先委派 InternVLA。策略无法执行或在预算内未达标时，S2 在停稳后用新观测核验已完成的步骤，再考虑用现有操作技能补足剩余步骤。
- 首期在 MuJoCo 的 G1 上，以 `phase0-stock-wooden-tray` 验证纯导航段优先走导航、移动操作和纯操作段优先走策略，以及未达标时向现有操作技能的交接与最终物理评分。固定输出适配器覆盖策略达标和策略未达标两条路径。
- 模型训练、其他本体和真机验收另行处理。

## Capabilities

### New Capabilities

- `policy-agent-session` 覆盖混合会话选择、S2 对学习策略的分段委派、独占控制交接，以及独立的物理评估和报告。

### Modified Capabilities

## Impact

涉及 Console 会话入口、Ego Harness profile 和工具目录、Ego Runtime 的分段控制与 RAB 适配，以及世界侧评分和报告。复用 [RAB G1 动作流](../add-rab-g1-action-stream/design.md)、[Ego 工具可见性](../unify-ego-harness-tool-registration/design.md)及[木托盘物理验收](../../specs/world-robot-access/spec.md)。
