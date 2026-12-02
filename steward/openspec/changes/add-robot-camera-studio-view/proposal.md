# Proposal

## Why

操作员需要从同一台机器人相机查看 RGB 图像和 Studio 实时画面，便于检查机器人的取景。

## What Changes

- 在机器人相机面板提供「图像 / Studio 3D」及 Studio 相机选择。
- Studio 使用所选的仿真相机取景，图像模式保留现有相机列表。
- 上方 World Studio 与下方相机 Studio 可同时打开。组件不可用时保留图像。

## Capabilities

### New Capabilities

- `console-robot-camera` 提供机器人相机图像和实时三维预览。

### Modified Capabilities

## Impact

涉及本机 Console 和已有 Studio 实时流。Ego 的传感器与感知输入沿用现有接口。
