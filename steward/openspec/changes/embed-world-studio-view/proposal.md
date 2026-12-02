# Proposal

## Why

在同一个 Steward Console 中试用浏览器渲染的 MuJoCo Studio 视口，观察当前仿真的机器人和物体。

## What Changes

- World State 提供可切换的 Studio 3D 视图，初始显示现有图像视图。
- Studio 从 WorldSim 读取模型与仿真状态。Console 继续负责操作和仿真时钟。
- 原型支持本机 Console。Studio 接续进入时的近侧墙剖切，此后使用独立镜头。图像视图提供 World/Ego 对照和物体标签。

## Capabilities

### New Capabilities

- `console-world-view` 提供可选的实时 Studio 视图。

## Impact

影响本机 Console 和 World Host 的可选状态发布。Studio 适配使用 MuJoCo 4.0.1 Web Viewer 的模型与状态流，默认视图可独立使用。
