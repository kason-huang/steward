# 接入 Policy 推理服务

从仓库内层的 `steward/` 目录操作。Ego 需要项目的 `policy` 可选依赖。模型服务使用独立的 Python 环境。运行现有模型请看 [Xiaomi Robotics 1 启动和验证](xiaomi_robotics/README.md)。

## 注册另一个模型

复制[默认注册表](../../config/policies.toml)，在副本末尾追加一个 `[[policies]]` 表。每个服务需要实现 [Policy 协议](../../docs/specs/policy-skill.md)，并在 `info` 响应中返回与注册项相同的模型 ID。

```sh
mkdir -p var
cp -n config/policies.toml var/policies.toml
export STEWARD_POLICY_CONFIG="$PWD/var/policies.toml"
```

以下片段假设第二个服务在本机 18087 端口提供相同的 PandaOmron 接口，每次返回 8 步动作。请按实际模型填写。

```toml
[[policies]]
id = "my-pandaomron"
description = "PandaOmron kitchen manipulation"
url = "ws://127.0.0.1:18087"
action_chunk_size = 8
embodiment = "robocasa-panda-omron"
cameras = ["robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand"]
state_space = "eef_relative_fingers_base_14"
action_space = "pandaomron_osc"
action_dimensions = 12
control_hz = 20
```

注册表描述模型要求。Ego 独立声明机器人能提供的相机顺序、状态格式、动作格式、维度和控制频率。两者不匹配时，`policy_list` 会显示该模型不可用。推理返回的动作矩阵必须为有限的 float32 数值，形状为 `[action_chunk_size, action_dimensions]`。

## 选择模型

- Ego 启动时读取注册表。设置 `STEWARD_POLICY_CONFIG` 可替换整个注册表。修改后重启 Ego，建议使用绝对路径。
- 省略策略 ID 时，依次使用 `STEWARD_DEFAULT_POLICY`、文件顶层的 `default`、第一个注册项。重复 ID、空列表或找不到默认 ID 时会报错。
- `STEWARD_POLICY_URL` 只覆盖当前默认模型的地址。切换默认模型前，检查是否需要 `unset STEWARD_POLICY_URL`。
- 用 `policy_list` 查看服务可用性。指定模型时用 `policy_execute(instruction="Open the cabinet doors.", policy="my-pandaomron")`。注册表只声明服务地址，推理进程需要独立启动。
