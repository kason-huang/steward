# Design

## Context

Steward 的 `agibot-g1` 已在 `phase0-kitchen` 用原生左夹爪完成杯子搬运。补货任务新增货架取物和带边沿托盘放置，验收还需要区分托盘承托与其下的桌面承托。

## Goals / Non-Goals

复用 G1、MuJoCo 和 Ego API 跑通一个固定场景的单件 `stock_wooden_tray`。首版交付本地通过或失败与阶段证据。上游完整库存、保存实例、Isaac Sim 环境和 7 分制等价验证见 [提案](proposal.md) 的范围。

## Decisions

### 上游任务与资产

锁定 RobotAgentBench 提交 [`fa207f52` 的任务适配器](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/backends/profiles/room/short_tasks/tasks/stock_wooden_tray/adapter.py)及模型已使用的资产发布版 0.1.7。适配器允许 1–4 件，首版选择已登记的 `grapefruit_can`。沿用货架、目标罐和小木托盘的角色。优先从锁定资源中取得目标罐碰撞几何与外观，使用 Steward 场景夹具搭建桌面、托盘和开放货架层。记录资源路径、许可证、校验值、转换和几何差异。

### 控制与评估

场景提供可用于感知的物品和容器名称。脚本使用现有 Ego 探索、预测、抓取和放置接口定位罐子与托盘。世界侧以 Episode 身份跟踪目标罐及其源、目的支撑。取物阶段依据夹持接触、原货架分离和连续仿真时钟。完成阶段要求同一罐子未被持有、罐子水平投影在托盘内区且由托盘承托。评分的绑定、支撑及接触证据仅供世界侧验收。

上游 [取货过程规则](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/backends/profiles/room/evaluation/tasks/shelf_pick/process_rules.py)要求离架持有 3 秒。复用这一时间条件，时钟回退、接触中断或 Episode 更换会清空当前计时。局部阶段证据允许诊断失败。本地结果不计算上游邻物碰撞扣分、抓错物扣分或总分。

## Risks / Trade-offs

- 罐体尺寸、摩擦和货架净空需要实测。先检查 G1 是否能稳定离架、搬运和向托盘降低，再把场景与脚本接通。记录实际支撑高度与夹爪接近路径。
- 托盘边沿可能妨碍夹爪退出。用托盘局部坐标和实际物理支撑共同验证放置，加入目标落在餐桌和边沿的失败样例。
- 本地验收依赖 G1 转换包和目标罐资产。缺失时提供明确的准备信息，验收记录注明实际运行条件。
