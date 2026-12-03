## Why

控制台可能用 Steward 单手机器人的指引向其他本体下发任务。外接 Ego API 重启后，同一个地址还可能指向新实例。

## What Changes

- 通过 Ego API 验证机器人、本体和运行时实例，并用同一个绑定生成控制台标签、首轮指引和工具端点。
- 实例变化时重新建立会话。外接 Ego API 通过身份发现接入。

## Capabilities

### Modified Capabilities

- `world-robot-access` 增加控制台 Ego 身份绑定。
