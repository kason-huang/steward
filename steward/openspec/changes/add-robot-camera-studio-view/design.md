# Design

## Context

图像预览已经按机器人和传感器 ID 定位 MuJoCo 相机。World Studio 发布当前 WorldSim 的模型和物理状态，使用自由镜头和入口近侧墙剖切。

## Goals / Non-Goals

给机器人相机提供只读 Studio 预览。保持物理相机内部参数与机器人感知输入。

## Decisions

在操作员的本机 World Host 上提供独立的相机 Studio 流。每次发布从当前模型解析注册的相机 ID，使用固定模型镜头；使用场景原有的墙体。上方 World Studio 继续使用自己的镜头和可见性。界面只在相机 Studio 模式下启动窗口，切回时恢复原有图像轮询。

## Risks / Trade-offs

每个 Web Viewer 首次打开时加载自己的场景模型。首版下方只同时展示一台 Studio 相机。复用相机流切换当前镜头。
