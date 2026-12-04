## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate fix-g1-floor-cover-planning --strict --no-interactive` 通过。

## 行为检查

- MuJoCo 4.0.1、G1 仿真。修复前新增用例有 2 项失败，两个不同类别的 5 毫米贴地覆盖物都被当成障碍。较厚、抬高、狭窄物体和茶几的 4 项用例通过。
- `OPENBLAS_NUM_THREADS=1 MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_g1_floor_cover_planning.py tests/test_esim_wrist.py tests/test_esim_drawer_place.py tests/test_agibot_g1_s0.py --tb=short` 全部 42 项通过。
- 对同一份原版会客场景 Ego 观测复算 `pick`。关闭 G1 地面覆盖物规则时无停靠位，启用规则后有停靠位。茶几仍在障碍集中。旧观测的位置不确定度为 15 厘米，抓取风险为 0.946，仍超过风险阈值。
- 4090-3 重启后，在 `phase0-rab-host-guests-original` 通过 `POST /ego/predict` 检查新的机器人观测。雪碧抓取返回 `feasible: true`、`withinRiskLimit: true`；以茶几中心为导航目标仍返回与茶几碰撞。未执行这张抓取收据。
- Steward 的中英文 README 通过翻译配对检查。
