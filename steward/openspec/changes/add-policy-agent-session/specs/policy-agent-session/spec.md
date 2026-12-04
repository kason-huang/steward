# Policy Agent 会话

## Purpose

操作者可在 Steward 中选择独立的 Policy Agent 会话，使用学习策略持续执行完整的机器人任务，并通过同一套仿真初态与独立物理评分验证不同策略的运行结果。

## ADDED Requirements

### Requirement: 机器人执行模式绑定会话

Console SHALL 在创建机器人会话时选择「代码策略」或「Policy」，在该 Session 的续聊与页面刷新后保留模式。切换模式 SHALL 开启新 Session。

#### Scenario: 进入 Policy 会话

- **WHEN** 操作者从代码策略切换到 Policy 并发送任务
- **THEN** 使用新的 Session ID 以及 Policy 模式，当前模型请求使用该模式的提示与工具目录
- **AND** 先前代码会话的消息、工具说明和程序不会参与新请求

#### Scenario: 继续现有会话

- **WHEN** 操作者刷新 Console 或在同一 Session 继续操作
- **THEN** Console 和 Harness 使用该 Session 绑定的模式
- **AND** 旧客户端创建会话时省略模式字段会得到代码策略，旧 Session 继续使用代码策略

#### Scenario: 切换时有活动任务

- **WHEN** 当前机器人仍有活动任务，操作者请求切换执行模式
- **THEN** Console 提示先停止任务并确认停稳，服务端拒绝同时启动第二个模式的任务

### Requirement: Policy 会话只开放整任务策略入口

默认 PTC 下，Policy Session SHALL 把 `run_code` 作为顶层调用入口，并只在 `tools:sdk` 和程序执行绑定中开放 `policy_run`。Console SHALL 使用本轮上报的同一目录。

#### Scenario: 首次模型请求和工具目录

- **WHEN** 已选定兼容的策略、G1 本体和初态，Policy Session 组装第一次模型请求
- **THEN** 模型通过 `run_code` 只能调用 `policy_run`，Console 显示本轮的 Policy 入口及待上报或已确认状态
- **AND** 模型请求、实际绑定和 Console 可用目录中均不包含 `ego_predict`、`skill_run`、S0 直控及代码能力库接口，`pick` 等预测枚举不会沿用上轮目录

#### Scenario: 猜测旧工具名或重放旧程序

- **WHEN** Policy Session 按名称调用旧的技能或直控入口，或试图用旧会话的执行身份发动作
- **THEN** 调用被拒绝，机器人没有因为该请求推进动作

#### Scenario: 模型或部署条件不匹配

- **WHEN** 操作者选择 Policy，但策略配置缺失、本体不匹配、观测不兼容或 RAB 20 Hz 时序条件不成立
- **THEN** Console 显示具体原因，任务启动被拒绝
- **AND** 机器人不会切换到代码策略或其他模型执行这条指令

### Requirement: Policy 作业持续执行一个机器人任务

`policy_run` SHALL 为当前任务启动一个独占运动控制的作业。它读取机器人侧观测，按策略推理结果执行新动作批次，并存续到任务终止。

#### Scenario: 发起工具返回后继续运行

- **WHEN** Policy Session 发起 `policy_run` 并收到作业标识，随后 Harness 回合结束
- **THEN** 同一作业继续读取最新观测、推理和执行动作，使用操作者提交的任务指令及本轮选定的策略
- **AND** Console 持续显示模型、作业状态和已执行批次

#### Scenario: 重复启动或其他控制竞争

- **WHEN** 同一任务重复发起启动，或者其他任务在此作业运行时申请机器人运动控制
- **THEN** 重复启动返回原作业及其状态，其他任务的运动申请被拒绝
- **AND** 该请求不会额外提交一次动作批次

#### Scenario: 取消、保护、场景重置或推理失败

- **WHEN** 操作者停止、运动保护生效、Episode 变化、推理超时或策略返回无效动作
- **THEN** 当前作业停止提交新动作并终止，运行时拒绝该作业的迟到结果
- **AND** Console 显示明确的终止原因，待运动停止后才能由新作业获取控制权

#### Scenario: 完成或预算耗尽

- **WHEN** 可信任务评估端确认达标，或本轮仿真步数或运行时长达到配置预算
- **THEN** 控制端终止该作业并上报对应原因，耗尽预算时保留已经取得的进度

### Requirement: Policy 验证使用独立物理评分

Steward SHALL 使用同一场景的现有物理判据评估 Policy 运行，并保存足以复查初态、策略和终态的报告。策略推理只接收获准的任务输入和机器人观测。

#### Scenario: 运行 G1 木托盘补货

- **WHEN** 操作者通过 Policy Session 在 `phase0-stock-wooden-tray` 运行任务
- **THEN** 世界侧检查指定罐子离开货架后的连续夹持、释放和最终由木托盘支撑等证据
- **AND** 运行报告记录初态标识、任务指令、执行模式、适配器和 checkpoint、本体及动作配置、执行批次计数、仿真步数和时间、终止原因、部分进度与最终评分
- **AND** 世界真值、标准答案和评分只出现在评估与报告端

#### Scenario: 使用兼容的另一个策略

- **WHEN** 操作者在新运行中选择另一款满足同一 G1 接口的策略配置
- **THEN** 两轮可使用相同初态与同一评分规则，报告分别识别实际使用的策略和适配器
