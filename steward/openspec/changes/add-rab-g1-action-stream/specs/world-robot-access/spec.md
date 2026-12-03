## ADDED Requirements

### Requirement: G1 可执行 RobotAgentBench 全身动作批次

G1 Ego S0 SHALL 按 `g1_omnipicker_jointpos20_basevw_v1` 接收物理单位的动作，并在 MuJoCo 中以 20 Hz 执行。

#### Scenario: 执行合法全身动作

- **WHEN** 持有控制权的 S2 根据当前 Episode 观测提交合法动作批次
- **THEN** 同一帧的 20 个关节目标和 2 个底盘速度通道同时生效，每帧覆盖 50 毫秒仿真时间
- **AND** 策略可读取同一时刻的原生关节、底盘状态和三路 RGB 图像

#### Scenario: 拒绝或中断全身动作

- **WHEN** 下一批动作基于过期观测、含无效通道或运动令牌被撤销
- **THEN** S0 在执行前拒绝非法批次，并在运动被撤销后停止应用剩余帧
