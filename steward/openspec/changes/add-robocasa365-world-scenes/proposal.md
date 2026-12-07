# Proposal

## Why

四个厨房任务已经在 Steward 原生 WorldSim 中跑通。当前资产位于被 Git 忽略的本机数据根，任务从专用按钮启动。交付需要让新机器随仓库获得场景，并在 Steward 原有的 Console 机器人对话中完成同样的任务。[原版对照记录](../validate-robocasa365-policy-handoff/validation.md#变基后重跑) · [迁入验证](validation.md)

## What Changes

- 将四个固定回合及其共用资源纳入 Steward 仓库的 `assets/robocasa365/`，由正常 checkout 或随应用发布取得。Steward 在空运行数据根上也能将四个厨房注册为普通场景。保留已验证的任务、目标实体和 seed。
- 使用现有的 Steward 场景目录、`SceneState → build_mjcf → WorldSim`、世界时钟、机器人端口和 Console。RoboCasa 和 robosuite 用于离线取材与对照。在线任务另外配置现有 Harness 和 Xiaomi 推理。
- 使用 Console 原有的机器人聊天框。操作员输入自然语言，S2 在当前 Ego Harness 会话内发现技能、编排步骤和核验结果，按需调用导航或委派 Xiaomi S1。移除正式界面的专用启动按钮，交接、相机和 Steward Observer 判定仍可见。
- 用同初态的记录动作检验资产、控制和评分，再逐项执行在线任务。此次验收针对四个固定回合，结果按回合报告。

## Capabilities

### New Capabilities

- `robocasa365-world-scenes` 将已验证的厨房资产装配为可独立部署的 Steward 场景，由 Steward 原生仿真、驱动机器人并评估四项任务。

### Modified Capabilities

- `episode-lifecycle` 将现有外观选择和继承规则应用于迁入的场景，并要求切换渲染外观时保持同一物理初态。

## Impact

涉及资产转换、仓库和应用打包、场景编译、PandaOmron 执行器与传感器、Ego Harness 会话注册、Ego Runtime 策略分段、世界侧任务评估和主 Console。沿用现有代码会话和其他本体的混合会话。原版验证入口用于离线对照。模块改动、部署图、目标运行命令和验收方法见[设计](design.md)。
