## Why

操作者需要在 World State 图像上对照可见的盘子、定向包围盒和仿真碰撞几何，以确认盘沿附近哪些位置存在接触面。

## What Changes

图像视图增加「碰撞体」列表，以青色实线显示所选物体当前生效的 MuJoCo 碰撞几何。包围盒可同时显示。Studio 3D 使用其独立的碰撞盒控件。

## Capabilities

### New Capabilities

- `world-object-collision` 提供 World State 图像中的物体碰撞体线框。

## Impact

Console 在选中物体时通过现有状态请求读取碰撞几何。
