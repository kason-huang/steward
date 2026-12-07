## Why

同一个 Host 的多个 Console 页面每隔五秒提交各自的相机设置。默认图像视图共用设置，仿真停稳后仍会在不同相机之间反复切换。实测同一 Episode 的仿真时间维持 0 秒，画面每次在方位 90° 和 155.6° 之间跳转。

## What Changes

- 将 World State 和 Ego-State 的图像渲染设置按 Console 页面隔离，并在每个页面内保持相机和帧时钟一致。
- 保留未提供页面标识的渲染接口调用方式。Studio 3D 自由相机继续由各浏览器控制。

## Capabilities

### New Capabilities

- `console-rendered-views`：Console 图像视角按页面隔离。

### Modified Capabilities

无。

## Impact

涉及 Console 页面、World Host、Ego API 图像路由和视图渲染生命周期。
