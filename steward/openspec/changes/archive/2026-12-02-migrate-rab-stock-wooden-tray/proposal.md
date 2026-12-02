# Proposal

## Why

G1 已在 Steward 完成杯子上桌。引入一个有指定物品与指定容器的 RobotAgentBench 短任务，可以验证同一套 Ego 技能能否复用于有物品选择和托盘内放置要求的任务。

## What Changes

- 将 RobotAgentBench 的 `stock_wooden_tray` 单件任务移植为 Steward 的 Phase 0 MuJoCo 场景。固定一个目标品类 `grapefruit_can`，从零食架搬到小木托盘。
- 提供可无模型密钥复跑的脚本和世界侧结果。检查罐子从原货架被抓起，保持夹持，最终在小托盘内释放并受托盘支撑。
- 首版范围为固定本地场景和单个目标。原房间、完整货架库存、多件任务、上游保存实例库及官方基准分数等价性留待单独变更。

## Capabilities

### New Capabilities

### Modified Capabilities

- `world-robot-access` 增加 G1 补货短任务和独立的世界侧验收。

## Impact

涉及 Steward 场景资产、任务脚本、MuJoCo 验收和运行说明。复用现有 G1 原生本体、Phase 0 感知、Ego API 及 Observer。
