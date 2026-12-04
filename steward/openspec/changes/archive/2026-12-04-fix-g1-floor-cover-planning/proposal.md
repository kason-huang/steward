## Why

G1 的底盘碰撞包围盒接近或低于地面。原版会客场景中，物理仿真里的地毯只有视觉网格，Ego 感知却为它生成了约 5 毫米厚的包围盒。导航和抓取停靠因此错误地将这块地毯视为障碍。

## What Changes

- 为 MuJoCo G1 的 S1 规划区分贴地薄覆盖物与家具、抬高的薄板及较高障碍。
- 用当前雪碧任务的观测回放验证停靠，并检查抓取定位风险仍照常计算。

## Capabilities

### New Capabilities

- `ego-navigation` 约定 Ego 导航和操作停靠如何处理地面覆盖物。

### Modified Capabilities

## Impact

涉及 G1 的 ESim 本体配置和 S1 底盘占地规划。真机通行能力、S0 运动保护和目标风险准入沿用各自的现有机制。
