## ADDED Requirements

### Requirement: Studio 3D 碰撞盒对象可搜索

Studio 3D SHALL 提供按名称、类别或 ID 筛选当前场景对象的搜索入口。

#### Scenario: 筛选对象并选择

- **WHEN** 操作者在碰撞盒选择器旁打开搜索并输入名称、类别或 ID
- **THEN** 候选列表只提供匹配项，搜索本身保留已显示的叠加
- **AND** 选择匹配项后按当前对象更新叠加

### Requirement: Studio 3D 可显示默认隐藏的盒形碰撞几何

Studio 3D SHALL 叠加所选对象的有效盒形碰撞几何，包括原模型默认隐藏的碰撞几何组。当前视角剖切排除的几何和导入模型的退役占位几何不参与叠加。

#### Scenario: 选择使用隐藏碰撞组的台面

- **WHEN** 操作者选择使用默认隐藏的几何组的 RoboCasa 台面
- **THEN** Studio 绘制有效碰撞盒的线框，并报告已显示的数量
