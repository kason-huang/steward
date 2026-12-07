# 机器人会话选择技能配置与编排规则

## Why

如今 Console 的「代码策略 / 混合策略」同时决定模型绑定、工具注册和提示词。操作者想表达的其实是两个选择：这次会话可以用哪些技能实现，以及 S2 应当怎样从中选择。

本变更采用「机器人任务会话与技能」领域模型。模型说明本体、技能实现、会话配置和编排规则之间的关系。[领域模型与概念说明](../../../self/design/robot-session-execution/README.md)

## What Changes

- **BREAKING** 机器人新会话改用 `skillConfigId` 和 `orchestrationRuleId`。删除旧会话协议的 `mode` 和 `policyId`，同步修改调用方。
- 技能定义文件声明标识、用途、能力描述和实现。配置作者决定一个技能覆盖多大范围。厨房首批配置包含坐标导航和厨房操作；一个厨房操作技能可服务四项已验证任务。
- 会话预设按实现选择版本和可见性。创建会话时按本体和实际部署解析，随后固定。S2 发现和 Runtime 派发使用同一份选择，缺失项向操作者说明原因。
- 机器人聊天沿用统一的发现、编排、调用和核验流程。Console 可分别查看预设、当轮可用实现和实际调用。

## Capabilities

### New Capabilities

- `session-skills` 约定技能定义、会话选择、执行约束和 Console 呈现。

## Impact

变更覆盖 World Chat、Console、Ego Harness 工具和 Ego Runtime。实施时同步替换活动变更 `add-policy-agent-session` 中关于选择执行模式、旧客户端默认值和混合模式固定优先级的条款。模型服务继续通过部署配置接入，模型训练、编写新的厨房操作程序和更换仿真资产不在本次范围内。[详细设计](design.md) · [行为规格](specs/session-skills/spec.md) · [实施与验收任务](tasks.md)
