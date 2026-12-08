## Context

### 设计目的

操作者查看装洗碗机回合时，大块的红色墙、地板和背板覆盖了餐具。主要物体应清晰可见，结构件的尺寸仍能按需检查。

## Goals / Non-Goals

更新 Ego Runtime 的显示和 Console 的叠加层。沿用感知轨迹、世界状态和 Observer 的关联结果。见[规格](specs/ego-state-display/spec.md)。

## Decisions

### 设计逻辑

Ego Runtime 根据轨迹类别选择线框、填充或省略显示，并从 Ego State 渲染 JPEG。Console 复用当前轨迹的位置和朝向，在操作员侧高亮选中框，并从 Observer 的匹配中查找真值框。技能执行器在接收收据时保存绑定的 Ego 实体 ID，Ego API 从当前运行作业返回这些 ID。Console 在当前 Episode 和机器人匹配时用金色标出这些实体，并保留青色手动选择。策略只提供运行状态时，界面显示状态提示。

### 模块图（UML 组件图）

```plantuml
@startuml
component "Ego Runtime" as ego
component "Ego State 画面" as view
component "Console 叠加层" as ui
component "World Host / Observer" as host
ego --> view : 轨迹与自我位姿
ego --> host : 运行中的技能和绑定实体
ui --> view : JPEG
ui --> host : 当前轨迹与匹配真值
@enduml
```

### 部署图

沿用[单机部署图](../../design/architecture.md#部署视图)。Ego Runtime 输出预览，浏览器通过 World Host 获取预览、轨迹和匹配结果。

### 关键取舍

以空间轮廓保留墙和柜体的位置。导入场景若将大型固定件标成普通物体，边长达到 0.75 米的估计框也用低对比度线框。开启 2σ 时只画所选轨迹的误差圈。地板参考面只保留一层，背板和地板轨迹仍可选择检查。任务规划继续读取原 Ego State。

## Risks / Trade-offs

核对 RoboCasa 厨房和普通任务在低对比度显示下仍能看清物体，并验证渲染缓存。

## 设计变更历史

| 日期 | 原决定 → 新决定 | 原因 |
| --- | --- | --- |
| 2026-12-08 | 按结构类别弱化背景、可同时显示多个误差圈 → 大型估计框也用线框，误差圈聚焦选中对象 | 剩菜场景有未识别为结构的高柜和电器，多个误差圈同时开启时遮挡了任务目标。 |
