# 验证记录

## 资产导入

使用 RobotAgentBench 提交 `fa207f52d8da139f591f9dc590eb002c58f72383` 的资产清单与资产 0.1.7，数据修订 `8c0c1c95f29dd658476e1ad8572ebf960ba98aa2`。提取 `libraries/current_assets/all_assets/grapefruit_can/asset.usda` 及两个依赖，逐项核对 SHA-256。发布版许可列出团队任务物品适用 CC BY 4.0。原资产由 RobotAgentBench contributors / AetherLabsAI 提供，许可副本保存在本地导入目录。

| 文件 | SHA-256 |
| --- | --- |
| 上游 `asset.usda` | `74605130c2e42fbd64827240cd92e966a984e95e9303ed405b3a29975f0d6ed7` |
| `_shared/` USD 层 | `1ebf969c23de0edb834b9db72e34eea46a38db00b1e6cb990f7717fcab9bc301` |
| `_shared/` PNG 纹理 | `ba25b032d15c3c00ffe844a38c28ab715777e99a32b6470d13f9ecadf1eb57d9` |

在 macOS arm64 / Python 3.12.5 的独立 `steward[usd]` 环境用 `steward.assets.usd.import_usd` 导入本地源，MuJoCo 和 mujoco-usd 均为 4.0.0。输出保存在 `var/steward/imports/rab-stock-wooden-tray/can`。输出包含 5 个网格，圆柱碰撞体半径 33 mm、高 122 mm，立姿外包尺寸 66 × 66 × 122 mm。常规导入保留视觉网格和漫反射色。USD 贴图未转移。源声明质量为 0.355 kg，解码器从几何推导了 0.41739 kg。以物件角色运行 `validate_template`，两秒后倾角 0.0002 rad、速度 0.00015 m/s，导入物件稳定站立。任务模板按源声明恢复质量，并等比例调整惯量。

## 定点物理实验

使用锁定环境中的 MuJoCo 4.0.0 和已验收的 `g1-grip.zip`。源架顶层板高度 0.900 m，目标罐中心初始高度 0.961 m，架顶上方无层板。小木托盘的内区为 0.456 × 0.336 m，底板厚 10 mm，边沿在底板上方高 15 mm。桌面高 0.750 m，托盘中心初始在 (0.820, −0.710) m。

在实验中将底盘置于 (−0.258, 1.520, π/2)，腕前倾 0.22 rad。命令末端以 0.385 m 虚拟伸长从 1.090 m 下降至 0.965 m 后闭爪。抬起至 1.090 m、缩至 0.350 m 并静置 3.1 s，此时记录到 5.786 s 连续离架持有。底盘后退 0.355 m，在 10 s 内转向 −π/2，再平滑驶至 (0.580, −0.145) m。释放前以 0.285 m 虚拟伸长降到目标高度 0.833 m。松爪并抬臂后，罐中心稳定在 (0.823, −0.697, 0.821) m，夹爪为空，实测支撑为 `w:grapefruit-can supported-by w:wooden-tray`。全段记录的最长连续离架持有为 35.694 s，无 MuJoCo 物理警告。底盘预定位只用于标定。端到端脚本从默认出生点出发。

## 场景与验收判据

- 在锁定环境运行 `uv run --locked python -m pytest -q tests/test_stock_wooden_tray.py -k 'not end_to_end'`，本地配置两项资产后 4 项通过。初态罐由货架支撑、托盘由桌面支撑。重载恢复初态，原地重置清空证据。缺罐资产时提示 `STEWARD_RAB_GRAPEFRUIT_CAN_TEMPLATE`。
- 逐物理步累积连续离架持有时间。接触中断后重新计时。成功要求观察到夹爪张开且罐从双指接触脱离时处于托盘内区，并对最终托盘内区和承托状态重新取证。负例覆盖抓错物体、时间不足、未松爪、在托盘外释放、桌面承托、托盘边沿承托。
- 取消两个本地资产环境变量后运行同一测试文件，3 项通过、2 项因缺本地资产跳过。缺资产错误与验收逻辑仍可在无资产环境验证。

## 端到端验收

使用 macOS arm64、Python 3.12.5 和 `uv sync --locked --group dev` 安装的 MuJoCo 4.0.0。配置 `STEWARD_AGIBOT_G1_MJCF` 指向首版验收的 `g1-grip.zip`，`STEWARD_RAB_GRAPEFRUIT_CAN_TEMPLATE` 指向导入目录的 `can/template.json`。无模型密钥。

- `uv run --locked python -m pytest -q -s tests/test_stock_wooden_tray.py` 通过 5 项，包括默认出生点经 Ego API 完成的真实 G1 补货回归。验收检查离架持有、松爪、托盘内区及承托、Observer 真值泄漏数为 0，MuJoCo 物理警告计数为 0。
- `uv run --locked steward --root <临时目录> demo --scenario phase0-stock-wooden-tray --seed 11` 返回退出码 0。最长连续离架持有 54.0535 s，`releasedInTray`、`supportedByTray`、`insideTray` 和 `success` 均为真，`observerLeaks` 为 0。完整报告、Observer 日志和最终图像保存在本地 `var/steward/runs/stock-wooden-tray-acceptance-20261202-143423/`。
- `uv run --locked python -m pytest -q -s tests/test_e2e.py::test_g1_cup_to_table_end_to_end` 通过 1 项。默认本体 `tests/test_e2e.py::test_cup_to_table_end_to_end` 和访问隔离 `tests/test_e2e.py::test_robot_port_exposes_no_world_state` 合跑通过 2 项。

## 规格与文档校验

- OpenSpec 2.2.0 的 `validate --all --strict --no-interactive` 通过 4 项。
- `pnpm run verify-translation-pairing steward/README.md` 通过。修改的 Python 文件通过 `py_compile`，`git diff --check` 通过。
