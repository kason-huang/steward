## ADDED Requirements

### Requirement: Console 图像视角按页面隔离

Steward SHALL 在每个 Console 页面独立应用 World State 和 Ego-State 的图像相机设置，并在同一页面内使用相同视角和帧率。

#### Scenario: 同时查看两个不同视角

- **WHEN** 同一 Host 上的两个 Console 页面选择不同视角并持续获取图像
- **THEN** 两个页面 MUST 各自收到对应于本页视角的 World State 和 Ego-State 图像

#### Scenario: 机器人视图重新启动

- **WHEN** 活动 Console 的机器人视图暂时失去配置并恢复
- **THEN** Console MUST 恢复该页面的 Ego-State 视角

#### Scenario: 旧调用方读取渲染帧

- **WHEN** 调用方设置或读取图像视图时省略页面标识
- **THEN** 调用 MUST 使用原有默认视图，且其设置不影响已隔离的页面
