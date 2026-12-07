# 验证记录

## 空闲代码会话切换混合模式

7527 的旧服务在代码回合结束后报告 `busy=false` 和 `taskActive=false`，选择混合模式时仍返回 HTTP 409，要求先停止任务。新版本按 Ego Runtime 报告的执行任务 ID 判断代码会话是否有后台动作。待续的混合任务仍可在两段执行之间由操作员停止。[旧服务回执](../../../var/steward/robocasa-chat-preview/evidence/new-session-switch/old-service.json)

重启 7527 后，通过 Firefox 在开柜门场景的机器人代码会话发送 `hello`，等回复后选择 `xiaomi-kitchens`。此时「停止」灰显、「新会话」可点击，点一次后页面显示「新会话　混合 · xiaomi-kitchens」。[浏览器及服务状态](../../../var/steward/robocasa-chat-preview/evidence/new-session-switch/firefox.json)

规格校验 `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` 通过 20 项。行为回归 `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_chat.py` 通过 30 项，`node --test tests/console-navigation.test.mjs` 通过 31 项。

## 4090-3 场景与基线

- G1 使用仓库的 `assets/agibot-g1/g1.zip`。从 RobotAgentBench 资产 0.1.7（数据修订 `8c0c1c95f29dd658476e1ad8572ebf960ba98aa2`）提取西柚汽水罐、共享 USD 层和纹理，三份 SHA-256 均与原迁移记录一致。USD 导入使用独立环境，`STEWARD_RAB_GRAPEFRUIT_CAN_TEMPLATE` 指向 `/home/huawei/hqk/workspace/steward-stock-tray/can/template.json`。
- 用 `--root /home/huawei/hqk/workspace/steward-stock-tray/console` 加载 `phase0-stock-wooden-tray`，G1，`--freeze-idle --no-dispatch-task --seed 11`。Console 和 `/scenarios` 可见该场景。初始承托及重置测试 `tests/test_stock_wooden_tray.py::test_stock_tray_initial_support_invalid_placements_and_reset` 通过（1 项）。
- 同机脚本基线运行 `.venv/bin/steward --root /home/huawei/hqk/workspace/steward-stock-tray/baseline demo --scenario phase0-stock-wooden-tray --seed 11`。成功，连续离架持有 54.5565 秒，托盘内释放且最终由托盘承托，Observer 泄漏计数 0。墙钟 76.2 秒，仿真 128.3 秒。报告 `/home/huawei/hqk/workspace/steward-stock-tray/baseline.log`，运行目录 `baseline/runs/demo-20261204-162133`。

## 固定输出与控制交接

- 用锁定 RAB codec 和原版 HTTP 服务执行 `scripts/run_rab_g1_policy.py`，G1 三相机同步观测夹带 23 维实测状态，原版服务返回 50×22 物理动作。12 帧分两批各 6 帧，仿真 0→0.30→0.60 秒，空闲推理间隙仿真暂停，完成后释放控制。命令和回执在 `/home/huawei/hqk/workspace/internvla-g1/logs/task-1_1-K0iDpd`。
- Console 固定输出冒烟测试通过。首轮 DSH PTC 提交 `policy_run` 后退出；Runtime 完成 2 批共 4 帧并确认停稳。原 Session 收到一条 `policy-finished`，续轮用 `policy_status` 读到 `returned / review-boundary`。作业记录位于 `/home/huawei/hqk/workspace/steward-stock-tray/console/runs/20261204-162136/ego-robot-1/policy-jobs.jsonl`。该冒烟只验证接口与续轮，补货及回退另行核验。

## InternVLA GPU 服务

