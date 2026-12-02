# Design

## Context

`StewardHost` 在装载 Episode 时将选定本体编译进 MuJoCo 场景。Ego Runtime 通过机器人端口读取传感器和发送控制指令。现有 `cup_to_table` 脚本通过 Ego API 查找、抓取和放置，回归从世界状态读取支撑关系，并检查 Observer 的泄漏记录。

## Goals / Non-Goals

沿用本体注册、Episode 生命周期、机器人端口和 Ego 技能接口完成[规格中的回归](specs/world-robot-access/spec.md)。设计范围见[提案](proposal.md)。

## Decisions

### 本体资产与转换

以 [RobotAgentBench 资产发布版 0.1.7](https://huggingface.co/datasets/AetherLabs-AI/RobotAgentBench-assets) 和评估器提交 `fa207f5` 为初始核对基准。后端引用 `G1_omnipicker/robot.usda`。首个实验应从资产清单和后端引用确认使用的 USD 层与依赖，记录实际输入版本及校验值，再用 Steward 的 MuJoCo 4.0 USD 工具尝试转换，检查转换产物能否在项目锁定的运行环境中加载。

转换产物采用原生 MJCF，通过 MuJoCo 的原生模型挂载加入厨房。MuJoCo 的 USD 解码器已验证能读取 G1 的四个夹爪闭链约束。转换步骤保留四个 `connect`、恢复源模型中的线性联动，并排除闭合销轴两侧相连刚体的内部碰撞。夹爪和杯子的物理接触仍由 MuJoCo 求解。转换保留网格顶点和三角面，清除无法回读的逐面 UV 数据。

运行时加载项目文档指定的本地转换产物。场景实体记录用于控制、碰撞范围和传感器索引的本体元数据，闭链物理由挂载模型持有。模型输入、转换参数与资源版本记录在 [验证记录](validation.md)。

### 本体选择与控制

复用 `embodiments.py` 注册、`--body` 选择和 Ego 进程启动路径。准备或加载 G1 产物时，及早校验必需资源、关节和执行器。用户选定的本体决定 Episode 使用的模型。缺失项随装载错误返回，供调用方补充配置后重新请求。

世界侧负责 MuJoCo 执行器和传感器。Ego 侧适配选定机械臂、底盘及夹爪，沿用现有的探索、抓取和放置流程。首版使用平面位置控制底盘、左臂与原生夹爪。Ego 用实测关节反馈计算末端位姿，用逆运动学将抓放目标映射到原生关节。抓放时先在支撑面上方伸出，再垂直下降。运输时保持夹持姿态，MuJoCo 以双侧指尖接触检测持杯。头部仿真 RGB-D 相机复用现有帧接口及 Phase 0 理想检测通道。

### 验收与真值访问

任务脚本只接收 Ego API 地址。它通过机器人视角完成从查找到放置的全流程。断言端从世界侧检查杯子由桌面支撑、夹爪已释放，并检查 Observer 报告。G1 复用世界侧现有的真值访问限制。用真实 G1 转换产物做独立的端到端验收，缺少资产时明确记录该项未执行。

## Risks / Trade-offs

- **USD 组合与 PhysX 特性。** 先验证引用解析、关节树、限位、惯量和夹爪联动，再验证固定初始姿态、底盘运动以及夹持与释放。通用导入报告是静态转换证据，MuJoCo 实测用于验收控制和接触。
- **厨房适配。** 在同一 `phase0-kitchen` 任务布置中测量出生点间隙、相机可见性和抓放可达性。若要变更任务布局才能通过，先记录失败证据并复核首版范围。
- **资产来源。** [G1 资源的上游公告](https://huggingface.co/datasets/AetherLabs-AI/RobotAgentBench-assets/blob/main/NOTICE.md)列出 CC BY-NC-SA 4.0。首版以本地准备为交付方式，并记录所用资产和相应许可。
