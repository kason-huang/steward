# 项目背景

## 目标和边界

Steward 用于具身智能研发，在 MuJoCo 中构建场景、运行机器人任务并评估结果。当前交付以仿真回归为准，覆盖场景与 Episode 管理、机器人感知和控制、任务执行及评估。已有行为从 [OpenSpec 主规格](../openspec/specs/)查起，模块职责见[总体设计](../openspec/design/architecture.md)。

## 环境和依赖

- Python 环境由 `pyproject.toml` 和 `uv.lock` 定义，最低版本为 Python 3.11。Steward CI 使用 Python 3.11、Node.js 24 和 OSMesa CPU 渲染。
- DeepSeek Harness 适配依赖由 `dsh/package.json` 和 `dsh/pnpm-lock.yaml` 定义，安装和启动方法见 [Steward README](../README.zh.md)。
- 基础仿真验收使用本地测试场景。结论依赖模型、外部分割服务或真实机器人时，按实际接口、部署环境和使用的数据另行验收。仿真结果只作为仿真环境下的证据。

## 开发与验收

以下命令从 `steward/` 运行：

| 范围 | 命令 | 预期结果或证据 |
| --- | --- | --- |
| OpenSpec | `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` | 主规格与活动变更通过严格校验 |
| Python 环境 | `uv sync --locked --group dev` | 安装锁定依赖 |
| Episode 和机器人访问隔离 | `uv run --locked python -m pytest -q tests/test_host.py tests/test_e2e.py::test_robot_port_exposes_no_world_state` | Episode 管理和机器人端口检查通过 |
| Phase 0 仿真任务 | `uv run --locked python -m pytest -q tests/test_e2e.py::test_cup_to_table_end_to_end` | 脚本通过 Ego API 完成杯子上桌任务，由世界状态判定结果 |
| DSH 适配层 | `pnpm --dir dsh run test` | 适配包编译及 Node.js 测试通过 |
| 跨语言兼容回归 | `./scripts/check.sh` | Python、DSH 插件和组合配置快照通过。先按 README 准备 Python 和 DSH 环境 |

施加规模、并发或延迟要求时，在对应变更中记录实际负载、验收阈值及测量方式。[Steward CI](../../.github/workflows/ci-steward.yml)运行规格检查和 Python 回归，并上传测试与覆盖率报告。
