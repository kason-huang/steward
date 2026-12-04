# Proposal

## Why

Steward 已有 G1 的 RAB 观测和动作接入，以及一个可独立运行的 InternVLA 示例脚本。操作者需要从现有 Console 发起完整的 Policy Agent 任务，并用当前仿真的物理判据验证学习策略，供后续更换模型和对照实验使用。

## What Changes

- 创建机器人会话时可选择「代码策略」或「Policy」。模式绑定 Session，切换模式开启新 Session。缺省使用既有代码策略入口。
- Policy 会话内，默认 PTC 的 `run_code` 只绑定 `policy_run`。Console 和实际可调用绑定使用同一会话目录。
- `policy_run` 启动任务级作业，持续执行观测、推理和动作批次，直到验收达标、预算耗尽、取消、保护停止或运行失败。作业状态和终止原因通过 Console 与运行报告提供。
- 首期复用 G1 的 RAB 观测和动作契约，使用 InternVLA-A1.5-RAB 完成真实推理验证，并用固定输出的测试适配器验证替换和失败路径。木托盘补货采用现有世界侧物理判据。
- 本期面向 MuJoCo 的 G1 整任务运行。混合编排、模型训练和真机验收分别作为后续工作。

## Capabilities

### New Capabilities

- `policy-agent-session` — 会话选择、实际工具隔离、任务级 Policy 作业及独立评估结果。

### Modified Capabilities

## Impact

涉及 Console 会话入口、Ego Harness 的 profile 与工具上报、Ego Runtime 的任务控制，以及世界侧评分和运行报告。接入复用 [RAB G1 动作流](../add-rab-g1-action-stream/design.md)、[Ego 工具可见性](../unify-ego-harness-tool-registration/design.md)及 [木托盘物理验收](../../specs/world-robot-access/spec.md)。
