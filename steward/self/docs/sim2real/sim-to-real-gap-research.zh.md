# 仿真里能抓杯子，为什么真机会掉？

想象 Steward 要开到桌边，把杯子拿起来，再放到托盘上。仿真里，它看到杯子、靠近、闭爪，顺利完成。到了真机，同一套程序可能停得离桌子远了一点，夹爪只碰到杯沿，或者杯子刚抬起来就滑掉了。

这就是 **Sim-to-Real Gap（仿真到现实的差距）**。我们想找的是两边**从哪一步开始不一样**。机器人看见的东西、发出的命令、手实际走过的路线、杯子最后的位置，都可以分别拿来比较。 [现实差距综述，§2–3](https://arxiv.org/html/2510.20808)

本文的文献更新至 2026 年 11 月 30 日。Steward 的时钟行为做过本地验证，文中的抓放和靠台实验是待验证的方案。

## 仿真和真机，最容易差在哪

Aljalbout 等的综述把差异分为物理、感知、驱动与控制、系统设计四类。这里按靠台和抓杯时要查的问题，把 22 项差异分成六组。表中注明 Steward 的是项目自己的设置。 [Aljalbout 等，§3 和图 2](https://arxiv.org/html/2510.20808#S3) · [Muratore 等综述](https://doi.org/10.3389/frobt.2022.799893) · [Da 等，§3.2](https://arxiv.org/html/2502.13187)

比如杯子从指间滑下来，可以去「物体受力后怎么动」这组查杯子的重量和指垫的摩擦。杯子已经滑了，机器人却没察觉，要查「视觉与传感器」里的触觉反馈。点每组第一行的组名，可以跳到正文看例子。

| 类别 | 具体差异 | 仿真怎么做 | 真机上会发生什么 | 会出什么问题 |
| --- | --- | --- | --- | --- |
| **[时间与延迟](#等模型答复时世界还在动吗)** | **时间流逝** | Steward 可以在等模型处理一帧画面时暂停世界，设成 1 倍速也一样。 | 计算期间，车可能继续走，杯子也可能被人挪走。 | 指令终于发出时，夹爪伸向拍照那一刻杯子所在的位置。 [Steward 时钟](../../../steward/src/steward/world/sim.py#L874) |
| 时间与延迟 | **拍照、发令和反馈的时刻** | 简化仿真每一步先拍照、再发令、再读结果，每次间隔相同。 | 相机、电机各有自己的节奏，画面和命令在传输中还可能排队。 | 车已经转正，控制器刚收到的画面却还显示偏左，于是又往右转一次。 [综述 §3.4](https://arxiv.org/html/2510.20808#S3.SS4) · [Tan 等，真机反馈延迟](https://roboticsproceedings.org/rss14/p10.pdf) |
| 时间与延迟 | **模型算下一段动作要多久** | 如果仿真等模型算好才推进下一步，算得再慢，模拟手臂也能从拍照时的位置接着走。 | 真机等新动作时，要么在两段动作之间停一下，要么继续执行上一段。这时手已经移动，新动作得接上手现在的走向。 | 停下来等，原本连贯的动作会一顿一顿。边走边算却直接换到另一条路线，手可能突然拐弯。RTC 专门研究怎样接好这两段。 [RTC，§2、图 2–3](https://arxiv.org/html/2506.07339#S2) |
| **[控制与执行](#同样发出往前走车和手真的走得一样吗)** | **控制命令的意思** | 接口可以收地图上的目标位置，也可以收“沿车头方向再走 5 厘米”。 | 真机接口有自己的坐标、单位和控制方式。如果收的是速度，还要约定持续多久。 | 把车头方向当成地图方向，车转身后会走错边。速度命令保持太久则会冲过桌沿。 [Da 等，§3.2](https://arxiv.org/html/2502.13187) |
| 控制与执行 | **轮子和电机能否做到** | Steward 的 AgileX 仿真直接控制车身在平面上的位置和朝向，轮关节固定。 | 轮子要靠地面摩擦推车，可能打滑。带重物时，电机也可能碰到电流上限。 | 同样的目标，车可能停歪。手臂空载能到位，带着东西却可能抬不够高。 [Steward 本体](../../../steward/README.md) · [综述 §3.3](https://arxiv.org/html/2510.20808#S3.SS3) |
| 控制与执行 | **通信中断和保护停机** | 仿真可以假定每条指令都送达，持续执行到终点。 | 有些底盘长时间收不到新指令会自动刹车，机械臂遇到阻力也可能触发保护。 | 上层还在等“已经到桌边”，车其实半途就停了。 [综述 §3.4.1–2](https://arxiv.org/html/2510.20808#S3.SS4) |
| **[视觉与传感器](#机器人看见的是同一个杯子吗)** | **彩色照片长什么样** | 渲染器按设好的灯、桌面花纹和杯身材质画图。 | 窗边有逆光，亮面杯身会反光，花桌布也会让杯沿不显眼。 | 杯子完全没动，换块桌布，机器人就可能漏掉它或认错边缘。 [SIMPLER，图 7](https://arxiv.org/html/2405.05941#S6.SS3) |
| 视觉与传感器 | **镜头从哪里拍、怎么拍** | 虚拟相机的焦距、视角和安装位置都已知，简化设置还能让整帧都清晰。 | 镜头可能装低或装斜。车转动时，曝光期间画面会拖糊，逐行拍摄还会让直边看起来歪斜。 | 杯沿可能看不清。即使认对了杯子，按错误的安装角度把像素换成手的位置，夹爪也会伸偏。 [综述 §3.2.1](https://arxiv.org/html/2510.20808#S3.SS2.SSS1) |
| 视觉与传感器 | **深度图量到哪里** | 理想深度图直接从三维模型读出镜头到杯壁的距离。 | 透明杯在彩色照片里看得见，深度相机却可能缺一块读数，或量到后面的桌面。 | 杯子认对了，夹爪却伸到了它后面。 [ClearGrasp，图 3](https://arxiv.org/html/1910.02550v2) |
| 视觉与传感器 | **机器人知道自己在哪、碰到了什么** | 仿真可以直接给车身位置、物体轮廓和接触点。 | 真机要从轮子转数、图像或力传感器推算。轮子空转时，里程计仍可能显示车往前走了。 | 程序以为已到桌边便开始伸手，实际还差一截。没有触觉的夹爪也可能察觉不到杯子开始滑。 [综述 §3.2](https://arxiv.org/html/2510.20808#S3.SS2) · [AnyRotate 真机实验](https://proceedings.mlr.press/v270/yang25c.html) |
| **[空间与形状](#手伸得进去吗抓住后能沿哪条路动)** | **桌上有没有伸手的空间** | 训练时可以总把杯把朝外，旁边留空。 | 真实桌上杯把可能朝墙，旁边还有碗。人也可能在机器人伸手时移动托盘。 | 即使看准了杯把，原来练熟的路线也可能碰碗，或把杯子放到托盘原来的位置。 [RialTo，图 5](https://arxiv.org/html/2403.03949v3#S4.SS1) |
| 空间与形状 | **物体的尺寸、形状和空隙** | Steward 的普通杯模型用一个实心圆柱判断碰撞。 | 真杯有杯壁和内腔，不同杯口的内径也不同。 | 从外面夹杯身时，夹爪能碰到杯子。往杯里放勺子时，同一个模型却会在本该是空的地方挡住勺子。 [Steward 杯子模型](../../../steward/src/steward/assets/generators.py#L195) · [综述 §3.2.5](https://arxiv.org/html/2510.20808#S3.SS2.SSS5) |
| 空间与形状 | **抽屉和门沿什么路线开** | 模型把滑轨方向和门轴位置写好了。 | 新柜子的门轴可能在另一边，抽屉导轨也可能和机器人拉的方向有夹角。 | 把手抓对了，照原方向拉却会卡住或让夹爪从把手上滑脱。 [Sim2Real²，真机开合实验](https://ttimelord.github.io/Sim2Real2-site/) |
| **[物体受力后怎么动](#物体受力后怎么动)** | **翻腕时，物体还有没有支撑** | MuJoCo 默认的重力加速度竖直向下，大小为 9.81 米/秒²。如果只练手掌朝上，物体一直有掌心托着。 | 同一房间里，重力仍朝下。手掌翻向侧面时，原来的支撑消失，手指要靠摩擦留住物体。 | 机器人掌心朝上能转动物体，翻腕时却可能让它滑落。 [MuJoCo 重力设置](https://mujoco.readthedocs.io/en/stable/XMLreference.html#option-gravity) · [AnyRotate](https://proceedings.mlr.press/v270/yang25c.html) |
| 物体受力后怎么动 | **物体有多重（质量）** | Steward 的普通杯默认重 250 克，每次都可以按这个数练。 | 同一只杯子装水后质量增加，举起来需要更大的力。 | 空杯夹得住，换成满杯，同样的夹力可能让它往下滑。 [Steward 杯子模型](../../../steward/src/steward/assets/generators.py#L195) · [Qi 等，图 1–2](https://proceedings.mlr.press/v205/qi23a/qi23a.pdf) |
| 物体受力后怎么动 | **重量分布在哪里（重心和转动惯量）** | 简化模型可以假定盒子里处处一样重。 | 盒里一端放了电池，重心就偏向那端。总质量相同，配重离转轴越远，也越难转起来或停住。 | 从正中夹起时，盒子可能向重的一端歪。按原来的力转腕，盒子也可能来不及转到目标角度。 [综述 §3.1.2](https://arxiv.org/html/2510.20808#S3.SS1.SSS2) · [Qi 等，图 2](https://proceedings.mlr.press/v205/qi23a/qi23a.pdf) |
| 物体受力后怎么动 | **接触面有多滑（摩擦）** | 可以给杯壁和指垫各填一个固定的摩擦值。有些仿真直接让抓到的物体跟着夹爪走。 | 光滑杯壁、硅胶杯套和沾水的指垫，夹住后能承受的拉力不同。 | 夹爪已经闭上，杯子仍可能在离桌后滑出去。推物体时也可能多滑一截。 [Peng 等，表 III](https://xbpeng.github.io/projects/SimToReal/SimToReal_2018.pdf) · [Steward 夹爪](../../../steward/README.md) |
| 物体受力后怎么动 | **碰一下后会不会弹开** | 仿真隔一个时间步算一次接触，用设定的材料参数估计碰撞和回弹。 | 零件落在托盘边上时，碰撞很短，可能弹起、翻转，再落一次。 | 两边首次落点相同，最后却可能一个留在盘里、一个弹到盘外。 [Acosta 等，方块落桌实验](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf) |
| 物体受力后怎么动 | **材料会不会变形** | 可以把物体当成硬块，或给所有布料设同一种软硬程度。 | 纸杯会被捏瘪。抓着同样的两个布角走同一条路线，布料不同，垂下来的部分也不同。 | 夹得更紧可能压坏杯子。按同一高度折布，另一只手可能接不到布边。 [布料操作综述](https://doi.org/10.1146/annurev-control-022723-033252) · [布料实测](https://doi.org/10.1109/LRA.2024.3360814) |
| 物体受力后怎么动 | **杯里的东西怎么流** | 可以只给杯子加重量，或者只模拟像水一样流动的液体。 | 杯子突然停下，水面还会晃。换成黏稠液体，同样的角度和时间，流出来的量也会变。 | 端杯可能洒水，倒液体可能够不到目标量。 [Lopez-Guevara 等，机器人倾倒实验](https://arxiv.org/abs/1904.02431) |
| **[重试与验收](#做完了是谁说的)** | **失败后怎么重试** | 可以一键把杯子精确摆回起点。 | 第一次夹空可能已把杯子推歪，第二次要从新位置开始。 | 仿真从原位重来能成功，真机原样再抓一次仍会抓空。 [综述 §3.4.3](https://arxiv.org/html/2510.20808#S3.SS4.SSS3) · [TRANSIC](https://arxiv.org/abs/2405.10315) |
| 重试与验收 | **怎样才算做完** | 仿真可以直接查杯子最后的位置和支撑它的物体。 | 真机报告“夹爪已打开”，还要看杯子是否稳稳落在托盘里。 | 如果按动作回执打分，杯子掉在盘外也可能记成成功。 [综述 §3.4.3](https://arxiv.org/html/2510.20808#S3.SS4.SSS3) · [Steward 判定](../../../steward/docs/toy-assembly-operator-notes.md) |

- [1. 同一个任务，哪里会走岔](#1-同一个任务哪里会走岔)
- [2. 真机失败了，怎么找原因](#2-真机失败了怎么找原因)
- [3. 仿真的结果能信到什么程度](#3-仿真的结果能信到什么程度)
- [4. 找到原因后，怎么改](#4-找到原因后怎么改)
- [5. Steward 可以先做哪两个实验](#5-steward-可以先做哪两个实验)
- [6. 还有哪些问题值得测](#6-还有哪些问题值得测)
- [7. 四篇综述和五篇优先读的论文](#7-四篇综述和五篇优先读的论文)
- [8. 其余论文索引](#8-其余论文索引)

## 1. 同一个任务，哪里会走岔

### 等模型答复时，世界还在动吗？

机器人拍到杯子时，杯子在夹爪正前方。假设图像处理、模型推理和发命令一共花了 300 毫秒。这期间如果手和杯子还在相对移动，等动作真正开始，原来那个抓取点就可能偏了。相对速度是每秒 5 厘米时，300 毫秒大约就是 **1.5 厘米**。这是估算，实际偏差要看移动方向和机器人有没有持续修正。 [Tan 等，§V-A](https://roboticsproceedings.org/rss14/p10.pdf) · [RTC，§4.2](https://arxiv.org/html/2506.07339)

**Steward 的仿真可以在等待时停住世界。** 有两种情况。开启 `freeze_idle` 后，没有动作需要继续跑、也没有调用在等世界时间往前走时，仿真可以停着。除此之外，感知循环开始处理一帧时也可以暂时拦住世界时钟。即使设成 1 倍速、关闭空闲冻结，这种等待也还在。放开时钟后，仿真可能追上墙上的时间，因此只看整轮用了几秒会漏掉中途停过多久。 [世界时钟实现](../../../steward/src/steward/world/sim.py#L874) · [感知循环](../../../steward/src/steward/ego/runtime.py#L1560)

我在厨房场景里做了个小检查。设成 1 倍速、关闭空闲冻结，再持有时钟。外面过去约 **200 毫秒**，仿真里的时间走了 **0 毫秒**。放开后继续走。这验证了暂停机制。它会让抓取或靠台偏多少，还得用具体任务来测。 [仓库时钟测试](../../../steward/tests/test_world.py#L97)

查延迟时，可以分别给拍到画面、模型收到画面、下一段命令可用和机器人实际开始动这四个时刻打上时间戳。还可以单独测电机反馈。2018 年 Tan 等就给机器狗电机发了一个短指令，从发令开始计时，直到控制器读到电机的这次运动。 [Tan 等，§V-A](https://roboticsproceedings.org/rss14/p10.pdf) · [Steward 时钟说明](../../../steward.md#53-时钟模式)

#### RTC 为什么研究这段等待？

Black 等在 2025 年提出 RTC（Real-Time Chunking）。他们用的模型一次算出一串动作。在真机实验中，控制器每 **20 毫秒**就要执行一步，RTC 在显卡上算一次要 **97 毫秒**，通过局域网来回传数据还要约 **10–20 毫秒**。如果机械臂继续执行上一段动作，等新动作可用时，大约已过去六个控制周期。 [RTC，§2、§4.2](https://arxiv.org/html/2506.07339#S4.SS2)

论文图 2 画了一个绕障碍的例子。上一段动作打算从障碍上方绕，手已经朝那边走了。下一段根据稍早的画面，选了从下方绕。如果算完就切过去，手会突然转向。如果每次都停住等它算，原来连贯的动作又会被打断。RTC 让模型提前开始算，把等待期间肯定会执行的几步沿用下来，再根据新画面补出后面的动作。 [RTC，图 2–3](https://arxiv.org/html/2506.07339#S2) · [作者的动画演示](https://www.pi.website/research/real_time_chunking)

真机实验还在原有耗时上**额外加了 100 或 200 毫秒**。两种把新旧动作取平均的对照方法都因抖动触发了保护停机。对 Steward 而言，如果仿真在这段等待里停住世界，手就一直停在拍照时的位置，测试也就漏掉了“新动作能不能接上正在走的手”这个问题。 [RTC，§4.2、图 6](https://arxiv.org/html/2506.07339#S4.SS2) · [Steward 时钟实现](../../../steward/src/steward/world/sim.py#L874)

### 同样发出“往前走”，车和手真的走得一样吗？

在 Steward 的 `agilex-usd` 仿真里，底盘接收 `[x, y, yaw]`，也就是平面上的位置和朝向。仿真把这三个值直接交给控制车身的执行器，轮子的关节是固定的。真机靠轮子推着车走。遇到地面较滑、载荷变化或横着挪动时，车可能停偏、停过头，或者车头转了一点。手伸出去时，离杯子的距离也就变了。 [Steward 本体说明](../../../steward/README.md) · [仿真命令实现](../../../steward/src/steward/world/sim.py#L999)

命令的意思也要核对。“向前 5 厘米”可以指沿车头方向，相对当前位置移 5 厘米，也可以先换算成地图上的目标点。另一些接口收的是速度，还要说明保持多久。即使两边都收位置目标，真机固件也可能限制速度和电流，或者在电机反转时出现一小段空行程。结果是手启动晚了、带东西时没到位，或者一下冲过了目标。 [现实差距综述，§3.3–3.4](https://arxiv.org/html/2510.20808) · [动作接口综述，§3.2](https://arxiv.org/html/2502.13187)

SIMPLER 做过一个很清楚的对照。他们把真机抓易拉罐的命令原样放进仿真重跑。直接照抄真机的位置控制参数时，模拟机械臂没跟上原来的路线，抓空了。作者用 20 条已有的真机轨迹调整仿真中追目标的力度和抑制振荡的参数。同一串命令再跑，模拟机械臂就抓到了。 [SIMPLER，§4.1](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf)

### 机器人看见的是同一个杯子吗？

Steward 的 Phase 0 可以直接拿到仿真给出的物体类别和大致位置。Phase 1 要自己从彩色和深度图像中找物体，但仍可拿到仿真画好的实例轮廓。换成 `phase1-sam`，轮廓由分割模型从仿真图像里找。这三种设置对机器人提出的要求不同，所以比较结果时要写清用了哪一种。 [Steward 感知阶段](../../../steward/src/steward/phases.py)

**先看彩色照片。** SIMPLER 的图 4 把真实背景放回渲染图里，能直接对照桌面、机械臂和手里物体各自看起来差多少。作者还用两种 RT-1 策略做了一组只改桌面的实验。在真机上，换成没见过的纯色桌面，平均成功率下降约 4 个百分点，换成没见过的花纹，下降约 25 个百分点。仿真里分别下降约 2 和 24 个百分点。这两种策略对桌面花纹尤其敏感。 [SIMPLER，图 4](https://arxiv.org/html/2405.05941#S4.SS2) · [图 7 和对照结果](https://arxiv.org/html/2405.05941#S6.SS3)

**再看深度图。** ClearGrasp 把 3–5 件透明物体放在真桌上。平行夹爪用原始深度图抓取，50 次中成功率是 **12%**。用算法补回透明表面的深度，另测 50 次，成功率是 **72%**。两组都用真机。这个实验能看出，彩色照片里有杯子，和能量出夹爪该伸多远，是两个问题。 [ClearGrasp，§IV](https://arxiv.org/html/1910.02550v2#S4)

**最后查相机和手的位置能不能对上。** 让机器人停住，用桌上几个已知位置的标记点核对。如果标记在图里都找对了，换算到机械臂坐标后却总朝一侧偏，先查镜头参数和安装角度。如果车停着能对准、动起来才偏，再核对照片和里程计的时间戳。 [相机到机器人坐标的标定](https://research.nvidia.com/publication/2020-05_camera-robot-pose-estimation-single-image) · [REALM](https://openreview.net/pdf/11109f4d8382792d440b466b6f59384a5c79a7e7.pdf) · [Steward 定位实验](../../../steward/docs/localization/README.zh.md)

### 手伸得进去吗？抓住后能沿哪条路动？

拿带把的杯子，先看手指能不能从杯把和墙之间穿过去。往杯里放勺子，还要看仿真有没有把杯子内部留空。开抽屉则要看抓住把手后往哪儿拉。手指伸得进去，拉的方向偏离导轨，抽屉照样会卡住。 [Steward 杯子模型](../../../steward/src/steward/assets/generators.py#L195) · [RialTo 摆放实验](https://arxiv.org/html/2403.03949v3#S4.SS1) · [Sim2Real² 开合实验](https://ttimelord.github.io/Sim2Real2-site/)

### 物体受力后怎么动？

#### 同一只杯子，为什么装了水就拿不稳？

先看手做的是哪个动作。**把杯子竖直拎起来，要托住杯子和水的总重量。** 在同一张桌上，空杯和满杯受到的重力加速度几乎一样。加水增加了质量，重量也随之增加。Steward 的普通杯模型默认质量为 250 克。用它练好的夹力够不够拿满杯，还得知道真杯连水有多重、指垫有多滑。 [Steward 杯子定义](../../../steward/src/steward/assets/generators.py#L195) · [动力学综述，§3.1](https://arxiv.org/html/2510.20808#S3.SS1)

**再看重力方向和支撑面。** 仿真把桌子设成水平，真桌却有点斜，一支圆笔就可能在真桌上往低处滚。要对齐的是桌面相对竖直方向的倾角。 把一块东西托在掌心，慢慢把手翻成竖直，重力仍朝地面，手指却要从侧面夹住它。AnyRotate 就让机器人在不同的手掌朝向下转动物体，研究手指能否凭触觉发现物体开始失稳。 [AnyRotate 真机实验](https://proceedings.mlr.press/v270/yang25c.html)

**同样重的东西也会有不同表现。** 把同一块配重从盒子中央移到一端，仍从盒子中央夹起，盒子更容易朝那一端歪，这和重心有关。如果把两块相同配重对称移到长杆两头，重心还在正中，但绕正中转动时更难启动和刹住，这和转动惯量有关。两种现象可以分开测。 [Aljalbout 等，§3.1.2](https://arxiv.org/html/2510.20808#S3.SS1.SSS2) · [Qi 等，图 2](https://proceedings.mlr.press/v205/qi23a/qi23a.pdf)

#### 夹爪合上以后，杯子凭什么跟着走？

有些仿真会在闭爪符合条件时把物体附到夹爪上，物体就跟着手一起走。现实中的杯子靠两指压紧后的摩擦力留在手里。杯身有水、夹的位置偏、抬得太急，都可能让它在离开桌面后滑掉。Steward 的 XLeRobot 已用 MuJoCo 模拟指垫的接触和摩擦，因此可以在仿真里检查部分这类失败。还要用同一副夹爪、同样的杯子去真机上对照。 [Steward 本体说明](../../../steward/README.md) · [夹持采样](../../../steward/src/steward/world/sim.py#L1214)

摩擦也能用真机单独查。Peng 等训练机械臂把圆盘推到目标位置。一组在仿真训练时变化多项物理条件，包括圆盘摩擦，到了真机成功率为 **89%（28 次）**。另一组只把训练中的圆盘摩擦固定下来，真机成功率为 **48%（27 次）**。这个对照测的是推圆盘，说明在这项任务里，只练一种摩擦条件会漏掉真机上的困难。 [Peng 等，表 III](https://xbpeng.github.io/projects/SimToReal/SimToReal_2018.pdf)

接触以后还要留意物体是否会变形、会不会卡住。布料实验让机器人沿同一条路线移动双手，用相机记录布面何时碰桌，再和四种仿真器比较。即使双手位置对上了，也要看布边落在哪。装配时也会遇到类似问题，手到位了，零件却可能因为小角度偏差卡在孔口。 [Blanco-Mulero 等，布料对照实验](https://doi.org/10.1109/LRA.2024.3360814)

FORGE 的螺母装配对照中，有力反馈的成功率为 **69%**，去掉力观测后为 **40%**，每组 45 次。这个结果来自论文的 M16 螺母测试，说明在这项任务里，手上感受到的力能帮助判断是否卡住。 [FORGE，表 I](https://noseworm.github.io/forge/static/forge_paper.pdf)

### “做完了”是谁说的？

系统可能只知道命令收到了、夹爪打开了，或机械臂到达了目标。杯子有没有稳稳落在托盘里，要另外确认。仿真可以直接查看物体位置和支撑关系，真机要靠能取得的证据，例如另一台相机、人工复核或独立传感器。没看清就记为结果未确认。 [Steward 装配判定](../../../steward/docs/toy-assembly-operator-notes.md) · [现实差距综述，§3.4](https://arxiv.org/html/2510.20808)

重试也要按实际经过来算。仿真容易把杯子摆回原位。真机夹空一次，可能已经把杯子推到了桌边。想知道机器人能不能自行补救，就让它从失败后的现场继续。人工复位后重新试的结果另记。 [TRANSIC](https://arxiv.org/abs/2405.10315)

## 2. 真机失败了，怎么找原因

先摆好同一件物品，尽量匹配机器人的位置、朝向和相机视角。任务、时限、成功标准也用同一口径。然后把两边的录像和日志放在一起，从失败之前往前找。 [SIMPLER，§4–5](https://proceedings.mlr.press/v270/li25c.html)

| 最早出现的不同 | 先查什么 |
| --- | --- |
| 同一摆法，渲染图里认得出杯子，实拍照片里认不出 | 先让车和相机停住，比同一视角下的杯沿和背景。然后只换桌布或光照，看识别跟着哪项变化 |
| 两边都认出杯子，抓取点却一个在杯壁、一个在桌面 | 在彩色图里标出同一块杯壁，查看对应的深度是否缺失、是否量到了背景 |
| 都量到了杯壁，机械臂却总向同一边伸偏 | 用已知位置的标记点查相机到手的坐标换算。静止时能对上、移动时才偏，再查照片时间 |
| 两边发了同一命令，手还没碰杯子就走偏了 | 查命令的坐标和单位，再量开始动、停稳以及最终停在哪里 |
| 只有满杯往下滑，或者只有偏重的盒子会歪 | 先换成固定在杯子中央的配重，保留杯壁和指垫不变，只改重量。再用同一块配重改放到一侧，看它从哪里开始倾斜 |
| 重量和夹点相同，换了接触面才滑 | 保持动作和夹力相同，换指垫或表面材料，记录刚闭爪、起抬、转腕时有没有滑动 |
| 两边都松手，只有一边被算成成功 | 直接检查杯子最后稳不稳、放没放在目标处，再核对判分规则 |

这张表只帮我们找到**该先检查哪里**。要确认原因，先只改一项。例如让仿真在同样的计算等待期间继续走，再看抓取点是否开始过期。要单独测驱动，就让两边从相同位置重放同一串短命令，先别碰物体。最后再让它们各自看、各自决定，把整件事跑完。 [SIMPLER，§4.1](https://proceedings.mlr.press/v270/li25c.html) · [SimOpt](https://arxiv.org/abs/1810.05687)

每次试验至少记下**成功还是失败、最先在哪一步出错、是否重试或有人帮忙、总共用了多久**。先在几种典型摆法里找反复出现的问题。拿这些数据调整以后，换一批没用来调过的物体或摆法，检查是否真的改善。 [Wang 等，§3–4](https://arxiv.org/html/2606.10366) · [PolaRiS，§5.3](https://arxiv.org/html/2512.16881) · [RoboArena](https://robo-arena.github.io/)

小样本能帮我们发现明显问题。比如 20 次独立试验成功 16 次，点估计是 80%，常用的 95% 区间约 **58%–92%**。如果一一配对，还要记下有哪些是“真机过、仿真没过”，哪些相反。共用同一台设备、同一天或同一装夹的试验，算不确定性时要考虑它们共享的误差。 [SureSim](https://arxiv.org/html/2510.04354)

## 3. 仿真的结果能信到什么程度

**第一种问题是“在仿真练过，真机能不能做”。** 这要看实际硬件上完成了多少次。Sim2Real-VLA 的六项任务合计，仿真完成 **227/300（75.7%）**，真机完成 **73/120（60.8%）**，相差约 14.8 个百分点。论文用少量真实遥操作和人类视频来重建仿真任务，策略本身用仿真产生的数据训练。读“零样本”时，最好查清真实数据用在了哪里。 [Sim2Real-VLA，表 3、附录 A.3](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf)

**第二种问题是“仿真能不能帮我挑一个更好的方案”。** 仿真可能把强弱排得差不多，同时把各自的成功率估偏一截。SIMPLER 的抓罐扩展实验里，整体线性相关达到 **0.959**，其中 RT-1-X 的成功率是仿真 **56.7%**、真机 **76.0%**。单看相关性，就会漏掉这个 19.3 个百分点的差值。 [SIMPLER，表 11](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf)

**第三种问题是“既然仿真能排对，对换一批策略或任务还成立吗”。** 2026 年 Wang 等用 1,115 次真机试验比较了五种 VLA。VLA 是根据图像和文字直接产生机器人动作的模型。换了策略和测试条件后，SIMPLER 的跨类别平均相关是 **0.402**，同一研究里的 REALM 是 **0.785**。所以，某个仿真环境的预测能力要连同测试过的机器人、任务、模型和变化条件一起引用。 [Wang 等，§4、表 2](https://arxiv.org/html/2606.10366)

报告结果时，写清同一任务的**成功率差多少、哪个方法排在前面、换光照或摆法后掉了多少**。论文常用 Pearson 看分数是否一起升降，用 Spearman 或 Kendall 看排序，用 MMRV 衡量错排涉及多大的真机分差。看这些指标时，保留原始成功次数和分母。 [SIMPLER，§5](https://proceedings.mlr.press/v270/li25c.html) · [Wang 等，§3](https://arxiv.org/html/2606.10366)

### 一些值得对照看的实验

- **同一个仿真，画面怎么布置也会影响结果。** SIMPLER 在原论文的三组任务、六个策略版本中，尽量贴近真机画面时平均相关是 **0.924**，在几种不同外观下取平均时是 **0.778**。单看抽屉任务，两种做法分别是 **0.942** 和 **0.486**。 [SIMPLER，表 1](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf)
- **导航。** Habitat 曾允许机器人贴着墙滑过去。在同一实验室比较九个模型时，调整仿真设置后，仿真与真机成功率的相关从 **0.18** 提到 **0.844**。另一项找物体研究里，直接从图像学导航的方案从仿真 **77%** 降到真机 **23%**，使用识别和地图模块的方案在六个真实家庭达到 **90%**。后者的仿真与真机场景来自不同集合。 [Habitat 对照](https://arxiv.org/abs/1912.06321) · [ObjectGoal 真机实验](https://arxiv.org/abs/2212.00922)
- **电机与接触。** Tan 等为 Minitaur 加入电机响应与实测延迟后，训练出的步态能在真机跑起来。论文中的一次跃跑，仿真 **1.34 m/s**、真机 **1.18 m/s**。Acosta 等的方块碰撞与 Cassie 落地实验，则发现整体运动对得上时，短暂的接触过程仍有差别。 [Minitaur](https://roboticsproceedings.org/rss14/p10.html) · [落地与冲击](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf)
- **装配。** IndustReal 在 Franka 机械臂上测插销、齿轮等任务，论文概述的 **600 次**真机试验中，各项设置的成功率为 **83%–99%**，端到端结果另列。这个范围适用于论文的工件、装夹、视觉与控制设置。 [IndustReal](https://arxiv.org/abs/2305.17110) · [实验章](https://openreview.net/pdf/cccfecee06184a651debc5cf94f1fd587ce71317.pdf)
- **装配以外的驱动误差。** 一项 2026 年预印本比较七自由度机械臂走 8 字。调整低层驱动后，真机末端相对仿真轨迹的偏差从 **37 ± 35 mm** 降到 **1.3 ± 0.9 mm**，每种设置 5 次。这个实验测的是手在空中能否走对，触物或插入还要另测。 [执行器响应整形，表 1](https://arxiv.org/html/2607.02205)
- **软物体。** Zhang 等对绳索穿绕同时改了颜色和物理参数。完整方案的仿真与真机相关是 **0.901**，其 Isaac Lab 对照是 **0.237**。去掉物理拟合降到 **0.832**，去掉颜色对齐降到 **0.714**。两项都影响结果。每个模型版本做了 16–27 次评估。 [软体交互评测，表 I](https://arxiv.org/html/2511.04665)
- **新场景。** REALM 在七个任务和五种变化下做了近 **800 对**仿真与真机试验。PolaRiS 在六个 DROID 场景得到平均相关 **0.90**，最低场景 **0.81**。后者的模型用独立场景里的仿真数据做过少量微调。该研究里的 LIBERO-90 分数大多挤在 **90%–95%**，很难区分真机表现。 [REALM，§IV](https://openreview.net/pdf/11109f4d8382792d440b466b6f59384a5c79a7e7.pdf) · [PolaRiS，§5](https://arxiv.org/html/2512.16881)
- **比较的单位。** RoboTwin-Phys 在仿真中改变 13 项属性，用来找模型对摩擦、质量等条件的弱点。RoboColiseum 的 **0.9686** 是 22 对机器人与任务配置的分数相关。拼写相近的 RoboColosseum 则做跨场地真机盲测，并用部分完成度区分完全成功率同为零的方案。 [RoboTwin-Phys](https://arxiv.org/html/2609.26292) · [RoboColiseum](https://arxiv.org/html/2611.27042) · [RoboColosseum](https://arxiv.org/abs/2611.02497)

## 4. 找到原因后，怎么改

- **命令一样，手走得不一样。** 先量真机怎样启动、跟踪、转向和停下，再调仿真。这个过程叫系统辨识。调完后用没见过的速度、方向和负载复核。PACE 从电机、悬空整机一路测到地面运动，提供了现成的实验例子。 [BayesSim](https://arxiv.org/abs/1906.01728) · [DROPO](https://www.sciencedirect.com/science/article/pii/S0921889023000714) · [PACE](https://arxiv.org/abs/2509.06342) · [实测数据](https://www.research-collection.ethz.ch/items/ea53e17a-76eb-460f-81ba-6e65f7078539)
- **机器人只在少数摆法或环境里会做。** 在仿真里变一变灯光、相机位置、物体摆法、摩擦和负载，这叫域随机化。范围尽量来自实测。如果物体闭爪后始终跟着手走，怎么改摩擦也测不出夹不紧会掉的问题。先让仿真里有可能掉，再决定要模拟多滑。 [视觉随机化](https://arxiv.org/abs/1703.06907) · [动力学随机化](https://arxiv.org/abs/1710.06537) · [用真机更新模拟范围](https://arxiv.org/abs/1810.05687)
- **画面或位置差很多。** 用真机扫描和实拍来重建同一个工作台，对齐相机位置和遮挡，再分别核对碰撞几何。画面看起来像，可动物体的重量、摩擦、关节和软硬程度还是要另查。 [PolaRiS](https://arxiv.org/html/2512.16881) · [软体交互评测](https://arxiv.org/html/2511.04665)
- **模型想得慢，动作需要及时纠正。** 高层可以决定“拿哪个杯子”，近处怎么避开杯沿、碰到了怎么收力，则留给能快速拿到相机、关节或力反馈的控制器。模型边算边执行时，还要检查新动作是否按预计执行时刻生成。 [RTC](https://www.pi.website/research/real_time_chunking) · [VLASH](https://arxiv.org/abs/2512.01031) · [RMA](https://arxiv.org/abs/2107.04034)
- **只差最后一点，仿真很难复现。** 用仿真学会大部分动作，再用少量真机纠正学习怎么对准、插入或从失败中恢复。比较方法时，控制真机数据用量，让同样多的实机数据参与对照。MimicGen 的大量合成示范说明仿真能扩充布局和物体覆盖，最后的接触环节仍需要真实证据。 [RialTo](https://arxiv.org/abs/2403.03949) · [TRANSIC](https://arxiv.org/abs/2405.10315) · [SPARR](https://arxiv.org/abs/2602.23253) · [MimicGen](https://proceedings.mlr.press/v229/mandlekar23a.html)

如果有大量仿真、真机时间又有限，可以用少量同条件的真机试验校正仿真偏差。SureSim 在所测操作任务中，为获得相近宽度的成功率区间，少用了约 **20%–25%** 的真机试验。它也给出了仿真和真机关系太弱、合用得不到好处的例子。 [SureSim，§3–6](https://arxiv.org/html/2510.04354)

## 5. Steward 可以先做哪两个实验

**先测靠台。** 找一段能在仿真和真机里对齐的短路线，直走、转向，再停到桌边。在没有碰桌子的前提下，给两边可比的命令，量出起步慢多少、横向偏多少、最后离桌沿多远、车头偏了几度。先固定观测和时间安排，看看底盘本身的运动有没有差异。 [Steward 本体说明](../../../steward/README.md) · [SIMPLER，§4.1](https://proceedings.mlr.press/v270/li25c.html)

再把同样的感知延迟放进两组仿真。一组在等待时停住世界，一组让世界继续走，其他设置相同。记录等待期间仿真实际走了多久，以及用这帧数据发出的动作是否停偏。如果底盘响应和时间都各有影响，再把两项合起来测。 [Steward 时钟代码](../../../steward/src/steward/world/sim.py#L874) · [RTC 延迟实验](https://arxiv.org/html/2506.07339)

Steward 已有一组绕房仿真可参考。在约 15.8 米的路线里，给里程计加上人为设置的漂移后，三次试验的整段轨迹位置误差（RMSE）都约 **10.1 厘米**。把仿真图像识别出的信息用来修正位置后，误差降到 **1.1–3.0 厘米**。但最长的一段时间里，连续 **12–15 秒模拟时间**没有接受到有效校正。因此，靠台时还要看最后一次可信校正是什么时候。 [定位说明](../../../steward/docs/localization/README.zh.md) · [绕房数据](../../../steward/docs/localization/results/segmented-room-loop-20261117/summary.json)

**再测拿杯子并放回托盘。** 选一台能读取实际关节和夹爪反馈的真机，用同样的摆法在仿真里重跑。可以先对着静止的杯子换纯色和花纹桌布，只看识别是否变化。再固定视角、抓点和指垫，用同一只带盖杯，在中央固定不同重量的配重，看看从多重开始滑。想测水晃动的影响，再比较总质量相同的固定配重和半杯水。逐步记下有没有碰到、有没有夹住、抬起后掉没掉、放下后稳不稳。先用固定脚本找问题，再让同一套自主策略重做。 [Steward 抓放说明](../../../steward/README.md) · [已有对照协议](../../../steward/docs/localization/results/motion-control-matrix-20261117/protocol.json)

首轮每个主要条件可先做 **10–20 对**，用来筛出重复出现的失败。现有日志里的“预估可行”“命令执行了”“观察到完成”可以作为线索。终点另看杯子是否真的放稳。抓放和靠台能复测后，再扩到插入装配和失败后续跑。 [Steward 设计](../../../steward.md) · [装配判定](../../../steward/docs/toy-assembly-operator-notes.md) · [SureSim](https://arxiv.org/html/2510.04354)

如果还想测 **Agent 能带走什么经验**，可以给两个版本同样的真机调试预算，一个能读仿真里总结的技能说明，一个从头尝试。ASPIRE 用这种思路把 Franka 仿真经验带到双臂 YAM。各 20 次真机评估中，放碗同为 **20/20**，拿罐从 **13/20** 到 **19/20**，抽屉从 **0/20** 到 **11/20**，无技能的抽屉组耗尽了调试预算。这个实验测的是能不能借仿真经验更快适配。 [ASPIRE，§3.6、表 1](https://arxiv.org/html/2607.00272v2)

## 6. 还有哪些问题值得测

- **夹爪滑了，机器人自己能不能发现？** 在同一抓取动作里，分别给它图像、关节和电流、腕部力或触觉，比较哪一种能最早发现滑动或卡住。 [FORGE](https://arxiv.org/abs/2408.04587) · [Acosta 等](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf)
- **同样的采集预算，仿真和真机数据各用多少？** OASIS 用每组共 50 条轨迹做对照，混合数据在其测试中最好。给同一动作换光照能变出更多画面，物体受力后怎么动还取决于原来的轨迹。 [OASIS，§4.2–4.3、§6](https://arxiv.org/html/2606.08548v1)
- **仿真能提前告诉我们真机最容易在哪一步失败吗？** 可以比一比换摆法、遮挡或改摩擦后，两边是否都在同一步失败。LocoManiLab 中，分域训练的三个方法平均名次一样，但单看搬杯子，第二、三名换了位置。每方法每任务测 20 次仿真、10 次硬件。 [Wang 等](https://arxiv.org/html/2606.10366) · [LocoManiLab，表 6](https://arxiv.org/html/2610.30876v2)
- **用视频预测代替仿真，预测的物体还讲物理吗？** 可以给同一场景两种稍有不同的抓取动作，看预测里哪次会滑、遮挡后杯子还在不在、推一下之后有没有合理位移。PolaRiS 在测试的 Ctrl-World 中观察到物体互动时产生错误画面，影响了策略排序。 [PolaRiS，§5.2](https://arxiv.org/html/2512.16881)
- **“测了很多次没出事”有多大说服力？** 100 次独立、同条件的试验都没观察到某种失败，按单侧 95% 的二项区间，其发生率上限仍约为 **3%**。报告应写明试了哪些设备、哪几天、哪些地面或物体。 [SureSim](https://arxiv.org/html/2510.04354)

## 7. 四篇综述和五篇优先读的论文

### 四篇综述

- **The Reality Gap in Robotics: Challenges, Solutions, and Best Practices**（Aljalbout 等，*Annual Review of Control, Robotics, and Autonomous Systems*，2026）。如果只读一篇综述，直接看**第 3 节和图 2**。§3.1 讲质量、摩擦、回弹和计算物理时的近似。§3.2 讲彩色图、深度图、传感器噪声和简化的碰撞形状。§3.3–3.4 讲电机、固件、控制周期、通信和保护停机。§5 讲怎么比较仿真和真机。 [期刊全文](https://doi.org/10.1146/annurev-control-031924-100130) · [PDF](https://arxiv.org/pdf/2510.20808)
- **Robot Learning From Randomized Simulations: A Review**（Muratore 等，2022）。想知道仿真该调哪些参数，读 §3.2–3.4 和 §4.6。想知道训练时怎么改变摩擦和质量，读 §5。 [全文](https://doi.org/10.3389/frobt.2022.799893) · [PDF](https://www.frontiersin.org/journals/robotics-and-ai/articles/10.3389/frobt.2022.799893/pdf)
- **A Survey of Sim-to-Real Methods in RL: Progress, Prospects and Challenges with Foundation Models**（Da 等，2025 预印本）。先看 §3.2。它把命令的数值尺度、动作延迟、执行结果的不确定性分开讲。 [全文](https://arxiv.org/html/2502.13187) · [PDF](https://arxiv.org/pdf/2502.13187)
- **Data Pyramid for Embodied Manipulation: A Survey**（Ye 等，2026 预印本）。§5.6 讲仿真数据和真机数据有什么区别。§7.2.2 讲不同机器怎样表示动作，§8.2 讲怎样收集失败和恢复的数据。 [全文](https://arxiv.org/html/2607.24744) · [PDF](https://arxiv.org/pdf/2607.24744)

### 优先读的五篇实验论文

1. **SIMPLER — Evaluating Real-World Robot Manipulation Policies in Simulation**（Li 等，CoRL 论文集，2025）。先看 §4–5、表 1 和表 11。看作者怎么把同一个抓取放到两边重跑，又怎么发现排序和成功率是两回事。 [论文页](https://proceedings.mlr.press/v270/li25c.html) · [PDF](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf)
2. **Sim-to-Real: Learning Agile Locomotion for Quadruped Robots**（Tan 等，RSS 2018）。看 §V-A、§VI-A 和图 6。重点是作者如何量电机和反馈延迟，再用对照看哪项改动让机器狗跑起来。 [论文页](https://roboticsproceedings.org/rss14/p10.html) · [PDF](https://roboticsproceedings.org/rss14/p10.pdf)
3. **IndustReal — Transferring Contact-Rich Assembly Tasks from Simulation to Reality**（Tang 等，RSS 2023）。看 §V–VI。特别适合对照抓起零件、对准和插入分别怎么判断成功。 [论文页](https://roboticsproceedings.org/rss19/p039.html) · [PDF](https://arxiv.org/pdf/2305.17110)
4. **A Practical Recipe Towards Improving Sim-and-Real Correlation for VLA Evaluation**（Wang 等，2026 预印本）。看 §4、表 2 和表 4，和 SIMPLER 对读。问题是换了模型、摆法和指令之后，仿真还能不能找出真机的强弱和弱点。 [全文](https://arxiv.org/html/2606.10366) · [PDF](https://arxiv.org/pdf/2606.10366)
5. **ASPIRE — Agentic /Skills Discovery for Robotics**（Lu 等，2026 预印本）。看 §3.6 和表 1。适合 Steward，因为它直接测在仿真里总结的经验能不能帮助另一个机器人少花时间调试。 [全文 v2](https://arxiv.org/html/2607.00272v2) · [PDF v2](https://arxiv.org/pdf/2607.00272v2)

## 8. 其余论文索引

### 想看仿真能不能预测真机

- **Sim2Real Predictivity: Does Evaluation in Simulation Predict Real-World Performance?** 仿真允许机器人贴墙滑行，改掉这条规则后，模型排名为什么更接近真机？ [PDF](https://arxiv.org/pdf/1912.06321)
- **Navigating to Objects in the Real World.** 同样要在家里找东西，直接从画面学走路和先识别再建地图，哪种更适合真机？ [PDF](https://arxiv.org/pdf/2212.00922)
- **REALM: A Real-to-Sim Validated Benchmark for Generalization in Robotic Manipulation.** 怎么在两边分别改变光照、指令或物体，并判断机器人是否同样容易出错？ [项目页](https://martin-sedlacek.com/realm/) · [PDF](https://arxiv.org/pdf/2512.19562)
- **PolaRiS: Scalable Real-to-Sim Evaluations for Generalist Robot Policies.** 扫描真实工作台重建仿真后，能不能预测新场景里的策略排名？ [PDF](https://arxiv.org/pdf/2512.16881)
- **Reliable and Scalable Robot Policy Evaluation with Imperfect Simulators（SureSim）.** 怎样用少量真机结果校正大量仿真结果，还能说清成功率估计有多准？ [PDF](https://arxiv.org/pdf/2510.04354)
- **Real-to-Sim Robot Policy Evaluation with Gaussian Splatting Simulation of Soft-Body Interactions.** 绳子绕不过去，是仿真颜色不对，还是绳子的物理参数不对？ [PDF](https://arxiv.org/pdf/2511.04665)
- **RoboTwin-Phys: Do WAMs and VLAs Understand the Physical World?** 在仿真里把同一个物体变重、变滑或改关节阻尼，哪些模型会明显变差？ [PDF](https://arxiv.org/pdf/2609.26292)
- **RoboColiseum: Co-evolution of Simulation, Evaluation, and Models.** 一组机器人和任务配置在模拟里容易还是难，排序能在真机上对得上吗？ [PDF](https://arxiv.org/pdf/2611.27042)
- **RoboArena: Distributed Real-World Evaluation of Generalist Robot Policies.** 不同实验室怎么在真机上做可比较的盲测？ [PDF](https://arxiv.org/pdf/2506.18123)
- **RoboColosseum: Evaluating Physical Intelligence at Scale In-The-Wild.** 如果几种方案都没完成任务，怎样比较它们各自做到了哪一步？ [PDF](https://arxiv.org/pdf/2611.02497)

### 想看机器人为什么动得不一样

- **In-Hand Object Rotation via Rapid Motor Adaptation**（Qi 等）。图 1 给出真机拿过的物体及其质量，图 2 说明训练时怎样分别改变大小、质量、重心和摩擦。 [论文](https://proceedings.mlr.press/v205/qi23a/qi23a.pdf)
- **AnyRotate**（Yang 等）。手掌翻向不同方向后，怎样用指尖触觉发现物体拿不稳？ [论文](https://proceedings.mlr.press/v270/yang25c.html)
- **Unfolding the Literature: A Review of Robotic Cloth Manipulation**（Longhini 等，2025 综述）。同一个折布动作，换一块布为什么就难了？可配合 Blanco-Mulero 等用真布和四种仿真器做的对照来读。 [综述](https://doi.org/10.1146/annurev-control-022723-033252) · [对照实验](https://doi.org/10.1109/LRA.2024.3360814)
- **To Stir or Not to Stir**（Lopez-Guevara 等）。作者让真机搅拌水、甘油和凝胶，用观察到的流动估计模拟参数，再选择倾倒动作。 [论文](https://arxiv.org/abs/1904.02431)
- **Sim2Real²**（Ma 等）。抽屉或柜门沿哪边动，可以先轻轻动一下，再用前后两帧估计。论文测试了开合抽屉、开合笔记本电脑和转动水龙头。 [论文与演示](https://ttimelord.github.io/Sim2Real2-site/)

- **Validating Robotics Simulators on Real-World Impacts.** 方块撞桌、机器人落地时，仿真能还原多少实际的接触过程？ [PDF](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf)
- **FORGE: Force-Guided Exploration for Robust Contact-Rich Manipulation under Uncertainty.** 零件位置没看准时，腕部的力信号能不能帮助机器人把螺母装上？ [PDF](https://noseworm.github.io/forge/static/forge_paper.pdf)
- **Berkeley Humanoid: A Research Platform for Learning-based Control.** 人形机器人接到前进或横移命令后，仿真与真机分别能跟到什么程度？ [PDF](https://arxiv.org/pdf/2407.21781)
- **Towards bridging the gap: Systematic sim-to-real transfer for diverse legged robots（PACE）.** 怎样从电机开始测，再测悬空的整机，最后验证地面运动？ [PDF](https://arxiv.org/pdf/2509.06342)
- **Actuator Reality Shaping for Zero-Shot Sim-to-Real Robot Learning.** 怎样改真机的底层驱动，让同一个位置命令得到更接近仿真的动作？ [PDF](https://arxiv.org/pdf/2607.02205)
- **RMA: Rapid Motor Adaptation for Legged Robots.** 机器人能不能凭最近几步的身体反馈，发现地面或负载变了？ [PDF](https://arxiv.org/pdf/2107.04034)
- **Real-Time Execution of Action Chunking Flow Policies（RTC）.** 机器人边移动边算下一段动作时，怎么接得平顺？额外增加等待会发生什么？ [PDF](https://arxiv.org/pdf/2506.07339)
- **VLASH: Real-Time VLAs via Future-State-Aware Asynchronous Inference.** 生成新动作时，如果考虑它实际开始执行时机器人会在哪，能不能减少旧画面的影响？ [PDF](https://arxiv.org/pdf/2512.01031)

### 想看仿真和真机的数据怎么用

- **Domain Randomization for Transferring Deep Neural Networks from Simulation to the Real World.** 在模拟中改变纹理和背景，训练出来的模型能不能认出实物的位置？ [PDF](https://arxiv.org/pdf/1703.06907)
- **Sim-to-Real Transfer of Robotic Control with Dynamics Randomization.** 训练时改变物理条件，再让机器人利用最近几步的信息，能不能把推物动作带到真机？ [PDF](https://arxiv.org/pdf/1710.06537)
- **Closing the Sim-to-Real Loop: Adapting Simulation Randomization with Real World Experience（SimOpt）.** 怎么用少量真机轨迹反过来改仿真里随机生成的条件？ [PDF](https://arxiv.org/pdf/1810.05687)
- **BayesSim: Adaptive Domain Randomization via Probabilistic Inference for Robotics Simulators.** 有几条真机运动轨迹时，怎样估计仿真参数的可能范围？ [PDF](https://roboticsproceedings.org/rss15/p29.pdf)
- **DROPO: Sim-to-Real Transfer with Offline Domain Randomization.** 能不能只用已经录好的真机数据，估计训练时该随机改变哪些物理参数？ [出版全文](https://www.sciencedirect.com/science/article/pii/S0921889023000714)
- **ClearGrasp: 3D Shape Estimation of Transparent Objects for Manipulation.** 深度相机看不清透明杯子时，怎样补回杯子的三维形状？ [PDF](https://arxiv.org/pdf/1910.02550)
- **Reconciling Reality through Simulation: A Real-to-Sim-to-Real Approach for Robust Manipulation（RialTo）.** 用一点真机数据在仿真里搭回现场，再训练机器人应付干扰。 [PDF](https://arxiv.org/pdf/2403.03949)
- **TRANSIC: Sim-to-Real Policy Transfer by Learning from Online Correction.** 人在真机上纠正过几次后，机器人能否学会自己补上原策略欠缺的动作？ [PDF](https://arxiv.org/pdf/2405.10315)
- **SPARR: Simulation-based Policies with Asymmetric Real-world Residuals for Assembly.** 用仿真学装配的大动作，再用真实画面把最后的小偏差纠回来。 [PDF](https://arxiv.org/pdf/2602.23253)
- **MimicGen: A Data Generation System for Scalable Robot Learning using Human Demonstrations.** 一小批人工示范能怎样扩充到更多摆法、物品和机器人？ [论文页及 PDF](https://proceedings.mlr.press/v229/mandlekar23a.html)
- **Sim2Real-VLA: Zero-Shot Generalization of Synthesized Skills to Realistic Manipulation.** 用合成数据学习分步操作，再到真机测试。附录说明真实数据如何帮助重建任务。 [PDF](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf)
- **OASIS: From Simulation Data Collection to Real-World Humanoid Loco-Manipulation.** 固定总示范数，比较全用仿真、全用真机和两边混用。 [PDF](https://arxiv.org/pdf/2606.08548v1)
- **LocoManiLab: A Unified Testbed for Data, Policies, Controllers, and Deployment in Humanoid Loco-Manipulation.** 仿真和真机各自训练，同几种训练方案的名次能保持多少？ [PDF](https://arxiv.org/pdf/2610.30876v2)
