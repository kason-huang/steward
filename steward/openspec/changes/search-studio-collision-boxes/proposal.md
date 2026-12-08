## Why

RoboCasa 把部分真实碰撞盒放在默认不渲染的几何组中，Studio 选择器接受了这些对象，但没有绘制线框。家具和部件较多时，操作者也难以从下拉列表找到目标。

## What Changes

- 区分当前视角剖切隐藏的几何和模型本身默认不渲染的真实碰撞盒。
- 在 Studio 的碰撞盒选择器旁提供按对象名称、类别和 ID 查找的入口。

## Capabilities

### Modified Capabilities

- `studio-collision-boxes` 展示真实盒形碰撞几何，并支持搜索当前场景的对象。
