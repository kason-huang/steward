## Why

原有场景中的程序化家具和物件可以采用扫描外观，减少机器人相机画面与实物的外观差异。原版 `host_guests` 和 `merom-house` 已经有场景自带的网格。

## What Changes

- 迁移 PR #56 的可选扫描外观，为 `steward up` 和 `steward world` 提供 `--appearance flat|textured`。
- 在已有 MuJoCo 渲染器上切换外观、程序化材质和阴影。保留碰撞、动力学和 Phase 0 几何感知。
- 维持场景自带网格在两种模式下的可见性。随源码和 wheel 交付扫描模型和署名。

## Capabilities

### Modified Capabilities

- `world-robot-access` 增加启动时选择渲染外观，并定义对物理和相机感知的影响。

## Impact

涉及 Steward CLI、程序化资产、SceneState 和 MJCF 编译。已有存档保持其中记录的资产。新建内置场景时使用当前资产模板。
