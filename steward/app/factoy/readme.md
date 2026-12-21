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

## Inventory 与 Isaac Sim

在内层 `steward/` 目录启动。使用已配置的 Ego Harness 和 Isaac Sim 5.1 Python 环境。按 [Steward 说明](../../README.zh.md) 设置许可环境变量和 `STEWARD_ISAAC_PYTHON`。下列四条启动命令分别在不同终端运行，各终端先设置相同的配置与目录。

```sh
cfg=app/factoy/factory/inventory_scene.json
root="$PWD/var/factory-inventory"
mkdir -p "$root/robot"
test -e "$root/robot/profiles" || ln -s "$PWD/var/dsh/robot-1/profiles" "$root/robot/profiles"
```

```sh
.venv/bin/python -m steward.factory --config "$cfg" materials --port 7502 --orders http://127.0.0.1:7501
.venv/bin/python -m steward.factory --config "$cfg" orders --port 7501 --materials http://127.0.0.1:7502
.venv/bin/python -m steward.cli --root "$root/world" up --scenario inventory --simulator isaac-sim --phase phase0 --wca-port 7490 --robot-port 7491 --api-port 7492 --no-dispatch-task --world-harness "" --robot-harness "$root/robot" --speed max --turn-budget-s 1600
.venv/bin/python -m steward.factory --config "$cfg" console --port 7500 --orders http://127.0.0.1:7501 --materials http://127.0.0.1:7502 --world http://127.0.0.1:7490 --robot-home "$root/robot"
```

通过端口转发访问 [Factory Console](http://127.0.0.1:7500/)。Inventory 使用内置场景，跳过原有的 `steward.factory scene` 步骤。若指定其他数据目录，三个业务进程应统一传入 `--data`。两个场景的同名物料编码互相独立。

面向货架，左台是橙色拣料篮，右侧蓝台是 D01。九个框中左下为空，其余八框共 109 件。中右和下右均按混合库位计数。已有旧布局的库存数据库可通过「案例重置」按新布局初始化。「数据初始化」载入默认样例后提交，可创建 M04（中左线缆袋）和 M07（下中纸盒）各一件的订单。提交初始化保留已有余额，也不会移动实物。需要归档旧订单并恢复实物和初始库存时，使用「案例重置」。

M01（上层左框）和 M04（中层左框）按库位逐件取同类线袋。Agent 用当前 Ego 观测选袋，候选轨迹消失后可在同框重新选取。验件准备返回倾斜箱底的高度范围和箱沿高度，供抓取和抬升判断。工厂服务核对 PhysX 两侧夹指持续接触同一物体、源框少一件、单件越过箱沿、同一件入篮及夹爪松手，再允许登记扣减。多件或结果不明时暂停取料。扣减响应不明时用原记录 ID 重试。
