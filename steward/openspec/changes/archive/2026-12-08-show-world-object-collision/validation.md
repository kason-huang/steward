# Validation

## 规格校验

- `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` 通过，25 项检查。

## 行为验收

- `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py tests/test_views.py tests/test_e2e.py::test_robot_port_exposes_no_world_state` 通过，31 项测试。
- 在 rtx-4090-3 的独立 `phase0-kitchen` Console 中，用 Chrome 验证圆柱线框、切换物体、清空叠加及与包围盒同时显示。用替代 Studio 启动响应检查两种视图的选择器切换。
