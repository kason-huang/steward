## ADDED Requirements

### Requirement: World State 提供 Studio 3D 视图切换

Console SHALL 默认显示现有 World State 图像，并允许操作员切换到 Studio 3D 或返回图像。

#### Scenario: 切换并返回图像

- **WHEN** 操作员在已装载场景的本机 Console 中切到 Studio 3D，再切回图像
- **THEN** Studio 3D 显示当前场景，返回后图像视图继续更新
- **AND** 操作期间 Ego State 继续显示
- **AND** Studio 3D 首次显示时隐藏切换前同一视角的近侧墙

#### Scenario: Studio 组件不可用

- **WHEN** 使用缺少 Studio Web Viewer 组件的运行环境选择 Studio 3D
- **THEN** Console 显示原因并保留图像视图

### Requirement: Studio 显示当前 Steward 仿真

Studio SHALL 读取当前 WorldSim 的模型与仿真状态，由 Steward 处理场景变化和仿真操作。

#### Scenario: 操作员改变世界或重置场景

- **WHEN** 当前场景的机器人移动，随后操作员重置或装载其他场景
- **THEN** Studio 显示对应的机器人位姿和当前场景模型
- **AND** Studio 的镜头操作不改变 WorldSim
