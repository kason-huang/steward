# Spec Delta

## ADDED Requirements

### Requirement: G1 可运行 Alex 来访场景

Steward SHALL 提供可复跑的 Phase 0 原版整屋场景 `phase0-rab-host-guests-original`，以 RobotAgentBench `host_guests` 第 1 个保存配置为来源，供 `agibot-g1` 在同一个 MuJoCo Episode 准备茶点并整理会客区。

#### Scenario: 装载和重置会客区

- **WHEN** 操作员使用有效的场景和 G1 资产装载或重置该场景
- **THEN** Console 显示原版连通的客厅和厨房、原家具及物件布局，G1 从保存配置的出生位置启动
- **AND** 雪碧、奥利奥、书、木托盘和边桌凭原版对象绑定参与验收
- **AND** 重置恢复规定初态，并清空上一 Episode 的任务证据

#### Scenario: 在新机器加载原版会客区

- **WHEN** 操作员从完整 checkout 或 Steward wheel 使用新的数据目录打开该场景，且未配置资产覆盖路径
- **THEN** Steward 使用随项目交付的原版整屋与 G1 归档加载 Episode

#### Scenario: G1 在厨房原始出生点转身

- **WHEN** G1 在原始出生点通过 S0 累计原地左转 180°，且没有新增障碍
- **THEN** G1 完成转身，转角柜斜边外的空地不会触发碰撞保护，柜身和台面仍参与物理碰撞
- **AND** 已生成的原版场景在重新装载时同样使用修正的原装碰撞体，保留自定义碰撞设置

#### Scenario: 所需资产不可用

- **WHEN** 操作员请求装载场景且所需资产缺失或不可加载
- **THEN** 系统报告具体资产及原因，本次请求未启动替代场景

### Requirement: Ego Harness 根据来访请求和家庭记忆自主执行

Steward SHALL 将来访请求和公开家庭记忆派发到 Ego Harness，使 Agent 通过 Ego API 观察场景、选择物品和安排操作。评分目标绑定、世界实体 ID、世界位姿与分项真值仅供世界侧使用。

#### Scenario: 从默认出生点开始招待任务

- **WHEN** 操作员以自主模式启动 Alex 来访场景
- **THEN** Agent 收到 Alex 即将来访的请求和记有其茶点偏好与书籍收纳习惯的家庭记忆
- **AND** 初始输入没有子任务指令清单、目标实例标识或物品的当前状态
- **AND** Agent 可自行决定动作顺序，在同一 Episode 中完成操作

### Requirement: 招待客人结果由世界侧物理证据判定

Steward SHALL 为脚本基线和 Ego Harness 运行使用相同的世界侧判定，报告各项物理结果、货架干扰品的最终状态和整体结果。

#### Scenario: 茶点已备好且书已归位

- **WHEN** Episode 结束时，两件正确的茶点均已释放、位于同一木托盘内且由其支撑，书已释放并由边桌支撑，干扰品仍由原货架支撑
- **THEN** 世界侧报告三项均完成且整体成功

#### Scenario: 只完成部分准备工作或此前结果被破坏

- **WHEN** Episode 结束时，至少一项物理条件不满足，包括摆错物品、仍有目标被夹持、已放好的茶点被撞出托盘，或干扰品离开货架
- **THEN** 世界侧报告整体未成功，并保留各项观察结果和本轮终止原因
