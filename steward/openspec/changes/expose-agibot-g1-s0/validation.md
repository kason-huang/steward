## 行为

- `.venv/bin/python -m pytest -q tests/test_agibot_g1_s0.py tests/test_xlerobot.py::test_direct_pose_reports_measured_tcp_and_requires_task_control tests/test_thinking.py` 通过 18 项。G1 在冻结空闲仿真中完成短程底盘移动、左右 TCP 位姿调整、独立夹爪开合和同时间戳的头部 RGB-D 采集。旧场景加载时保留关节设置并补齐右手 TCP。测试拒绝无效手臂、未授权、超限和已结束任务的控制。
- `STEWARD_AGIBOT_G1_MJCF="$PWD/assets/agibot-g1/g1.zip" .venv/bin/python -m pytest -q tests/test_e2e.py::test_g1_cup_to_table_end_to_end` 通过。完整执行左手抓取和放置，重载后保留四个原生夹爪闭链约束。
- 在 `dsh/` 下以 Node 24 运行 `pnpm run build` 和 `node --test test/tools.test.mjs test/runtime-profile.test.mjs`，49 项通过。验证 S2 工具发现、任务上下文转发、只读会话过滤、深度文件写入和尺寸校验。Console 导航测试通过 16 项。
- 启动独立 `phase0-rab-host-guests-original` Console，运行时报告 9 个 S0 工具。从构建后的 Ego 工具调用 `ego_capture_cameras` 获得实际渲染的 960×720 头部 RGB 图与 16 位毫米深度 PNG。
- 在独立 `host_guests` Console 对应的 Ego 服务上，使用构建后的 `ego_gripper_pose` 读取左右手各自的 TCP 位姿。右手通过直接位姿和夹爪开合测试，尚未执行右手拿放物体的端到端任务。
- `.venv/bin/python -m pytest -q tests/test_agibot_g1_s0.py tests/test_xlerobot.py::test_direct_pose_reports_measured_tcp_and_requires_task_control` 通过 3 项。G1 在冻结空闲的本地 MuJoCo 中降低升降柱并升回原位置，状态返回实测行程，超限请求和附带手臂选择的升降请求均被拒绝。

## 规格

- OpenSpec 严格校验通过。
