# Steward Wiki · 仿真与真机 Console 怎么加载 DSH 配置

**每轮对话的工具由本轮 DSH 进程加载的配置决定。** 仿真 Console 选择 `ego` 并覆盖仿真 Ego API 地址。真机 Console 选择 `ego-real`，再用临时 patch 把基础工位工具切换为 Motion 工具。两边都可以通过 `--session-id` 续接聊天记录。

本文对照本地仿真基线 `b0af02e596` 和 AgileX 的 `a4a07de082`。命令从各自机器的仓库根目录执行。

- [配置按什么顺序加载](#配置按什么顺序加载)
- [仿真与真机实际加载什么](#仿真与真机实际加载什么)
- [安装和启动命令](#安装和启动命令)
- [Console 每轮执行的 DSH 命令](#console-每轮执行的-dsh-命令)
- [如何核对当前配置](#如何核对当前配置)

## 配置按什么顺序加载

| 概念 | 在这条链路里的作用 |
| --- | --- |
| `DSH_HOME` | 指定 DSH 的数据目录。DSH 从这里查找 profile 和会话记录。仿真机器人、世界侧和真机 Console 默认各用独立目录。 |
| Profile | 一套有名字的启动配置。`--profile ego` 选择仿真机器人配置，`--profile ego-real` 选择真机基础配置。 |
| Bundle | Profile 安装的一组插件及其配置。安装脚本先从模板创建 profile，再用 `dsh plugin --profile <名称> add <bundle>` 加入 Steward 自己的配置。 |
| Patch | 按插件行的 `id` 覆盖配置或禁用插件，也可插入新的插件行。`--patch` 指向本轮要叠加的文件。 |
| Session | 保存对话及工具调用历史。`--session-id` 指定要继续哪段会话。 |

DSH 先应用 profile 声明的 bundle，再应用 `$DSH_HOME/profiles/<名称>/cordis.patch.yml` 和 `$DSH_HOME/cordis.patch.yml`，最后应用命令行 `--patch`。指定 `config` 时，patch 按插件行的 `id` 替换该行整段配置。Cordis 按合成后的配置加载插件，工具插件注册到 `ctx.tools`，provider 则给工具提供可调用的服务，例如 `ctx.ego`。 [DSH 配置层规则](../../docs/architecture.md#profiles-and-bundles) · [Profile 与工具插件类图](steward-architecture.md#dsh-的-profile-与工具插件)

```mermaid
flowchart LR
    A["DSH_HOME + --profile"] --> B["按顺序加载 Profile 的 bundles"]
    B --> C["叠加 Profile patch 和 Home patch"]
    C --> D["叠加 Console 每轮的 --patch"]
    D --> E["Cordis 加载 provider、工具与技能来源"]
    E --> F["DSH 处理本轮消息"]
    S["--session-id 选中已有对话"] --> F
```

同一个 Session ID 的下一轮仍会按本轮配置组装插件。新建会话会从新的聊天记录开始。只要 Console 仍使用同一个 profile 和 patch 逻辑，两轮看到的工具就相同。

## 仿真与真机实际加载什么

| 项目 | 仿真机器人 Console | 真机 Console |
| --- | --- | --- |
| 默认 DSH home | `steward/var/dsh/robot-1` | `steward/var/dsh/ego-real-console` |
| Profile 和基础 bundle | `ego`，默认由 `headless` 创建，安装 `dsh-bundle-ego`。安装脚本还加入 NovelAnything 和 RGB-D 视频生成 bundle。 | `ego-real`，由 `headless` 创建，安装 `dsh-bundle-ego-real`。这个 bundle 的基础入口是工位工具和工位 provider。 |
| 本轮 patch | 覆盖 `steward-ego-runtime` 的 `endpoint` 和 `owner`，指向本轮的仿真 Ego API。 | 禁用 `steward-real-runtime` 和 `steward-real-tools`，插入 Motion provider 和 Motion 工具。还设置 DeepSeek Flash、技能目录和原生工具模式。 |
| 生效的工具插件 | `@steward/dsh-tool-ego`，配套的仿真守卫、反思和能力库也由 `dsh-bundle-ego` 装入。 | `@steward/dsh-tool-ego-real/motion`。 |
| 生效的 provider | `@steward/dsh-ego-runtime-client`，通过 HTTP 调仿真 Python `EgoRuntime`。 | `@steward/dsh-tool-ego-real/motion-provider`，通过本机 HTTP 调 Console 创建的 Python `Motion`。 |
| 模型怎么调用 | `tools.mode: ptc`，EA 通过 `run_code` 调 `ego_observe`、`ego_predict`、`skill_run`、`skill_status` 等工具。 | `tools.mode: native`，EA 直接调用 `get_navigation_state`、`ego_state`、`navigate_to_pose`、`lift_move`、`clear_motion_fault`、`body_stop`。另外可调用 `skill` 读取操作规程。 |
| `SKILL.md` 从哪来 | 仿真安装脚本额外装入的两个感知 bundle 各提供自己的技能来源，例如 NovelAnything 和 RGB-D 视频生成。 | Console 只为这套技能注册 `dsh-bundle-ego-real/skills` 的连接快照，`includeDefaultRoots: false`。当前目录包含 `manhattan-navigation`，修改后重新连接机器人才会读取新的快照。 |

[仿真安装脚本](../../steward/scripts/setup-dsh-profiles.sh) · [仿真 bundle](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [仿真工具源码](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [真机基础 bundle](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-bundle-ego-real/cordis.patch.yml) · [真机 Console patch](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/chat.py#L50-L71) · [真机技能目录](https://github.com/hosea1008/steward/tree/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-bundle-ego-real/skills)

### 为什么仿真的 pick 和 place 不会出现在真机 Console

仿真把 `pick`、`place` 做成 `ego_predict` 接收的动作名。Agent 先请求预测，再把收据交给 `skill_run`，由仿真 `SkillExecutor` 执行。真机 Console 实际装配的是 Motion 工具，调用目标是底盘和升降。基础 `ego-real` 的工位版 `skill_run` 也被 Console patch 禁用了。要判断 Console 能执行什么，查看本轮注册的工具即可。 [仿真技能类型](../../steward/dsh/packages/dsh-ego/src/index.ts#L38) · [真机 Motion 工具注册](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-tool-ego-real/src/motion.ts#L20-L72)

`SKILL.md` 给 Agent 提供一组操作步骤。例如 `manhattan-navigation` 指导 Agent 调用已有的 `get_navigation_state` 和 `navigate_to_pose`。它可以改变 Agent 怎样使用工具。新增一个能控制设备的工具仍需通过插件注册、provider 转发和运行时执行。 [真机技能示例](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-bundle-ego-real/skills/manhattan-navigation/SKILL.md)

### 仿真世界侧是另一个会话

仿真 Console 的世界对话使用 `world-task` profile 和 `steward/var/dsh/world`。安装脚本为它加入 `dsh-bundle-world`。每轮 patch 将 `steward-world-api` 接到当前 WCA 地址，供世界工具编排场景。独立的 World Harness 网页使用 `world` profile，由同一个脚本创建。 [仿真 Console 的两个 Agent 配置](../../steward/src/steward/world/chat.py#L307-L322) · [世界 bundle](../../steward/dsh/packages/dsh-bundle-world/cordis.patch.yml)

## 安装和启动命令

### 仿真 Console

首次安装 Harness profile，然后启动仿真。以下命令假定已在 `steward/` 下用 `uv sync` 安装 Python 环境。

```sh
steward/scripts/setup-dsh-profiles.sh
steward/.venv/bin/steward up --scenario phase0-shuttle --no-dispatch-task
```

浏览器打开 `http://127.0.0.1:7400/console`，在机器人对话提交任务。`--no-dispatch-task` 关闭场景启动后的自动派发。Console 本身启动后，Python 仿真与 Ego API 已经运行。发消息时才为当前回合启动 DSH。 [仿真启动说明](../../steward/README.md) · [仿真 CLI 入口](../../steward/src/steward/cli.py#L426)

已运行仿真并使用脚本直接发起一个 Ego Harness 回合时，可运行 `steward/scripts/run-ego.sh "观察当前场景"`。该脚本使用仿真 `ego` profile，读取 `steward/.env` 并转发 CLI 参数。Console 自动生成临时 patch 的逻辑在 Python `HarnessChat` 中。 [命令行启动脚本](../../steward/scripts/run-ego.sh)

### 真机 Console

首次安装 Console 独立 home 中的 `ego-real` profile。然后用已安装 Steward 及 `real` 依赖的 Python 环境启动 Console。

```sh
STEWARD_REAL_HOME="$PWD/steward/var/dsh/ego-real-console" steward/scripts/setup-real-ego-profile.sh
PYTHONPATH=steward/src steward/.venv/bin/python -m steward.ego.real.console --key-file key.txt
```

从浏览器访问 `http://<AgileX主机地址>:8400/console`，加载并连接机器人配置后，操作员对话才有对应的 Motion 连接和真机技能目录。`--key-file key.txt` 也可用环境变量 `DEEPSEEK_API_KEY` 代替。仅检查对话和工具接线时，在启动命令加 `--no-actuation`。 [真机启动说明](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/README.md#启动)

`setup-real-ego-profile.sh` 单独运行时默认使用 `steward/var/dsh/ego-real`，上面的命令显式设置了 Console 使用的 `ego-real-console`。工位独立入口 `steward/scripts/run-real-ego` 使用工位 home 和该脚本选定的模型 patch。真机 Console 的 Motion patch 由 `RealChat` 按轮生成。 [真机 profile 安装脚本](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/scripts/setup-real-ego-profile.sh) · [独立工位入口](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/scripts/run-real-ego)

## Console 每轮执行的 DSH 命令

下面是 Console 首轮实际组装的命令。为便于阅读，示例以仓库根目录为基准写路径。Python 启动子进程时使用 DSH 的绝对路径，并指定工作目录。机器人对话在各自 DSH home 下的 `workspace/` 中运行，仿真世界对话使用 `steward/`。

```sh
# 仿真机器人
DSH_HOME="$PWD/steward/var/dsh/robot-1" steward/dsh/node_modules/.bin/dsh \
  --profile ego --patch "$TURN_PATCH" --json -

# 仿真世界对话
DSH_HOME="$PWD/steward/var/dsh/world" steward/dsh/node_modules/.bin/dsh \
  --profile world-task --patch "$TURN_PATCH" --json -

# 真机 Console
DSH_HOME="$PWD/steward/var/dsh/ego-real-console" steward/dsh/node_modules/.bin/dsh \
  --profile ego-real --patch "$TURN_PATCH" --json -
```

`TURN_PATCH` 在示例中代表本轮临时文件的路径。Console 调用 `HarnessChat._run()` 把当前 Agent 的 patch 写入系统临时目录，文件名形如 `steward-robot-*.yml`。仿真 patch 带当前接口地址，真机 patch 还为 Motion provider 传入本机地址、私有 token 和超时。任务文本从标准输入传入，因而命令末尾是 `-`。DSH 用 `--json` 输出事件，供 Console 读取工具结果和 Session ID。回合清理时删除临时 patch。 [共用回合启动器](../../steward/src/steward/world/chat.py#L524-L594) · [真机 patch 生成器](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/chat.py#L50-L71)

续聊时，Console 在最后的 `-` 前插入 `--session-id "$SESSION_ID"`。例如真机续聊的参数为 `--profile ego-real --patch "$TURN_PATCH" --json --session-id "$SESSION_ID" -`。真机 Console 的“新会话”会让下一条消息创建新 Session，旧会话日志仍保存在磁盘。设备连接和本次连接的技能快照继续使用。 [DSH 启动参数](../../steward/src/steward/world/chat.py#L524-L541) · [真机 Console 会话与 Skills](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/README.md)

### 临时 patch 长什么样

仿真机器人 patch 的完整结构如下。地址取自当前仿真 Ego API。

```yaml
- id: steward-ego-runtime
  config:
    endpoint: 'http://127.0.0.1:7420'
    owner: 'operator'
```

真机 Console patch 中和工具切换直接相关的是下面这些行。地址、token 和技能目录由 Console 填入。

```yaml
- id: steward-real-runtime
  disabled: true
- id: steward-real-tools
  disabled: true
- insert:
    - id: steward-motion-runtime
      name: '@steward/dsh-tool-ego-real/motion-provider'
      config:
        endpoint: '<当前 Motion HTTP 地址>'
        token: '<Console 持有的私有 token>'
        timeoutMs: 650000
    - id: steward-motion-tools
      name: '@steward/dsh-tool-ego-real/motion'
- id: tools
  config:
    mode: native
- id: tool-skill
  disabled: false
- id: skill-filesystem
  disabled: false
  config:
    providerName: steward-real-skills
    includeDefaultRoots: false
    watch: false
    bundledSkillDir: '<当前连接的技能快照目录>'
- id: ptc-runtime
  disabled: true
- id: workflow-ptc
  disabled: true
```

## 如何核对当前配置

用 `--dump-config` 查看合成后的插件配置，命令退出后即可对照各行的 `id`、开关和工具模式。下面分别查看仿真 profile 和真机 Console home 中的基础工位 profile。

```sh
DSH_HOME="$PWD/steward/var/dsh/robot-1" steward/dsh/node_modules/.bin/dsh \
  --profile ego --dump-config

DSH_HOME="$PWD/steward/var/dsh/ego-real-console" steward/dsh/node_modules/.bin/dsh \
  --profile ego-real --dump-config
```

查看真机 Console 本轮的组合，需在第二条命令加 `--patch "$TURN_PATCH"`。看到 `steward-motion-runtime`、`steward-motion-tools` 生效以及 `tools.mode: native`，就能区分它和基础工位配置。排查时可用替代地址和 token 生成一份同结构的 patch。配置输出可能含连接凭据，分享前移除。网页上的“已支持的 Tools”和“已支持的 Skills”分别用于查看设备动作目录和操作规程目录。 [DSH 配置查看命令](../../docs/architecture.md#profiles-and-bundles) · [真机 Console 界面说明](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/README.md)
