## 行为

- `.venv/bin/python -m pytest -q tests/test_rab_g1_action_stream.py tests/test_agibot_g1_s0.py tests/test_xlerobot.py::test_direct_pose_reports_measured_tcp_and_requires_task_control` 通过 4 项。测试逐物理步核对 20 个执行器位置目标，两帧分别保持 100 个 0.5 毫秒物理步。第二帧非法或底盘加速超限时整批拒绝。运动结束后拒绝旧观测，任务停止后丢弃余帧。
- `.venv/bin/python -m pytest -q tests/test_rab_g1_action_stream.py` 通过。验证升降柱编码器与底盘实测位置发生变化，并检查三路 PNG 尺寸分别为 1280×800、848×480、848×480。
- 在 `dsh/` 中以 Node 24 执行 `pnpm run build` 与 `node --test test/runtime-profile.test.mjs test/tools.test.mjs`，49 项通过。验证工具发现、请求转发及观察会话权限。
- 在独立 `phase0-rab-host-guests-original` 仿真中，通过原版 InternVLA 的 `http.serve` 与 codec 搭建固定输出的测试服务。`scripts/run_rab_g1_policy.py` 使用上游 codec 验证真实仿真输出的三相机观测和 23 维状态，让 MuJoCo 执行两批各 6 帧，仿真计时分别推进到 0.30 和 0.60 秒。本机未配置实际 InternVLA 权重，尚未运行模型推理或进行任务得分评估。
- `node --test tests/console-navigation.test.mjs` 通过 16 项。Console 在「机器人工具 → 动作」显示当前 G1 提供的 `body_execute_rab_actions` 和 `body_set_lift`。在只读复查中标明停用，在未提供动作流的实例中省略对应条目。以运行中的 `7537` 和 `7536` Console 数据分别核对了显示和省略。

## 规格

- `openspec validate add-rab-g1-action-stream --strict --no-interactive` 通过。
- 中英文 README 配对检查和 `git diff --check` 通过。
