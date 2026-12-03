# 世界与机器人访问

## Purpose

约定场景真值、机器人感知和仿真任务结果的访问方式，使机器人能从感知完成任务，评估方能通过独立的世界状态核对结果。

## Requirements

### Requirement: 机器人端口隔离世界控制接口

仿真机器人端口 SHALL 提供机器人传感器读数，并拒绝访问 World Control API 的场景、状态和资产路由。

#### Scenario: 从 Phase 0 厨房的机器人端口读取观测

- **WHEN** 客户端向机器人端口请求 `GET /sensors`
- **THEN** 响应提供机器人观测，且其中没有以 `w:` 为前缀的世界实体 ID

#### Scenario: 从机器人端口请求世界接口

- **WHEN** 客户端向机器人端口请求 `/wca/scene`、`/wca/status` 或 `/assets`
- **THEN** 响应为 HTTP 404

### Requirement: Phase 0 杯子上桌任务可通过 Ego API 完成

Phase 0 厨房任务 SHALL 支持默认本体和 `agibot-g1` 通过 Ego API 完成杯子上桌，并由世界状态提供独立的任务结果证据。

#### Scenario: 在默认厨房通过 Ego API 完成杯子上桌

- **WHEN** 脚本使用 Ego API 在 `phase0-kitchen` 场景执行 `cup_to_table` 任务
- **THEN** 世界状态的 `supported-by` 关系显示杯子由桌面支撑
- **AND** Observer 的报告不包含真值泄漏记录

#### Scenario: 使用 G1 通过 Ego API 完成杯子上桌

- **WHEN** 脚本在选择了 `agibot-g1` 的 `phase0-kitchen` 中仅通过 Ego API 执行 `cup_to_table` 任务
- **THEN** G1 抓取杯子并松开夹爪，世界状态的 `supported-by` 关系显示杯子由桌面支撑
- **AND** Observer 的报告不包含真值泄漏记录

### Requirement: Phase 0 厨房可选择 AgiBot G1

Steward SHALL 支持在 `phase0-kitchen` 显式选择 `agibot-g1`，并使用已配置的本地 G1 资产启动该本体。

#### Scenario: 资产有效时启动 G1

- **WHEN** 用户配置有效的本地 G1 资产，并启动 `phase0-kitchen` 时选择 `agibot-g1`
- **THEN** 仿真加载 G1，且运行状态将本体标识为 `agibot-g1`

#### Scenario: 请求 G1 时缺少可用资产

- **WHEN** 用户选择 `agibot-g1`，但本地资产未配置、缺失或无法加载
- **THEN** 启动失败，错误说明所需的资产配置或无法加载的原因
- **AND** 本次请求没有启动其他本体

### Requirement: G1 可在 MuJoCo 执行单件木托盘补货任务

Steward SHALL 提供可复跑的 Phase 0 `stock_wooden_tray` 场景，使用 `agibot-g1` 将指定的西柚汽水罐从零食架搬入小木托盘。任务策略仅经 Ego API 获取感知与执行动作。

#### Scenario: 从规定初态启动

- **WHEN** 在配置有效 G1 资产后启动补货场景
- **THEN** 目标罐由货架支撑且处于未持有状态，小木托盘由桌面支撑
- **AND** 重载后恢复初态，上一 Episode 的任务证据不影响本次结果

### Requirement: 木托盘补货结果由物理证据判定

Steward SHALL 通过独立的世界侧验收核对同一目标罐的抓取、离架持有和最终支撑，报告成功与各阶段的结果。

#### Scenario: 正确的罐子放入托盘

- **WHEN** G1 实际夹住指定罐子，离开原货架后连续保持双指接触至少 3 秒仿真时间，再在小木托盘内释放
- **THEN** 罐子处于未持有状态，位于小木托盘的内区并由托盘支撑时才报告成功
- **AND** Observer 的报告不包含真值泄漏记录

#### Scenario: 任务未满足物理条件

- **WHEN** 未完成离架持有条件、搬运了其他物品、结束时仍持有目标，或者把目标放在桌面、托盘边缘或地板上
- **THEN** 验收报告未成功，并保留已经观测到的阶段结果

### Requirement: Steward 支持选择仿真渲染外观

`steward up` 和 `steward world` SHALL 接受 `--appearance flat|textured` 并默认使用 `flat`。外观仅改变渲染，场景碰撞、物理和 Phase 0 几何感知保持一致。

#### Scenario: 启动带扫描外观的程序化场景

- **WHEN** 操作员使用 `--appearance textured` 启动含扫描外观的程序化场景
- **THEN** 世界渲染和机器人相机使用已配置的扫描网格、材质和投影
- **AND** 仿真仍使用原来的碰撞体

#### Scenario: 加载场景自带的网格

- **WHEN** 操作员以任一外观模式加载原版 `host_guests`、`merom-house` 或已有自带网格的场景
- **THEN** 仿真继续渲染场景自带的网格和贴图

### Requirement: 控制台任务绑定到已验证的 Ego 实例

控制台 SHALL 验证 Ego API 上报的机器人 ID 和本体与场景一致，并使用同一实例的标签、能力指引及控制和工具端点。

#### Scenario: 接入场景机器人

- **WHEN** Ego API 上报与场景匹配的机器人 ID 和本体，并公布任务能力
- **THEN** 控制台使用该机器人标签和能力生成首轮指引，并发送实例专属请求

#### Scenario: 身份不匹配或端口复用

- **WHEN** Ego API 上报与场景不匹配的身份，或已接入的端口由新实例复用
- **THEN** 控制台不得向不匹配的实例下发任务，旧实例路径无法操作新实例
- **AND** 验证并绑定新实例后，下一次任务开启新会话
