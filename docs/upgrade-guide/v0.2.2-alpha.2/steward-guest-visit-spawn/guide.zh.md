---
kind: upgrade-guide
description: Steward 原版会客场景的 G1 默认出生点从厨房移到茶几旁。
---

# Steward 会客场景出生点

[English](guide.md) | 中文

## 变更

在 `phase0-rab-host-guests-original` 中，G1 从茶几东侧 `(-1.95, 0.98, 0)` 米处启动，面向西侧的茶几。此前使用录制的厨房位姿。

## 迁移

1. 更新 Steward 后重新加载 `phase0-rab-host-guests-original`。仍使用录制厨房位姿的已有场景会采用新的默认值。自定义出生位姿会保留。
2. 确认 G1 启动时面向茶几，并在重置后回到茶几旁。
