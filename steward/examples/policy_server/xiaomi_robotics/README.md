# 在昇腾上运行 Xiaomi Robotics 1

工作目录为仓库内层的 `steward/`。Steward 的 World 和 Ego 使用项目环境和 `policy` 可选依赖。
模型服务单独使用 Python 3.11、CANN 9.1、PyTorch 2.10、torch-npu 2.10.0.post7 和 bfloat16。
服务加载本地模型中的 Python 代码，只使用校验过的快照。
本次验证的 [模型版本](https://huggingface.co/XiaomiRobotics/Xiaomi-Robotics-1-RoboCasa365/tree/3a6d0293bfa90759d34a7fc48c2c62413cd7bcf4)
位于 910C 的 `var/policy-dev/model`。

## 启动服务

新环境可用 `uv venv --python 3.11 var/policy-dev/env` 创建，再用
`uv pip install --python var/policy-dev/env/bin/python -r examples/policy_server/xiaomi_robotics/requirements.txt` 安装依赖。
已有服务运行时跳过启动步骤。示例把物理设备 1 映射到进程内 npu:0，请先检查该卡是否空闲。

```sh
source /usr/local/Ascend/cann/set_env.sh
export ASCEND_RT_VISIBLE_DEVICES=1 OMP_NUM_THREADS=6 TOKENIZERS_PARALLELISM=false
export HF_HUB_OFFLINE=1 PYTHONPATH="$PWD/src:$PWD" MIBOT_SERVER_SEED=7
d=var/policy-dev
"$d/env/bin/python" -m examples.policy_server.xiaomi_robotics --model-dir "$d/model"
```

服务仅监听本机 18086，单卡一次处理一个请求。会话之间隔离历史帧。取消时已提交的计算可能仍占用设备，收到 NPU busy 时应重新发起新任务。
服务端 `decode_action` 使用 RoboCasa365 统计量，返回 16 × 12 的 float32 动作。

## 通过 S2 调度

在 Console 中向 S2 下发任务，例如“打开面前的柜门”。机器人应已在柜前。
S2 用 `policy_list` 确认服务可用，通过 `policy_execute` 提交英文操作指令，
再用 `policy_wait` 查看相机画面和执行进度。可用 `policy_status` 查询状态。
确认任务完成或需要干预时，使用 `policy_stop` 停止执行。策略运行期间不能同时导航。

仅 `PandaOmronEgoRuntime` 注册 Policy。启动时使用 `textured` 外观，确保相机能看到纹理。
默认注册表见 [policies.toml](../../../config/policies.toml)，自定义模型见[接入说明](../README.md)。
`STEWARD_POLICY_URL` 默认为 `ws://127.0.0.1:18086`，`STEWARD_POLICY_MAX_STEPS` 默认为 600，
`STEWARD_POLICY_TIMEOUT` 为单次推理等待上限，默认 60 秒。
`policy_wait` 的真实时间超时仅唤回 S2。执行中断后先确认任务已终止，再重新获取导航回执。
控制步响应丢失时禁止继续运动，需核实机器人状态并重建 Ego。
详见[设计文档](../../../docs/specs/policy-skill.md)。
