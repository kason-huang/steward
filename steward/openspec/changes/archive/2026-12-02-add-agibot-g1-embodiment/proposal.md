# Proposal

## Why

Steward 的 MuJoCo 厨房已经可以通过 Ego API 运行 `cup_to_table`。将 AgiBot G1 接入同一任务，可以验证该本体的模型、感知和控制能否支撑 Steward 的现有任务流程。

## What Changes

- 新增可显式选择的 `agibot-g1` 本体，使用用户提供的本地 G1 资产构建 MuJoCo 模型。
- 接入完成杯子上桌所需的底盘、机械臂、夹爪和相机。允许使用单臂完成首版验收。
- 在 `phase0-kitchen` 用现有脚本经 Ego API 执行 `cup_to_table`，由世界侧检查杯子由桌面支撑，并检查 Observer 的真值泄漏记录。
- 首版范围限于 Steward 自有厨房任务。RobotAgentBench 场景与计分、双臂协作和 LLM 自主完成留待后续。

## Capabilities

### New Capabilities

### Modified Capabilities

- `world-robot-access` 增加 Phase 0 厨房的 G1 选择、资产缺失诊断和 Ego API 任务验收。

## Impact

影响 Steward 的机器人资产构建、本体注册、Ego 控制适配和厨房端到端测试。运行 G1 需要按文档准备本地资产。G1 沿用既有的机器人端口、Ego API 和 Episode 生命周期。
