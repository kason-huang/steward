# Proposal

## Why

「机器人工具」目前把感知与核验、S1 技能、S2 能力库和 S0 直控放在同一级。操作者要从分立的预测入口、执行入口和技能选项中拼出一个技能的用法。

## What Changes

- 将「机器人工具」栏按 S2、S1、S0 排列，默认只展开 S1。
- S2 保留能力库，并显示当前会话的调用方式。S1 以技能卡为主，展开后展示接口、参数与调用顺序，通用工具集中在下方并默认收起。技能卡随当前会话目录更新，上报前用当前本体技能做预览。
- S0 分为「控制」和「读取反馈」。不可用接口及原因集中在默认收起的分区。
- 同一机器人和会话内的刷新保留展开状态，切换机器人或新开会话时恢复默认布局。

## Capabilities

### New Capabilities

### Modified Capabilities

- `ego-tool-visibility` — 更新当前会话能力在 Console「机器人工具」栏的展示要求。此能力目前由 [统一工具注册变更](../unify-ego-harness-tool-registration/specs/ego-tool-visibility/spec.md) 定义。

## Impact

交付范围是 Console「机器人工具」栏及其展示测试。首版排除可复制调用示例、其他 Console 栏目的调整，以及工具注册、调用权限、API 契约和策略运行时的变更。
