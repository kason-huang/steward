# Proposal

## Why

G1 已通过杯子上桌和单件托盘补货的脚本验收。RobotAgentBench 的开放场景「招待客人」可以进一步验证 Agent 能否结合来访请求、家庭记忆和现场观测，在同一个房间完成多项准备工作。

## What Changes

- 将 RobotAgentBench `host_guests` 第 1 个保存配置的原版整屋部署到 Steward 的 MuJoCo，包括客厅、厨房、家具、任务物件初态。G1 默认在茶几东侧面向茶几出生，原始位姿随来源记录保留。简化场景保留为回归基线。
- 将转换后的整屋资源和原生 G1 归档纳入 Steward 的源码与安装包，用于跨机器加载原版 Episode。
- 首版包含三项操作。把雪碧和奥利奥从有干扰品的货架搬进同一木托盘，把沙发上的书放到边桌。Agent 根据请求、家庭记忆和 Ego 观测决定执行顺序。
- 提供无模型密钥的脚本基线、Ego Harness 自主运行入口以及独立的世界侧逐项结果。
- 实现范围为一个原版 Episode 和已约定的三项操作。其他子任务和官方分数对齐留待后续变更。

## Capabilities

### New Capabilities

### Modified Capabilities

- `world-robot-access` 增加 G1 招待客人场景、Ego 输入约束和世界侧验收。

## Impact

涉及 Steward 场景编排、任务派发、Ego Harness、Observer、CLI 和 Console 的既有入口。复用 G1 原生 MJCF 和现有 Ego 技能，新增客厅物件与可验证的陈设。
