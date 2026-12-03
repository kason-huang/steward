## Why

原版 RobotAgentBench G1 策略输出 20 Hz 原生全身动作。Steward 的 S0 目前逐个控制末端、夹爪、底盘和升降柱，无法保持这些通道的帧内同步。

## What Changes

- 给 G1 增加 S0 全身动作批次和策略观测，接收原版物理单位的 22 维动作。
- 提供使用上游 InternVLA 协议的策略接入示例。验收覆盖接口、MuJoCo 动作和时序。策略任务得分与真机验证另行验收。

## Capabilities

### Modified Capabilities

- `world-robot-access` 增加 RobotAgentBench G1 策略的受控动作与观测。
