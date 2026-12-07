# Proposal

## Why

Steward 的混合执行已经在 G1 场景验证过接口和技能回退。要判断学习策略本身能否迁移，需要在同一机器人、场景初态和评分器上对照原版策略与 Steward 的 S2 导航和 S1 策略接管。

## What Changes

- 在原版 RoboCasa365 和 PandaOmron 上固定版本、回合和初态，复现 Xiaomi-Robotics-1 的成功基线。
- 首批验收覆盖 `OpenCabinet`、`StoreLeftoversInBowl` 和 `LoadDishwasher`。以确有跨工位底盘移动的剩菜回合验证 S2 到 S1 的交接；柜门任务验证纯操作接管，洗碗机任务验证多步执行。
- 接入同一策略权重和原版仿真接口，记录导航到位、策略接管、原版物理成功条件、错误和技能回退。分别报告策略达标与技能回退达标。
- 第二轮覆盖 `PrepareCoffee` 的长程执行与恢复。跨房间和穿门另立验证，如纳入首批则独立评估 MolmoSpaces 方案。

## Capabilities

### New Capabilities

- `robocasa-policy-handoff-validation` 提供原生基线、同初态混合对照和可追溯的控制权与任务证据。

### Modified Capabilities

## Impact

独立验证入口新增 RoboCasa365 回合与评分包装、PandaOmron 控制适配、Xiaomi VLA 透传、S2 → S1 编排和浏览器预览。RoboCasa365 原生 MuJoCo 实例运行厨房、机器人本体和评分器。验证入口沿用 `add-policy-agent-session` 的混合执行语义，控制权由独立验证 Runtime 管理。主 Console 的场景加载、实时相机和任务调度接入属于后续工作。[代码模块与职责](design.md#代码模块与职责)
