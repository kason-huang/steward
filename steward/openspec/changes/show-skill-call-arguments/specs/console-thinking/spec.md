## ADDED Requirements

### Requirement: 活动日志显示技能调用参数

Console SHALL 在机器人活动日志中显示 S0、S1 和 S2 调用的已记录实参。

#### Scenario: 查看短参数或展开长参数

- **WHEN** 操作者查看抓取预测、运动控制、执行收据或能力库调用
- **THEN** 同一调用行显示已有的参数名称和值
- **AND** 长参数提供展开入口，在当前会话按需读取完整 JSON
