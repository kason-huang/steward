# Episode 生命周期

## Purpose

约定 World Control API 的 Episode 装载和重置行为，以及重置后机器人感知状态的归属。

## Requirements

### Requirement: World Control API 管理 Episode

World Control API SHALL 接受通过 `POST /wca/episode` 装载已知场景或重置当前 Episode 的请求，并返回操作结果。

#### Scenario: 装载已知场景

- **WHEN** 客户端提交 `action: load` 和一个已知的 `scenario`
- **THEN** 响应的 `scenario` 是请求指定的场景

#### Scenario: 重置当前 Episode

- **WHEN** 客户端对当前 Episode 提交 `action: reset`
- **THEN** 响应包含 `reset: true`
- **AND** 仿真时钟从新 Episode 的起点开始推进

### Requirement: Ego 状态随 Episode 重建

Ego Runtime SHALL 在感知更新收到新 Episode 身份后重新建立 Ego State，清除上一 Episode 的感知轨迹和角色记录。

#### Scenario: 仿真时钟尚未推进时重置

- **WHEN** 世界在仿真时刻为零时重置，且 Ego Runtime 随后读取新 Episode 的观测
- **THEN** Ego Runtime 根据新观测建立感知状态
- **AND** 上一 Episode 记录的角色不会出现在新的 Ego State 中

### Requirement: 拒绝缺少名称映射的 Phase 切换

World Control API SHALL 在缺少名称映射时拒绝切换到 `phase0-misnamed`，并保留原先选定的 Phase。

#### Scenario: 在 Phase 1 请求未配置的名称映射

- **WHEN** 当前显式选择 `phase1` 且未配置名称映射，客户端通过 `POST /wca/phase` 请求 `phase0-misnamed`
- **THEN** 响应为 HTTP 400
- **AND** 当前 Episode 与随后装载的场景继续使用 `phase1` 的传感器配置
