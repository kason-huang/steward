## ADDED Requirements

### Requirement: Console 支持随场景加载选择外观

Console SHALL 提供 `flat` 和 `textured` 两种外观，并通过 `POST /wca/episode` 的装载请求应用。World Control API SHALL 在未提供外观字段时沿用当前模式。

#### Scenario: 从 Console 应用外观

- **WHEN** 操作员在 Console 选择另一种外观
- **THEN** 当前 Episode 继续使用已应用的模式
- **AND** 操作员点击加载后，新的 Episode 使用选中的模式
- **AND** 刷新页面或重置仍显示已应用的模式

#### Scenario: 拒绝无效外观

- **WHEN** World Control API 在场景装载请求中收到不受支持的外观值
- **THEN** 响应为 HTTP 400
- **AND** 当前 Episode 及其外观保持其原有状态
