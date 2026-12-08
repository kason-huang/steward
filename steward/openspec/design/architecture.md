# Steward 总体设计

本页记录跨变更适用的模块职责和数据流。完整设计与协议参考见 [Steward 系统设计](../../../steward.md)。单次变更的方案、迁移和风险写在 `openspec/changes/<change>/design.md`。

## 模块和数据归属

| 模块 | 职责和调用方向 |
| --- | --- |
| Python CLI 与 World Host | `steward` CLI 启动仿真进程。World Host 通过 World Control API（WCA）加载和重置 Episode，维护世界状态与仿真时钟。仿真以 MuJoCo 为物理后端。 |
| Ego Runtime | 从机器人端口读取传感器并发送执行器命令。每个运行时维护自己的 Ego State，暴露感知、预测和技能接口。Episode 重置后重新建立 Ego State。 |
| World Harness 与 Ego Harness | `dsh/` 的 Cordis 插件通过 DeepSeek Harness profile 组合运行。World Harness 经 WCA 编排场景，Ego Harness 经 Ego API 调用机器人能力。 |
| Observer | 读取世界状态和机器人遥测，对照真实仿真结果评估任务，并向世界侧报告。 |

```plantuml
@startuml
left to right direction
component "World Harness" as wh
component "Ego Harness" as eh
component "World Host" as host
component "Ego Runtime" as ego
component "MuJoCo 仿真" as sim
component "Observer" as observer
wh --> host : WCA
eh --> ego : Ego API
ego --> host : 机器人端口（传感器、执行器和遥测）
host --> sim : 管理 Episode 与仿真步进
observer --> sim : 读取世界状态
host --> observer : 转交机器人遥测
@enduml
```

## 部署视图

本图适用于单机 MuJoCo 仿真，包含 `steward up` 启动的 World Host、每台机器人的 Ego Runtime，以及启用 Harness 时由 Console 启动的会话进程。

```plantuml
@startuml
left to right direction
node "操作者环境" {
  artifact "浏览器" as browser
}
node "Steward 仿真主机" {
  artifact "World Host 进程（Console、MuJoCo、Observer）" as host
  artifact "Ego Runtime 进程（每机器人一个）" as ego
  artifact "World Harness 会话进程" as wh
  artifact "Ego Harness 会话进程" as eh
  folder "Steward 数据根（场景、资产、runs/）" as data
}
browser --> host : HTTP Console
wh --> host : HTTP WCA
eh --> ego : HTTP Ego API
ego --> host : HTTP 机器人端口
host --> data : 读取场景与资产、记录运行结果
ego --> data : 写入机器人运行日志
@enduml
```

## 跨模块设计约定

- 世界状态由仿真侧持有，机器人端口只暴露机器人所需的接口。可观察行为见[世界与机器人访问](../specs/world-robot-access/spec.md)。
- Episode 装载和重置由 World Host 管理，Ego Runtime 跟随 Episode 身份变化重建感知状态。可观察行为见 [Episode 生命周期](../specs/episode-lifecycle/spec.md)。
- DeepSeek Harness 集成遵循[上游扩展点与兼容原则](../../../steward.md#7-防止与上游分叉的原则)，经 profile 启动。跨包配置变化通过插件测试和组合配置快照检查。
- 涉及外部协议、持久化或状态恢复的方案，在对应变更中记录版本、失败时可见的状态、恢复方式和待验证假设。
