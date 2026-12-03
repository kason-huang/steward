---
kind: upgrade-guide
description: "Steward 要求外接 Ego API 和机器人端口提供身份查询。"
---

# Steward 外接 Ego API 的身份信息

[English](guide.md) | 中文

## 变更

此前 `steward world --ego-api` 只需要 API URL。现在主机在启用控制台任务前，会检查 `GET /ego/identity` 返回的身份是否匹配所选场景机器人。`steward ego` 对接的外部机器人端口必须在 `GET /identity` 响应中包含 `robotId`。

## 迁移

1. 用同一个更新后的代码版本运行 World Host 和外接的 `steward ego` 进程。
2. 自定义 API 需返回 [`EgoIdentity`](../../../../steward/src/steward/ego/identity.py) 定义的 JSON 字段。原样返回机器人端口 `GET /identity` 提供的机器人 ID 和本体 ID，每次启动生成新的 `instance`，并声明该实例提供的技能名称、手臂参数、录制和动作预测能力。`instance` 使用 URL 安全字符，并在 `/instance/<instance>` 下提供任务路由，例如 `/instance/<instance>/ego/control`。每个实例只接受自己的路径前缀。
3. 如果使用自定义机器人端口，请在 `GET /identity` 的 `embodiment` 旁添加 `robotId`，值为场景中的机器人 ID。
4. 使用外接 API 的 URL 启动主机，确认控制台的机器人名称与目标场景机器人一致，再下发任务。
