## Context

### 设计目的

选择 RoboCasa 台面后，操作者需要看到实际碰撞盒的范围。场景有数十个对象，搜索应以名称或 ID 缩小候选列表。

## Goals / Non-Goals

更新 Studio 选择器、World Host 的选择反馈与 Studio 线框。沿用当前碰撞盒选择接口和 MuJoCo 模型。见[规格](specs/studio-collision-boxes/spec.md)。

## Decisions

### 设计逻辑

Console 从当前 World State 取得候选，在浏览器中筛选。选择结果提交给 World Host，Studio 根据物体归属、碰撞标志、退役几何和当前剖切范围生成线框，并以同一批几何计算返回的显示数量。

### 模块图（UML 组件图）

```plantuml
@startuml
component "Console 搜索与选择" as ui
component "World Host" as host
component "Studio World View" as studio
component "WorldSim" as sim
ui --> host : 对象列表、选择
host --> studio : 更新叠加
studio --> sim : 查询碰撞盒与位姿
@enduml
```

### 部署图

沿用[单机部署图](../../design/architecture.md#部署视图)。本次涉及浏览器与仿真主机的 Console HTTP 接口，以及同一 World Host 进程内的 Studio 数据流。

### 关键取舍

在浏览器内筛选现有对象列表，输入期间无需向 World Host 发送请求。由 Studio 对实际叠加的几何计数，使结果提示和渲染一致。

## Risks / Trade-offs

用含默认隐藏碰撞组的几何验证线框，同时核对清空选择和更换物体。

## 设计变更历史

| 日期 | 原决定 → 新决定 | 原因 |
| --- | --- | --- |
