# Spec Delta

## ADDED Requirements

### Requirement: Phase 0 厨房可选择 AgiBot G1

Steward SHALL 支持在 `phase0-kitchen` 显式选择 `agibot-g1`，并使用已配置的本地 G1 资产启动该本体。

#### Scenario: 资产有效时启动 G1

- **WHEN** 用户配置有效的本地 G1 资产，并启动 `phase0-kitchen` 时选择 `agibot-g1`
- **THEN** 仿真加载 G1，且运行状态将本体标识为 `agibot-g1`

#### Scenario: 请求 G1 时缺少可用资产

- **WHEN** 用户选择 `agibot-g1`，但本地资产未配置、缺失或无法加载
- **THEN** 启动失败，错误说明所需的资产配置或无法加载的原因
- **AND** 本次请求没有启动其他本体

## MODIFIED Requirements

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
