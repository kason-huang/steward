---
kind: upgrade-guide
description: "Steward 机器人会话移除未开放的运动工具，G1 策略执行要求兼容的仿真时钟。"
---

# Steward 依据当前会话筛选机器人工具

[English](guide.md) | 中文

## 变更

旧版 Ego Harness 在运动保护复查时可能仍发布运动工具，本体没有兼容预测技能时也可能回退到模式默认技能。现在保护复查移除运动绑定，预测参数只列出相容的技能。交集为空时，支持查询作业的本体仍可独立使用状态接口。G1 策略动作流要求仿真时钟明确兼容 50 毫秒控制周期。

## 迁移

1. 已保存的程序在启动运动前检查 `tools.skill_run`、`tools.ego_explore` 和所需的 S0 绑定。保护复查期间使用仍开放的观测和作业状态工具。
2. 如果 `tools.ego_predict` 可用，从本会话 SDK 声明中选择技能。如果程序需要当前缺失的预测或运动绑定，报告缺少的能力。
3. 使用 `body_execute_rab_actions` 时，随 Harness 一起更新仿真和 Ego Runtime。通过 `steward up --freeze-idle` 启动 G1，物理步长须整分 50 毫秒。等会话上报后在「S0 直控」确认工具可见。动作批次仍须提供当前观测标识。
