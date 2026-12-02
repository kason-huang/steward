# Steward 开发入口

- 修改前读[项目背景](docs/project-context.md)，确认影响范围、环境和验收入口。跨模块改动先读[总体设计](openspec/design/architecture.md)。
- Python 源码放在 `src/steward/`，对应测试放在 `tests/`。DeepSeek Harness 适配包与测试分别放在 `dsh/packages/` 和 `dsh/test/`。
- 实现或审查前读[开发与质量](engineering-standards/development.md)，并遵循仓库根目录的 [AGENTS.md](../AGENTS.md)。
- 改变对外行为前，读 [OpenSpec 工作流程](engineering-standards/openspec-workflow.md)、[主规格](openspec/specs/)和[活动变更](openspec/changes/)，按 [OpenSpec 配置](openspec/config.yaml)起草具名变更。
- 交付前执行相关验收，分别记录规格校验和行为检查的命令与结果，注明待验证项。
