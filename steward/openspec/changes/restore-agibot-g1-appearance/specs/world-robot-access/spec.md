# Spec Delta

## ADDED Requirements

### Requirement: 新转换的 G1 归档呈现源模型外观

Steward SHALL 使用 G1 源模型的视觉网格和已绑定的分面底色来显示通过新版转换器准备的 G1。默认视图 SHALL 隐藏该本体的碰撞几何。

#### Scenario: 默认 Console 显示原厂配色

- **WHEN** 使用原始 G1 Omnipicker USD 转换归档并打开补货场景的 Console
- **THEN** 机身呈现源模型的深色面罩、浅色胸甲与双臂以及分色底盘
- **AND** 夹爪闭链约束在装配后保留