- 4090-3 的 `steward-internvla-g1.service` 监听 `127.0.0.1:8765/infer`，部署目录 `/home/huawei/hqk/workspace/internvla-g1`。权重 revision `c158066761879f59224a9f939c237b6f9ac3e687`，按发布 revision 的 Git/LFS 哈希核对 20 个文件。上游清单两条哈希过期，保留了原始清单和逐文件证据。可选 attention 快路径走模型的 Torch 回退。
- 真 G1 三相机观测连续 4 次请求均返回 HTTP 200、50×22 有限动作。冷启动 49.82 秒，热态 168–177 毫秒。首轮推理模型进程显存峰值采样 13,544 MiB，热态 8,624 MiB。整卡峰值采样 20,149 MiB。原始输出首帧同时包含微小前进和转向值，被 strict G1 契约拒绝；上述纯推理未派发机器人动作。原始证据在部署目录 `logs/smoke-live-g1.json` 和 `logs/warm-g1-*.json`。

## 实现回归

- `MUJOCO_GL=egl PYTHONPATH=src:<固定版 RAB>/src .venv/bin/python -m pytest -q tests/test_policy_segments.py tests/test_motion_hold.py` 通过 11 项，覆盖策略 HTTP 概况、底盘投影、跨回合所有权、重试去重、手动停止、超时和迟到与无效响应。G1 native22 动作流回归另通过 3 项。
- `pnpm --dir dsh run build` 通过。`node --test tests/console-navigation.test.mjs` 通过 27 项；带 EGL 和 Node PATH 的 `tests/test_cobot_console_chat.py tests/test_console_navigation.py` 通过 4 项。
- G1 木托盘真实策略运行 `console/runs/20261204-162453`。导航到货架成功。真实抓取段第 1 批推理 0.218 秒，确认执行 6 帧。第 2 批模型关节越限，执行零帧并以 `invalid-prediction` 返回，Session 续轮后选择了现有 `pick` 回退。分段记录位于该运行目录的 `ego-robot-1/policy-jobs.jsonl`。
- 单独的故障注入运行能拒绝错误观测步号且不执行帧。另一次停稳确认被夹爪被动连杆持续振荡阻挡，保留保护锁。证据 `/home/huawei/hqk/workspace/internvla-g1/logs/task-1_2-motion-uffidj7y`。

## 木托盘 Console 同初态运行

- 第一次混合运行最终由世界侧判为成功，指定罐子连续离架夹持 43.3455 秒，已在托盘内释放并由托盘承托，仿真时间 104.7165 秒。报告 `/home/huawei/hqk/workspace/steward-stock-tray/console/runs/20261204-162453/stock-tray-0fdaeb5e7d6b4ca2bc46d4208d612f79.json`。
- 该轮抓取由策略先尝试，关节越限后由 `pick` 完成。搬运走导航，最后由 `place` 完成。首次运行的 S2 在抓取回退后跳过了放置段的策略试跑，因此补充分段优先提示并复验。端到端成功归于混合系统，不计为 InternVLA 独立完成。
- 活动任务中请求切回代码模式得到 HTTP 409，原任务继续。Console 刷新后保持混合模式及同一 Session。

- 复验 `console/runs/20261204-162838` 同样从 seed 11 启动。抓取先运行真实 InternVLA（2 批、12 帧），下一批首帧右夹爪目标 0.797984 rad 超出上限 0.785398 rad，批次拒绝并回退 `pick`。放置段重新优先使用真策略（10 批、60 帧、正常交还），但新观测未核验到罐子落入托盘。后续恢复尝试出现回合超时且目标未达成，由测试方停止。真实策略记录在该目录 `ego-robot-1/policy-jobs.jsonl`。
- 复验报告 `/home/huawei/hqk/workspace/steward-stock-tray/console/runs/20261204-162838/stock-tray-a155c71f4c30481fa43e098d859a2dce.json`。最长连续离架夹持 5.166 秒，未达到托盘内释放及承托，`success=false`。两次混合实跑分别验证了技能回退完成和策略覆盖两段后仍未达标的情形。
- 两次 Console 真策略使用相同 checkpoint revision，执行块上限 6 帧、每分段 60 帧、策略父任务 600 帧、单次推理 45 秒、分段墙钟 240 秒。复验的 Console 回合预算为 180 秒。
- 已运行的旧 profile 输出快照检查在 4090 的干净 HEAD 上也失败，代码策略与组装策略的实际目录输出均与改动后逐字节相同。混合模式的其他未完成条目仍保留在任务清单。

