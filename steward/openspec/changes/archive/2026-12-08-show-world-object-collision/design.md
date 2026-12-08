## Context

### 设计目的

选中盘子后，操作者可在同一幅 World State 图像上对照圆形碰撞体、盘子外观和矩形包围盒。

## Goals / Non-Goals

Console 图像预览复用已有投影与画布。碰撞计算及 Studio 3D 的几何叠加继续由各自模块负责。

## Decisions

### 设计逻辑

浏览器只为当前选择发送 `GET /console/state?collision=w:plate`。World Host 查询选中物体的 MuJoCo 碰撞几何，获取编译后的尺寸和实时姿态，并返回世界坐标顶点和索引边。浏览器校验响应的实体 ID 与当前选择一致后投影。Studio 3D 模式暂停请求图像碰撞体。没有有效几何时返回空线框。

### 模块图（UML 组件图）

```plantuml
@startuml
component "Console 图像视图\nconsole.html" as console
component "Console 状态\nconsole.py" as state
component "碰撞体线框\ncollision_view.py" as wire
component "WorldSim · MuJoCo 模型与姿态" as sim
console --> state : GET /console/state?collision=实体 ID
state --> wire : collision_wireframe
wire --> sim : 查询编译几何及世界姿态
@enduml
```

### 部署图

沿用[总体设计](../../../design/architecture.md#部署视图)中浏览器与 World Host 的 HTTP 链路。线框在浏览器绘制。

### 关键取舍

复用图像叠加层可同时显示包围盒和碰撞体。网格使用凸包边，简单几何按编译尺寸生成线框。

## 设计变更历史

| 日期 | 原决定 → 新决定 | 原因 |
| --- | --- | --- |
