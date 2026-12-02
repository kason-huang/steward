# Proposal

## Why

G1 仿真归档保留了原始视觉网格，转换后的灰色外观与 RobotAgentBench 的机身配色存在差异。

## What Changes

- 从原始 USD 材质与面集恢复可见部件配色，默认视图隐藏碰撞几何。
- 重新生成本地 G1 归档，在木托盘场景的 Console 验证外观及抓放。

## Capabilities

### New Capabilities

### Modified Capabilities

- `world-robot-access` 约定新转换的 G1 归档在默认视图呈现源模型外观。

## Impact

影响 G1 离线资产转换及其渲染。继续支持已有归档。