## 剩余验收补测

- DSH build 后运行 `node --test dsh/test/{tools,task-tool-catalogue,runtime-profile}.test.mjs tests/console-navigation.test.mjs`，82 项全部通过。PTC 重放分别验证混合模式的嵌套策略调用与绑定、代码模式与保护复查拒绝同一旧程序，保留观察入口。沿用的 G1 相机测试断言已对齐现有头部和双腕 RGB-D 声明。
- Python 策略、停稳、RAB、Console 与会话组合回归 49 通过、1 缺资产跳过、1 端到端用例另跑；补齐资产后木托盘非端到端测试 5 通过。阻塞推理期间注入保护、Episode 重启和 Runtime 关闭，均取消分段并拒绝迟到动作。
- 新增 Console 状态测试验证回合结束后帧数更新、迟到 Session 与重复终态过滤、同 Session 续轮、活动作业终止。测试与现有工具目录回归 2 项通过。
- 固定策略全流程第一次复跑遇到 Ego 进程原生段错误；重新启动后一次导航后的停稳未达标，S2 进入只读复查，未向机器人继续派发动作。该次记录在 `/home/huawei/hqk/workspace/steward-stock-tray/console/runs/20261204-163653/ego-robot-1/policy-jobs.jsonl`。检查使用原速度阈值。

- 新实例固定策略端到端复验成功。Episode 1、seed 11，Console 派发固定策略移动操作段，2 批共 4 帧后停稳并唤起同一 Session。S2 核验仍为空手，随后导航、用 `pick` 抓取、导航到茶几并用 `place` 放置。世界确认连续离架持有 38.97 秒，在托盘内释放并由托盘承托，达标后自动停止父任务。报告 `/home/huawei/hqk/workspace/steward-stock-tray/console/runs/20261204-163912/stock-tray-2c63b0e570a244a4a15dc62b71d4b931.json`。
- 报告回归验证同初态标识、配置版本、任务隔离与未完整写入的策略行。实际固定策略与前次真实权重成功运行同为 G1、seed 11、同一场景和 `StockTrayAssessment`；运行报告及校验后对照汇总在 `/home/huawei/hqk/workspace/steward-stock-tray/policy-validation-comparison.json`。真实策略达标的抓放仍由技能回退完成，固定策略也只验证保持和回退。
- 成功复验的世界侧判分和后续运动停稳分别核对。达标后父任务结束且新动作已被禁止；最终保护停稳确认仍持续显示 `stopping`，测试方关闭了该独立仿真实例。停稳路径在独立 Console 与 Runtime 测试中通过；这次物理达标报告不计作停稳成功。InternVLA 推理服务继续运行。

## 对齐 RAB 的完整动作投影

- 对给定的右夹爪目标 `0.794521152973175` rad，回归验证上游投影将其限幅到当前 G1 上限 `0.785398` rad，其他有效关节目标保持原值。投影后的前缀仍经过 strict codec 与 G1 原生动作校验。非有限值和过期观测身份仍拒绝执行。策略分段及 G1 native22 动作流共 12 项通过。
- 在独立 Console（7790）用 seed 11、同一 checkpoint、6 帧执行块和 60 帧分段预算复跑木托盘。两个真实策略抓取分段各完成 10 批、60 帧，均停稳并返回 `review-boundary`。第一段记录 16 次右夹爪限幅，最大原值 `0.8001869916915894` rad；两段均未出现关节越界批次拒绝，S2 核验均未抓起罐子。
- S2 回退 `pick` 抓住罐子，世界侧测得持续离架持有 100.0965 s。后续导航中 S2 观察到失持，未完成托盘放置，测试方停止并关闭独立实例。物理评分 `success=false`。运行目录 `/home/huawei/hqk/workspace/steward-stock-tray/console/runs/20261204-170723`，其中 `ego-robot-1/policy-jobs.jsonl` 记录 `actionProjection` 原值、应用值及原因；世界报告 `stock-tray-4b8aad496f2d4e33b85ab7767bc467fe.json`。
