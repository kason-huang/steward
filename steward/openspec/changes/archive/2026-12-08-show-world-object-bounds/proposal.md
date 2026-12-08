# Proposal

## Why

操作者需要在 World State 图像主视图中确认物体的位置、朝向和包围范围，并在切换镜头时继续观察同一物体。

## What Changes

World State 图像视图提供物体选择列表，并为选中的物体绘制三维虚线包围盒。叠加仅用于观察仿真。

## Capabilities

### New Capabilities

- `world-object-bounds` 提供 World State 图像视图的物体包围盒。

## Impact

Console 使用现有世界真值和图像叠加层。`GET /console/state` 的包围盒数据增补完整朝向。
