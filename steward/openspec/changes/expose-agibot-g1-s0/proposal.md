## Why

S2 需要在 G1 仿真中直接控制底盘、双侧手臂末端和对应夹爪，并读取相机证据。

## What Changes

- 给 G1 注册底盘微调、独立升降、双侧 TCP、夹爪和相机相关的 S0 工具。省略 `arm` 时使用左手。
- 沿用 Ego Harness 的会话控制、运动保护和 S1 任务规划。

## Capabilities

### Modified Capabilities

- `world-robot-access` 增加 G1 的 S0 工具发现与直接控制。
