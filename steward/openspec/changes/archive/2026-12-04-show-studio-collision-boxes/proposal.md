## Why

Studio 3D 中可见网格和实际碰撞几何有时形状不同。操作者需要在原视角比对它们，例如检查夹爪和雪碧罐之间看起来存在的空隙。

## What Changes

- 在 World State 的 Studio 3D 添加「碰撞盒」切换，叠加实际用于碰撞的盒形几何。

## Capabilities

### New Capabilities

- `studio-collision-boxes` 约定世界视图中的碰撞盒诊断。

### Modified Capabilities

## Impact

涉及 Steward Console 与 Studio World Viewer 的显示。使用 Studio 已有的附加几何状态帧。
