# Spec Delta

## Purpose

允许操作员在 Steward Console 观察仿真机器人已经注册的相机视角，切换图像和实时三维预览，并与上方的世界视图同时进行对照。

## ADDED Requirements

### Requirement: 机器人相机支持图像与 Studio 3D 切换

Console SHALL 默认显示机器人相机图像，并支持用 Studio 3D 查看所选相机的实时画面。三维预览 SHALL 使用该相机在当前仿真中的安装位置、朝向和镜头参数。

#### Scenario: 选择一台相机并切换预览

- **WHEN** 操作员切到机器人相机的 Studio 3D 模式并选择一个当前可用的传感器
- **THEN** Studio 取景跟随该相机且上方的 World Studio 保留原有视角
- **AND** 切回图像后恢复 RGB 预览，再次切到 Studio 时保留仍可用的相机选择

#### Scenario: 场景或环境无法提供选中的预览

- **WHEN** 选中的相机在载入场景时消失，或本机没有可用的 Studio Web Viewer
- **THEN** Console 使用当前场景的可用相机，或者回到图像视图并显示原因
