# studio-collision-boxes Specification

## Purpose

让操作者在世界状态的 Studio 3D 视图对照可见模型与盒形碰撞几何，检查物体接触位置和夹爪附近的视觉空隙。碰撞盒仅用于观察仿真。

## Requirements

### Requirement: Studio 3D 可叠加盒形碰撞几何

World State 的 Studio 3D SHALL 允许从当前世界实体列表选择一个物体，并以线框叠加所选实体的盒形碰撞几何。默认无选中实体。

#### Scenario: 打开和关闭叠加

- **WHEN** 操作者选择一个当前物体、换选另一物体或清空选择
- **THEN** 显示所选实体的真实盒形碰撞几何或清空叠加，保留当前可见模型和镜头
- **AND** 叠加随物体更新，切换不重新下载模型

#### Scenario: 所选物体无盒形几何或已移除

- **WHEN** 操作者选择没有盒形碰撞几何的实体，或已选实体从场景移除
- **THEN** Studio 不显示之前选中的线框，无盒形几何时界面提供提示

#### Scenario: 切换其他视图

- **WHEN** 操作者查看世界图像预览或机器人相机
- **THEN** 这些视图继续使用自己的显示选项
