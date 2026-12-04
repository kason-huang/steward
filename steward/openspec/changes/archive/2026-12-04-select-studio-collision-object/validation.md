## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate select-studio-collision-object --strict --no-interactive` 通过。

## 行为检查

- `OPENBLAS_NUM_THREADS=1 MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py --tb=short` 通过 9 项。覆盖选中不同实体、盒尺寸和位姿、没有盒的实体、清空、模型 CRC 及机器人相机隔离。
- `node --test tests/console-navigation.test.mjs` 通过 26 项。
- Chrome 打开隔离的厨房场景，从 12 个 World State 实体中选中餐桌，确认显示其 5 个碰撞盒。清空选择后线框消失，期间没有请求新模型。
- 4090-3 重启后选择原版会客场景中的 `w:sprite-coffee-table`，后端返回 1 个碰撞盒，状态帧新增一条几何并保留模型 CRC。确认清空后恢复原状态帧长度。
- 中英文 README 配对检查通过。
