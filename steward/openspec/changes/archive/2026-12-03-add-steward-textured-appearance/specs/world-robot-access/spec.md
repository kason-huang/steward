## ADDED Requirements

### Requirement: Steward 支持选择仿真渲染外观

`steward up` 和 `steward world` SHALL 接受 `--appearance flat|textured` 并默认使用 `flat`。外观仅改变渲染，场景碰撞、物理和 Phase 0 几何感知保持一致。

#### Scenario: 启动带扫描外观的程序化场景

- **WHEN** 操作员使用 `--appearance textured` 启动含扫描外观的程序化场景
- **THEN** 世界渲染和机器人相机使用已配置的扫描网格、材质和投影
- **AND** 仿真仍使用原来的碰撞体

#### Scenario: 加载场景自带的网格

- **WHEN** 操作员以任一外观模式加载原版 `host_guests`、`merom-house` 或已有自带网格的场景
- **THEN** 仿真继续渲染场景自带的网格和贴图
