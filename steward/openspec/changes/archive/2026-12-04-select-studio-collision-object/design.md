## Design

Console 使用 `groundTruth` 中的实体 ID 和标签提供下拉列表。Viewer 通过 MuJoCo 几何归属筛选选中实体的真实碰撞盒，以同一位姿和尺寸生成线框。选择随场景列表更新。选择和清空不重建模型，也不重新初始化镜头。
