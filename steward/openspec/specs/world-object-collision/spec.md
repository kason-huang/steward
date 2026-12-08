# world-object-collision Specification

## Purpose

在 World State 图像视图中对照物体外观、定向包围盒和实际参与接触的几何，以检查盘沿、抓取点和放置面的接触范围。

## Requirements

### Requirement: World State 图像可显示物体碰撞体

World State 图像视图 SHALL 提供独立的碰撞体列表，并线框显示单个选中物体的有效 MuJoCo 碰撞几何。

#### Scenario: 对照圆形碰撞体与包围盒

- **WHEN** 操作者选择盘子的碰撞体并开启同一盘子的包围盒
- **THEN** 图像以青色实线显示圆形碰撞体，并同时以黄色虚线显示包围盒
- **AND** 线框随物体姿态和相机变化更新

#### Scenario: 清除或切换视图

- **WHEN** 操作者清空选择、所选物体没有有效碰撞几何、物体从场景移除或切入 Studio 3D
- **THEN** 图像碰撞体线框消失，Studio 3D 保留独立的控件
