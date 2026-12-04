# Validation

## 规格校验

在 910B3-1 的 Steward 仓库使用 OpenSpec 2.2.0 校验，代码基线为 `6c31ed0a23`。

| 命令 | 结果 |
| --- | --- |
| `npx --yes @fission-ai/openspec@2.2.0 status --change reorganize-console-robot-tools` | 4/4 个规划产物齐全。 |
| `npx --yes @fission-ai/openspec@2.2.0 validate reorganize-console-robot-tools --strict --no-interactive` | 通过。CLI 提示修改目标尚未进入主规格。 |
| `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` | 16 项通过，0 项失败，同样提示归档依赖。 |

归档本变更前，先让 `unify-ego-harness-tool-registration` 中的 `ego-tool-visibility` 基线进入主规格。

## 行为检查

| 检查 | 结果 |
| --- | --- |
| `node --test tests/console-navigation.test.mjs` | 27 个 JavaScript 测试通过。 |
| `MUJOCO_GL=osmesa uv run --locked python -m pytest -q tests/test_chat.py tests/test_console_navigation.py` | 25 个测试通过。 |
| `LP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONFAULTHANDLER=1 MUJOCO_GL=osmesa uv run --locked python -m pytest -vv tests/test_rab_g1_action_stream.py tests/test_motion_hold.py` | 8 个测试通过。原合并命令的 Python 进程曾以 SIGSEGV 退出，限制渲染和数值库线程后分组复跑覆盖了全部 33 项。 |
| Chrome 实际页面与会话样本 | 实际页面显示 S2、S1、S0，默认只展开 S1，显示 14 张本体预览技能卡。用会话样本验收 PTC 与原生调用方式、会话目录替换、空目录、S0 不可用原因、同会话展开保留、新会话和切换机器人恢复默认。用样本验收未调用模型或机器人动作。 |
| 重启与现场检查 | 910B3-1 的首次重启后 Ego Runtime 以 SIGSEGV 退出。限制渲染和数值库线程后再次启动，Console 返回 HTTP 200，Ego Runtime 返回 14 项技能，世界和相机 Studio 3D 均收到实时状态。 |
| `git diff --check` | 通过。 |

实现后再次运行项目级 OpenSpec 严格校验，16 项通过，0 项失败。
