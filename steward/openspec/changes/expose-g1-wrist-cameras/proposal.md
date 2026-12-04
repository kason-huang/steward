## Why

MuJoCo G1 的左右腕视角已存在于策略观测中。普通 Ego 会话只上报头部相机，操作员无法切换腕视角，S1 抓取也缺少停靠后的近距离 RGB-D 证据。

## What Changes

- 普通 G1 仿真注册左右腕 RGB-D 传感器、同步标定和 Console 视角。
- 抓取在接近目标后尝试使用工作侧腕部 RGB-D 细化位置。视野受遮挡或数据无法关联时沿用已有的抓取核验。

## Capabilities

### New Capabilities

- `g1-ego-wrist-cameras` 描述普通 G1 会话的双腕成像与近距复定位。

### Modified Capabilities

## Impact

涉及 G1 MJCF 与旧场景加载、普通相机 API、Console 和 S1 抓取。RAB 继续使用现有策略视角与动作时序。
