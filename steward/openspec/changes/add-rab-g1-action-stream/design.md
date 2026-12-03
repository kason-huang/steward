## Decisions

- 协议锁定 RobotAgentBench 提交 `fa207f52d8da139f591f9dc590eb002c58f72383` 的 public robot22 和 InternVLA codec。动作顺序由原生关节名定义。夹爪角度直接驱动外关节，内关节继续用原生闭链和 mimic 约束。
- Ego 持有已有任务控制和运动令牌。整批预检后调用机器人端口，在 Steward 时钟的每个 50 毫秒边界原子更新执行器目标。使用冻结空闲模式在批次间等待推理，底盘速度转换为平面驱动位置目标，保留 MuJoCo 的物理响应。
- 策略观测保留上游 34 个具名关节、底盘位姿和速度、三路同步 PNG。相机挂点和针孔参数取自源 USD，MuJoCo 输出针孔图像。现有 Steward 头部 RGB-D 继续独立提供。
- 策略运行器调用原版 InternVLA HTTP codec 与推理端点。运行端提供权重、运行环境及用户指令。以原版 codec 通过和真实 MuJoCo 动作为接口验收，学习策略完成任务属于另一次验收。
