## 规格

- 使用 OpenSpec 2.2.0 严格校验 `add-steward-textured-appearance`。
- 使用 [PR #56](https://github.com/hengliao1972/steward/pull/56) 的实现提交 `03416e112ee7ba93ba8925841773432c83ceab07` 作为迁移来源。

## 行为

- `.venv/bin/python -m pytest -q tests/test_scene.py tests/test_host_guests_original.py` 共 40 项通过。对比两种渲染模式下桌子的碰撞几何和空间边界，验证扫描网格只用于渲染。原版会客场景的网格与贴图在两种模式下均可编译。
- 在 MuJoCo 中分别编译 19 个带扫描外观的生成器。另在两种外观下编译 `merom-house`，两份模型的网格数量一致，原始网格均可用。
- 在两个临时数据目录分别运行 `steward world --appearance flat` 和 `steward up --appearance textured`。两次都成功获取默认厨房世界视角与机器人相机的 PNG，两个视角均有渲染差异。截图保存在本地 `var/steward/runs/appearance-check.ixc2dkuy/`。
- 构建 Python wheel，在仓库外安装并编译带扫描外观的桌子。网格和贴图均解析到安装目录，检查确认安装目录中无需生成缩放后的 OBJ。
- 双语 README 的命名文档对校验通过。
