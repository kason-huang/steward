# world-object-bounds Specification

## Purpose

操作者可在 Console 的 World State 图像主视图中查看所选物体的三维包围范围，并与仿真图像对照。

## Requirements

### Requirement: World State 图像可显示物体包围盒

World State 图像视图 SHALL 提供当前物体和家具的选择列表，用虚线显示单个选中实体的三维定向包围盒。默认不显示包围盒。

**Priority** P1。**Rationale** 操作者需要直接对照物体图像与仿真包围范围。

#### Scenario: 切换要显示的物体

- **WHEN** 操作者选中物体或换选另一物体
- **THEN** 图像仅显示当前所选物体的虚线包围盒
- **AND** 包围盒随物体姿态和相机变化更新，独立于物体标签开关

#### Scenario: 清除包围盒

- **WHEN** 操作者清空选择，或当前物体从场景移除
- **THEN** 列表不再选中物体，图像不显示包围盒
