## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate show-thinking-tool-calls --strict --no-interactive` 通过。

## 行为检查

- `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_thinking.py` 通过 16 项，覆盖无思考文本时的调用、运行状态更新与能力名称。
- `node --test tests/console-navigation.test.mjs` 通过 25 项，覆盖工具名称、能力库操作和升降柱读数的呈现。
- `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py tests/test_e2e.py::test_robot_port_exposes_no_world_state` 通过 9 项。
- 回放 4090-3 上已有的 Ego Harness 会话，确认两次 `body_set_lift` 分别显示失败和已到达。到达记录包含目标 0.35 米和对应编码器位置。
- Chrome 打开重启后的 Console，确认已有会话中的 `run_code`、`ego_motion_status` 和 `ego_gripper_pose` 显示在思考框中。
