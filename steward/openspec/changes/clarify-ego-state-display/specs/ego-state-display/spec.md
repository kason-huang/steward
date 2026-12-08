## ADDED Requirements

### Requirement: Ego State 区分结构件和任务物体

Ego State 视图 SHALL 以低对比度线框呈现房间结构和大型家具，以可辨识的颜色呈现普通观测物体。地板和背板轨迹在详情中可查，3D 视图使用一块中性的参考地面。

#### Scenario: 加载含有墙和地板背板的厨房

- **WHEN** 机器人感知到多个重叠的地板或墙背板，以及台面上的餐具
- **THEN** 默认视图避免填充结构框遮挡小物体
- **AND** 感知轨迹的内容仍可从详情中查看

### Requirement: Ego State 视图突出选中对象

Console SHALL 在 Ego State 面板中突出详情面板选中的物体。启用真值对照且 Observer 存在匹配时，Console SHALL 以另一种线型标出对应真值框。

#### Scenario: 对照选中的杯子

- **WHEN** 操作者选中杯子并开启真值对照
- **THEN** 可辨认估计框和匹配真值框
- **AND** 没有匹配时只显示估计框

#### Scenario: 查看密集场景中的不确定度

- **WHEN** 操作者在有多个跟踪物体的场景中开启 2σ 不确定度
- **THEN** 3D 画面仅叠加所选物体的不确定度圈

### Requirement: Ego State 跟随执行中的技能目标

Console SHALL 以区别于手动选择的样式突出本回合、当前机器人的执行中技能已绑定且仍在 Ego State 中可查的实体。

#### Scenario: 抓取后切换到放置

- **WHEN** 机器人开始执行已绑定杯子的抓取技能，然后开始向已绑定目的地放置
- **THEN** 抓取时高亮杯子，放置时高亮杯子与目的地
- **AND** 技能完成、失败、停止或 Episode 切换时清除对应自动高亮

#### Scenario: 策略未报告操作实体

- **WHEN** 正在执行的策略只提供运行状态
- **THEN** Console 显示策略执行状态，自动高亮为空
- **AND** 操作者仍可手动选中物体检查
