## Why

全场叠加的半透明碰撞盒彼此遮挡，操作员很难看清所关注物体和夹爪之间的接触位置。

## What Changes

- 从 World State 的实体列表选一个目标，仅叠加该实体的碰撞盒线框。
- 允许清空选择。所选实体没有盒形碰撞几何时提供状态提示。

## Capabilities

### New Capabilities

### Modified Capabilities

- `studio-collision-boxes` 使用单物体选择替代全场叠加。

## Impact

涉及 World Studio 的显示控制和状态帧中的附加几何。
