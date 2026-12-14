# 工厂拣料 Console

项目在 910C 上的工作目录是 `/root/hqk/workspace/steward/steward`。源码目录拼作 `app/factoy`，Python 入口是 `steward.factory`。

## 访问已运行的服务

在本机执行以下命令并保持连接。已有端口转发时直接打开 [工厂拣料 Console](http://127.0.0.1:7480/)。

```sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:7480:127.0.0.1:7480 steward-910C
```

本机端口被其他程序占用时，把第一个 `7480` 改为 `17480`，再访问 http://127.0.0.1:17480/ 。

## 在 910C 上启动

首次部署请先按 [Steward 说明](../../README.zh.md) 安装 Python 依赖、配置 ego profile 和模型凭据。以下命令沿用 910C 的端口和场景目录。每个终端都先登录并进入工作目录。

```sh
ssh steward-910C
cd /root/hqk/workspace/steward/steward
```

先检查监听端口。服务已运行时跳过对应步骤，避免重复启动。

```sh
ss -ltnp | grep -E ':(747[0-2]|748[0-2]) '
```

### 终端 1 · 物料服务（7482）

```sh
.venv/bin/python -m steward.factory materials
```

### 终端 2 · 订单服务（7481）

```sh
.venv/bin/python -m steward.factory orders
```

### 终端 3 · 准备场景并启动仿真（7470–7472）

仅在首次创建场景时执行下面的命令。已有 `var/factory/final-world` 场景时直接启动仿真。需要重建场景时，先确认没有执行中的订单并停止仿真。

```sh
.venv/bin/python -m steward.factory scene \
  --world-data var/factory/final-world \
  --materials http://127.0.0.1:7482
```

启动无桌面仿真，等待从工厂 Console 手动派发任务。

```sh
MUJOCO_GL=osmesa GALLIUM_DRIVER=softpipe \
  .venv/bin/python -m steward.cli --root "$PWD/var/factory/final-world" up \
  --scenario factory-picking --wca-port 7470 --robot-port 7471 --api-port 7472 \
  --no-dispatch-task --world-harness "" --speed max --turn-budget-s 1600
```

### 终端 4 · 工厂 Console（7480）

`--world` 端口必须与仿真的 `--wca-port` 一致。

```sh
.venv/bin/python -m steward.factory console --world http://127.0.0.1:7470
```

## 验证与停止

建立 SSH 转发后，在本机执行以下命令。首页、订单和库存接口应分别返回 HTTP 200。

```sh
for endpoint in / /api/orders /api/stock; do
  curl -fsS -o /dev/null -w "$endpoint HTTP %{http_code}\n" "http://127.0.0.1:7480$endpoint"
done
```

在订单页选择物料并创建订单，进入详情页，等场景就绪后点击「启动任务」。操作细节见 [工厂拣料运行说明](docs/factory-picking-run.md)。

确认没有进行中的任务后，在上述前台终端按 4、3、2、1 的顺序分别按 Ctrl+C 停止服务。订单和库存保存在 `var/factory/` 下的 SQLite 文件中。
