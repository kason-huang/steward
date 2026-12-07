# Tasks

## 0. 在 4090-3 准备木托盘补货场景

- [x] 0.1 准备 G1 和西柚汽水罐资产。确认 `STEWARD_AGIBOT_G1_MJCF` 指向可加载的 G1 双夹爪模型；按[资产导入说明](../../../README.zh.md#运行-robotagentbench-木托盘补货任务)导入 RAB 0.1.7 的 `grapefruit_can/asset.usda` 及其 `_shared/` 依赖，将 `STEWARD_RAB_GRAPEFRUIT_CAN_TEMPLATE` 指向生成的 `can/template.json`。在 4090-3 确认模板及引用的网格均可读取，记录资产版本与实际路径。
- [x] 0.2 在独立运行目录生成并加载场景。用 `steward up --scenario phase0-stock-wooden-tray --body agibot-g1 --freeze-idle --no-dispatch-task` 启动待验收实例；从该实例的场景目录和 Console 核对场景 ID、当前 G1 和初态（罐由零食架支撑，小木托盘由桌面支撑）。运行 `tests/test_stock_wooden_tray.py::test_stock_tray_initial_support_invalid_placements_and_reset`，确认用例实际执行并通过。
- [x] 0.3 建立 4090-3 本机脚本基线。运行 `uv run --locked steward demo --scenario phase0-stock-wooden-tray --seed 11`，核对 `stockWoodenTray` 的成功判定、连续离架夹持、托盘内释放及最终承托。在 `validation.md` 记录主机、运行目录、场景、种子、命令和报告路径，供第 5 节与同初态的策略运行对照。

## 1. 确认 G1 策略接口

- [x] 1.1 用现有 RAB 脚本通过原版 codec 和固定输出服务运行 G1，确认三路同观测相机、22 维物理单位动作、20 Hz 执行和 `--freeze-idle` 的时钟行为。把命令、输入输出摘要及结果写入 `validation.md`。
- [x] 1.2 提取可复用适配器入口并接入 InternVLA 与固定输出适配器。用适配器测试确认两者都收到分段指令和公开上下文，父任务原始指令保留在运行记录中，且相机、动作格式或时序不匹配时返回明确错误，无法派发动作。记录兼容配置、固定版本和 checkpoint 配置方式。

## 2. 绑定会话模式和工具目录

- [x] 2.1 在服务端保留 Session 的模式及策略配置，在 Console 提供选择与展示。通过会话和 Console 测试验证旧客户端默认代码策略、续聊和刷新保留模式、切换创建新 Session、活动任务未停稳时切换被拒绝。
- [x] 2.2 按模式组装 Ego Harness profile、PTC SDK 和运行绑定。用 DSH profile 和目录测试确认混合模式在 `run_code` 内增加 `policy_run`、`policy_status`，保留导航及获准的回退技能；代码模式和只读边界通过测试。
- [x] 2.3 用实际 PTC 执行路径验证观察和导航按实际工具作用域开放，失去运动权限的调用和旧程序重放均不推进机器人。用 Console 测试验证待上报状态和迟到目录过滤，在会话使用说明中记录工具展示和切换入口。

## 3. 按分段执行 Policy 作业

- [x] 3.1 在 Ego Runtime 共享派发锁中实现父任务内的分段控制权交接，将 `policy_run` 的重复请求归并到同一作业。测试 Harness 回合结束后同一作业至少完成两个动作批次，以及其他任务、S1 和外部 S0 的冲突派发被拒绝。
- [x] 3.2 匹配任务、Episode、观测与运动世代后派发 RAB 批次，并在完成、取消、保护、重置、宿主关闭和预算耗尽时停稳。用可阻塞测试适配器验证并发停止、推理迟到、超时和无效批次各自的状态、原因及动作拒绝行为。
- [x] 3.3 在 Console 展示实际策略、作业状态、批次进度和终止原因，并接入已有停止入口。用 Console 集成测试验证回合结束后状态仍然更新，停止最终到达终态。记录启动、停止和复查运行报告的方法。

## 4. 独立评分与策略替换

- [x] 4.1 在 World Host 复用 `StockTrayAssessment` 并将达标信号接到作业终止链路。用木托盘评估用例验证持续夹持离架、释放和托盘支撑的成功条件，确认部分进度与基础设施故障不会被计为完成。
- [x] 4.2 输出运行证据，并用报告测试验证执行模式、初态标识、配置和 checkpoint、观测与批次元数据、两种时间口径、部分进度和终态。用相同初态执行两个兼容测试配置，确认使用同一评分规则且报告能识别各策略。验证策略请求与模型可见输出中没有世界真值和评分。

## 5. 端到端验证

木托盘验收使用第 0 节在 4090-3 准备并验证的场景、资产和脚本基线。

- [x] 5.1 从 Console 在独立 G1 仿真实例运行固定输出策略，覆盖纯导航、策略分段、停稳后 S2 续轮、技能回退、会话隔离、停止与报告。运行相关 DSH、Console 和 Python 回归测试，在 `validation.md` 记录命令和结果。
- [x] 5.2 用锁定版本的 RobotAgentBench codec 与实际 InternVLA-A1.5-RAB 权重，在 GPU 环境从 Console 运行 `phase0-stock-wooden-tray`。在 `validation.md` 留下初态、checkpoint、执行块和预算、运行报告路径及实际结果，分别记录接口运行情况、部分进度和最终物理评分。
