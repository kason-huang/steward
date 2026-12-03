## 行为

- `steward/.venv/bin/python -m pytest -q steward/tests/test_chat.py steward/tests/test_cobot_console_chat.py steward/tests/test_profile_launch.py steward/tests/test_embodiments.py steward/tests/test_alerts.py steward/tests/test_views.py steward/tests/test_motion_hold.py steward/tests/test_host.py -k 'not installed_harness_check'` 通过 78 项。包含身份切换、会话重开、过期实例请求、场景装载和重置。
- `steward/.venv/bin/python -m pytest -q steward/tests/test_chat.py -k 'intent or detached_job'` 通过 5 项。验证实例路径上的意图修订、后台完成回传和停止。
- 使用独立的仿真进程启动 `steward up`，验证 Steward、Cobot Magic 和 AgileX USD 的身份、控制台指引及所上报的能力。分别启动 `steward world` 和 `steward ego`，验证晚启动、同端口重连和旧路径返回 HTTP 404。未执行真实机器人任务。
- `pnpm run build` 通过 10 项。两份运行时接口快照仍与工作区已有的 G1/RAB 改动不符。插件安装检查在当前工作区与原始分支提交均因测试上下文缺少 `ctx.effect` 失败。

## 规格与文档

- `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` 通过。
- 双语 README、双语迁移指南和升级指南格式校验通过。仓库链接检查报告已有的 benchmark 技能模板断链。
