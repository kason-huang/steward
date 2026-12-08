# Design

## Goals / Non-Goals

在 Console 图像视图内复用 World State 包围盒、投影和画布。Studio 的碰撞几何和 Ego 预览有各自的显示控件。

## Architecture Views

### 目标组件视图

```mermaid
flowchart LR
    sim["WorldSim · 实体定向包围盒"]
    state["修改 console.py · 位置、尺寸及四元数"]
    ui["修改 console.html · 物体选择和虚线叠加"]
    sim -->|"entity_obb"| state
    state -->|"GET /console/state"| ui
```

## Decisions

在浏览器中保存选择。操作者选中餐桌后，Console 使用其中心、尺寸和完整朝向投影十二条边。画布使用对应图像的相机参数，并在真值刷新时更新位置。物体从列表中消失时清空选择。操作无需写入服务器。
