## ADDED Requirements

### Requirement: G1 向 S2 提供受控的 S0 工具

G1 仿真 Ego Harness SHALL 提供 S0 底盘微调、双侧 TCP 控制、夹爪开合、运动状态和相机读取，且运动指令经已有控制权与保护检查。

#### Scenario: 受控任务发出运动指令

- **WHEN** S2 在持有控制权的任务中调用受支持的合法 S0 运动指令
- **THEN** S0 执行并从新采样的反馈确认目标

#### Scenario: 选择手臂和夹爪

- **WHEN** S2 调用 `body_set_pose`、`body_set_gripper` 或 `ego_gripper_pose`
- **THEN** S0 使用 `arm` 所选的 `left` 或 `right`，省略时使用 `left`，并返回所选手臂的反馈
- **AND** 手臂位姿指令可使用共用升降柱，一次指令选择一只手臂

#### Scenario: 独立调整共用升降柱

- **WHEN** S2 在持有控制权的任务中以 `body_set_lift` 指定限位内的绝对行程
- **THEN** S0 仅更新升降柱目标，返回编码器确认的位置，`ego_motion_status` 也可读取实测行程
- **AND** 超限的升降请求在执行前被拒绝

#### Scenario: 加载缺少右手 TCP 的 G1 场景

- **WHEN** 加载已保存且缺少右手 TCP 的 G1 场景
- **THEN** 右手 TCP 和原生夹爪可通过同一 S0 接口使用，并保留已保存的关节设置

#### Scenario: 控制权缺失或目标不可达

- **WHEN** S2 发出缺少控制权、与当前运动冲突或超出本体约束的命令
- **THEN** S0 拒绝命令，且不下发该运动
