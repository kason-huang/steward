"""Factory Console routes and one-turn Ego Harness dispatch."""

import json
import logging
import re
from collections import Counter
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock, Thread
from time import sleep
from urllib.parse import quote, urlencode

from steward.factory.business_calls import BusinessCalls, read_calls
from steward.factory.case_reset import CaseReset, reset_id
from steward.factory.http import serve
from steward.factory.initialization import initialize
from steward.factory.orders import ACTIVE, PENDING, REVIEW
from steward.factory.prompts import DEFAULT_HOME, prompts
from steward.factory.workspace import workspace_page, world_resource
from steward.net import Binary, HttpError, NO_CONTENT, call, fetch


class Console:
    def __init__(self, orders, materials, world, config, records, robot_home=DEFAULT_HOME):
        self.robot_home = robot_home
        self.orders = orders.rstrip("/")
        self.materials = materials.rstrip("/")
        self.world = world.rstrip("/")
        self.config = config
        self.records = records
        records.mkdir(parents=True, exist_ok=True)
        self.lock = Lock()
        self.case_reset = CaseReset(records / "case-reset.json")
        self.running = None
        self.view_configured = False

    def dispatch(self, method, path, query, body):
        try:
            return self.route(method, path, query, body)
        except OSError as exc:
            if path == ("api", "scene"):
                self.view_configured = False
            raise HttpError(503, f"服务暂时不可用：{exc}") from exc

    def route(self, method, path, query, body):
        match method, path:
            case "GET", ():
                return self.asset("console.html", "text/html")
            case "GET", ("console.js",):
                return self.asset("console.js", "text/javascript")
            case "GET", ("console.css",):
                return self.asset("console.css", "text/css")
            case "GET", ("ui.js" | "workspace.js" | "prompts.js" | "data-init.js" as name,):
                return self.asset(name, "text/javascript")
            case "GET", ("workspace.css",):
                return self.asset("workspace.css", "text/css")
            case "GET", ("workspace",):
                order_id = query.get("order", "")
                self.record_path(order_id)
                self.get_order(order_id)
                return workspace_page(order_id)
            case "GET", ("api", "orders"):
                return call("GET", self.orders + "/orders")
            case "POST", ("api", "orders"):
                with self.lock:
                    self.case_reset.ensure_available()
                    return call("POST", self.orders + "/orders", body)
            case "GET", ("api", "stock"):
                return call("GET", self.materials + "/stock?" + urlencode({"q": query.get("q", "")}))
            case "GET", ("api", "data-init", "template"):
                slots = [{key: row[key] for key in ("material_code", "name", "location_code", "quantity")}
                         for row in self.config["slots"]]
                return {"materials": slots, "orders": [{"lines": [
                    {"material_code": code, "quantity": 1}
                    for code in self.config.get("default_order", [row["material_code"] for row in slots])
                ]}]}
            case "POST", ("api", "data-init"):
                with self.lock:
                    self.case_reset.ensure_available()
                    return initialize(self.orders, self.materials, body)
            case "POST", ("api", "case-reset"):
                with self.lock:
                    return self.case_reset.execute(self, reset_id(body.get("reset_id")))
            case "GET", ("api", "orders", order_id):
                return self.detail(order_id)
            case "POST", ("api", "orders", order_id, "start"):
                return self.start(order_id)
            case "GET", ("api", "orders", order_id, "prompts", *tail) if len(tail) <= 1:
                order = self.get_order(order_id)
                if not order["session_id"] or self.record(order_id).get("session_id") != order["session_id"]:
                    if tail:
                        raise HttpError(404, "本单暂无请求")
                    return {"source": "empty", "times": []}
                return prompts(self.robot_home, order, *tail)
            case "GET", ("api", "orders", order_id, "events"):
                order = self.get_order(order_id)
                saved = self.record(order_id)
                return saved if saved.get("session_id") == order["session_id"] else {"events": []}
            case "GET", ("api", "orders", order_id, "diagnostics"):
                return self.diagnostics(order_id, query.get("activity", "0"))
            case "GET", ("api", "scene"):
                return self.scene()
            case "GET", ("console", "state"):
                state = world_resource(self.world, method, path, query, body)
                presets = {}
                if state.get("scenario") == self.config["name"]:
                    if "view" in self.config:
                        presets["factory-overview"] = self.config["view"]
                    presets.update({name: camera for name, camera in self.config.get("view_presets", {}).items()})
                return state | {"factoryViews": presets}
            case "GET", ("api", "frame", "world" | "ego" as view):
                params = {"view": view, "robot": self.config["robot"]}
                if "after" in query:
                    params["after"] = query["after"]
                status, content, headers = fetch(self.world + "/console/frame?" + urlencode(params), timeout=3)
                if status == 204:
                    return NO_CONTENT
                extra = {key: value for key, value in headers.items() if key.lower() == "x-frame-index"}
                return Binary(content, headers.get("Content-Type", "image/jpeg"), extra)
            case _:
                resource = world_resource(self.world, method, path, query, body)
                if resource is None:
                    raise HttpError(404, "找不到工厂页面或接口")
                return resource

    @staticmethod
    def asset(name, media_type):
        return Binary(Path(__file__).with_name(name).read_bytes(), media_type + "; charset=utf-8")

    def diagnostics(self, order_id, activity):
        order = self.get_order(order_id)
        chat = call("GET", self.world + "/console/chat?" + urlencode({"activity": activity}), timeout=5)
        robot = chat["agents"].get("robot", {})
        messages = []
        if order["session_id"] and order["session_id"] == robot.get("sessionId"):
            messages = self.record(order_id)["events"]
        return {"agents": {"robot": robot}, "messages": messages,
                "business_calls": read_calls(self.call_log(order_id))}

    def get_order(self, order_id):
        return call("GET", self.orders + "/orders/" + quote(order_id, safe=""))

    def picks(self, order_id):
        return call("GET", self.materials + "/picks?" + urlencode({"order_id": order_id}))

    def detail(self, order_id):
        order = self.get_order(order_id)
        if order["status"] == ACTIVE:
            with self.lock:
                if self.running is None:
                    order = self.recover(order_id)
        try:
            picks = self.picks(order_id)
        except (HttpError, OSError):
            picks = None
        if picks is not None:
            totals = Counter()
            for pick in picks:
                totals[pick["line_id"]] += pick["quantity"]
            for line in order["lines"]:
                line["confirmed_quantity"] = totals[line["line_id"]]
        return order | {"picks": picks}

    def recover(self, order_id):
        order = self.get_order(order_id)
        if order["status"] != ACTIVE:
            return order
        try:
            # An app restart can leave a Harness turn running. Wait for its confirmed idle state.
            chat = call("GET", self.world + "/console/chat", timeout=4)
        except (HttpError, OSError):
            return order
        robot = chat["agents"].get("robot")
        if robot is not None and robot.get("busy") is False:
            url = self.orders + "/orders/" + quote(order_id, safe="")
            self.review(url, "任务跟踪已中断，Ego 会话已空闲，请核对当前篮子和库存。")
            return self.get_order(order_id)
        return order

    def scene(self):
        with self.lock:
            self.case_reset.ensure_available()
            state = call("GET", self.world + "/wca/status", timeout=5)
            # WCA only sends the loaded flag when no episode is present.
            if state.get("loaded") is False:
                self.view_configured = False
                call("POST", self.world + "/wca/episode", {"action": "load", "scenario": self.config["name"]}, timeout=30)
                state = call("GET", self.world + "/wca/status", timeout=5)
            if state.get("scenario") != self.config["name"]:
                raise HttpError(409, f"Steward 正在展示其他场景，请载入 {self.config['name']}")
            if self.config["robot"] not in state.get("robots", {}):
                raise HttpError(503, "工厂场景的机器人尚未就绪")
            if not self.view_configured:
                view = call("GET", self.world + "/console/view", timeout=5)
                if not view["world"]["settings"]:
                    camera = self.config.get("view") or call("GET", self.world + "/console/state", timeout=5)["view"]
                    call("POST", self.world + "/console/view", {
                        "camera": camera, "fps": 3, "width": 480, "height": 360,
                    }, timeout=8)
                self.view_configured = True
            return {"name": state["scenario"], "ready": not state.get("paused"), "robot": self.config["robot"]}

    def start(self, order_id):
        with self.lock:
            self.case_reset.ensure_available()
            order = self.get_order(order_id)
            if order["status"] != PENDING:
                return {"claimed": False, "order": order}
            if self.running is not None:
                raise HttpError(409, "机器人正忙")
            token = token_urlsafe(24)
            self.control("reserve", order_id, token, scenario=self.config["name"], robot=self.config["robot"])
            url = self.orders + "/orders/" + quote(order_id, safe="")
            started = False
            try:
                claim = call("POST", url + "/claim")
                if claim["claimed"]:
                    self.running = order_id
                    Thread(target=self.run, args=(order_id, url, token), name="factory-order", daemon=True).start()
                    started = True
                return claim
            finally:
                if not started:
                    self.running = None
                    self.release(order_id, token)

    def control(self, action, order_id, token, **values):
        request = {"action": action, "order_id": order_id, "token": token, **values}
        for attempt in range(2):
            try:
                return call("POST", self.world + "/console/factory/order", request, timeout=6)
            except OSError:
                if attempt:
                    raise

    def release(self, order_id, token):
        try:
            self.control("release", order_id, token)
        except (HttpError, OSError):
            logging.exception("Unable to release factory operation controls")

    def record_path(self, order_id):
        if not re.fullmatch(r"O-[a-f0-9]{16}", order_id):
            raise HttpError(404, "找不到运行记录")
        return self.records / (order_id + ".json")

    def call_log(self, order_id):
        return self.record_path(order_id).with_suffix(".calls.jsonl")

    def record(self, order_id):
        try:
            return json.loads(self.record_path(order_id).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"events": []}

    def save_record(self, order_id, session, events):
        path = self.record_path(order_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"session_id": session, "events": events}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def run(self, order_id, url, token):
        bridge = None
        try:
            traffic = BusinessCalls(order_id, self.orders, self.materials, self.world, self.call_log(order_id), self.config)
            bridge = serve(traffic.dispatch, 0).start()
            accepted = self.control("run", order_id, token, message=self.prompt(order_id, bridge.url))
            cursor = int(accepted["id"]) - 1
            session = None
            while True:
                chat = self.read_transcript(cursor)
                robot = chat["agents"]["robot"]
                new_session = robot.get("sessionId")
                if session and session != new_session:
                    raise RuntimeError("Ego 会话发生变化")
                if not session and new_session:
                    call("PATCH", url + "/execution", {"session_id": new_session})
                    session = new_session
                events = [event for event in chat["messages"] if event["agent"] == "robot"]
                self.save_record(order_id, session, events)
                if not robot["busy"]:
                    break
                self.control("renew", order_id, token)
                sleep(0.8)
            if self.get_order(order_id)["status"] == ACTIVE:
                reason = next((
                    event["text"] for event in reversed(events)
                    if event["role"] == "error"
                    or (event["role"] == "system" and any(hint in event["text"] for hint in ("回合预算", "已停止")))
                ), "Ego Harness 已结束，订单结果尚未确认")
                self.review(url, reason)
        except (HttpError, OSError, RuntimeError) as exc:
            self.review(url, str(exc))
        finally:
            if bridge is not None:
                bridge.stop()
            self.release(order_id, token)
            with self.lock:
                self.running = None

    def read_transcript(self, cursor):
        endpoint = self.world + "/console/chat?" + urlencode({"since": cursor})
        for attempt in range(3):
            try:
                return call("GET", endpoint, timeout=5)
            except (HttpError, OSError):
                if attempt == 2:
                    raise
                sleep(0.8)

    def review(self, url, reason):
        try:
            call("PUT", url + "/result", {"status": REVIEW, "reason": reason})
        except (HttpError, OSError):
            logging.exception("Unable to record the unresolved factory execution")

    def prompt(self, order_id, business_url):
        slots = "\n".join(
            f"- {row['location_code']}：{row['label']}。"
            for row in self.config["slots"]
        )
        basket = self.config["basket"]["label"]
        destination = self.config["delivery"]
        if self.config["name"] == "inventory":
            slots += """
左右以机器人初始面向货架为准。货架类别为 storage-rack，料框为 storage-bin，线缆袋类别以 -cable-bag 结尾，纸盒以 carton- 开头。按库位所登记的物料取料，规格标签不作为物料编码。通道左台的橙色 box 是拣料篮，右侧蓝色 table 是 D01。看不见时转向相应台面再观察。只用 Ego 感知与技能和指定的业务工具，禁止检索本地文件或读取仿真真值。

货架有三层三列。Ego 地图中料框中心的参考高度为上层 top 约 1.65 米、中层 middle 约 1.08 米、下层 bottom 约 0.69 米。即使只看到两层，也不要重新编号。面向货架从左到右依次为 0、1、2。

拣料操作经验（按下文订单步骤使用）
（1）用 ego_state 找出目标 storage-bin，按高度和列核对库位。在 run_code 中用框的 position 和 sizeM 筛选物体中心落在该框内的同类物料，先输出框和候选的 id、位置。看不清时先换视角，禁止跨框替代。优先选同框前排、无遮挡的物料。
（2）在通道内留出机械臂展开空间，不要先贴近货架。选同框前排至多三个候选，分别预测 L、R 臂 pick，核对 plan.target 与目标一致、plan.lift 与本层相符，比较 dock、reach、pathLength。优先从货架正面停靠、留有展开空间、路径短且伸展适中的方案，避开绕到货架背面的路线。pick 自带停靠和展臂。
（3）需要调高或调低视角时，在通道内空手调整升降柱。先预测 move_lift 的 deltaM 为 0，从 plan.target 读取柱高。self.joints.lift 是手爪高度。根据目标高度小幅调整，移动后重新观察和预测。
（4）每次用 skill_run 执行动作前，先用 ego_predict 预测，只执行 feasible 和 withinRiskLimit 均为 true 的有效回执。等待超时先用 skill_status 查原任务，仍在运行时继续等待，不重复下发。抓取后核对 self.holdingByGripper 和目标位置，确认选定物料随夹爪离框才能放入篮子。若抓错或状态不明，停止抓取并按订单流程第 5 步处理。
（5）若展臂或关节到位失败且确认空手，检查停靠空间，换臂、换同框目标或退回通道调整高度再预测。不要重复相同失败动作。每件最多执行三次 pick，仍失败转人工核对。
（6）放置前确认橙篮直立、稳定在备料台上。空篮首件优先预测居中放置，后续根据篮内余量选择偏移。松手后等机械臂撤回，再用两次新的 Ego 观测确认篮子仍直立在原台面、同一物料稳定在篮内、双爪已空。place 成功、位置接近或一次观测都不足以确认入篮。
（7）发现篮子翻倒、掉下台面或物料落地时，立即停止并按订单流程第 5 步回写待人工核对，禁止补抓、登记本件或继续拣选。若看不清，最多换两个视角核对，仍不能确认也转人工。
（8）拣选前可用 capability_list 和 capability_get 查找已有经验。确认本件入篮并登记后，可用 capability_save 保存成功的通用方法。将目标和位置作为参数，校验持有结果，失败时抛出错误。

M01（top_0）与 M04（middle_0）使用同类线缆袋逐件拣选。框内 fiber-cable-bag 等价，正确库位和类别就是物料依据。Ego ID 仅供当前动作定位，无须通过 ego_inspect 证明某一袋的独立身份。候选消失或预测报告 unknown object 时，不执行旧回执。空手且未搬动料袋时，用 ego_observe 和 ego_state 刷新同框候选，选择露出边缘且夹爪周围有空隙的一件，重新预测。禁止跨框替代。若已执行抓取，先确认实际结果再决定是否重试。

以上两项每件均使用物料服务验件接口。先切换到当前清单项的「拣选」阶段，再 POST /single-bag/prepare，发送空 JSON 对象。返回 floor_min_z_m、floor_z_m（斜底的最低和最高点）及 rim_z_m（箱沿最高点）。靠前的线袋可以低于斜底最高点，以上下限、料框内的位置和抓取预测共同核对。确认候选在正确料框，且预测可行并在风险限值内时，执行最新回执；若提示支撑未知，先核对候选、进手空间和撤离方向。每次从原框抓一件，抬离箱沿后且放入篮前，POST /single-bag/lifted，发送空 JSON 对象。仅在返回 verified_quantity: 1 后放入篮内。多件、空夹或数量不明时，保持篮子原处；只有能安全放回且确认恢复现场时才重新准备和抓取，否则转人工核对。松手后按通常流程观察篮内状态，仍使用 PUT /picks/原记录ID 登记。服务会复核源框恰好少一件、篮子恰好多同一件且双爪已松手。校验失败不扣库存，不得继续抓下一件。"""
        return f"""执行工厂订单 {order_id}。下单服务 {business_url}/order-service，物料服务 {business_url}/inventory-service。
用 run_code 中的 fetch 调用给出的两个服务地址。把下文的路径拼接在完整服务地址后面，保留 /order-service 和 /inventory-service 前缀。写请求设 Content-Type: application/json。
每次检查 response.ok，非成功响应按错误处理。run_code 会保留顶层变量，请用单次块作用域或异步函数避免重复声明。机器人感知和动作只走 Ego 工具。
先 GET /orders/{order_id} 读取正式清单和交付点。本站交付点是 {destination['code']}（{destination['label']}）。
订单的交付点编码不匹配时，停止并回写待人工核对。本单使用 {basket}。
以下是库位编码对应的物理位置。请根据本次库存查询结果确定物料所在库位。
{slots}

1. PATCH 下单服务 /orders/{order_id}/execution，传 {{"stage":"查库存"}}。
   按订单中的物料编码 GET 物料服务 /stock?material_code=物料编码。用返回的物料名称（name）、库位（location_code）和可用量（available_quantity）确定本单从哪里取料，并按物料汇总全单需求与可用量。
   短缺时 PUT 下单服务 /orders/{order_id}/result，传
   {{"status":"缺货","shortages":[{{"material_code":"物料编码","missing_quantity":1}}],"picked":[]}}，结束任务。
2. 库存充足后先用 Ego 观察和查询定位篮子与料框，视线受挡时再环视或导航。按库存返回的库位寻找目标，抓取前用 Ego 观测核对实物和所查物料是否一致。无法确认时回写「待人工核对」。按 line_no 逐项拣选。进入一项时 PATCH /orders/{order_id}/execution，传 {{"stage":"拣选","line_id":"清单项ID"}}。
   先用 Ego 当前的观察或查询查看候选物，规划需要的导航与取放动作。按实际库位观察、抓取并放到本单篮子。用料框或层板的高度核对预测的抓取位置。对启用单件验件的线缆袋，按上面的箱底和箱沿数据核对。若预测可行，可执行回执中的停靠和抓取，无需另行导航。需要导航时，只执行已确认可行的预测回执。篮子的 Ego 类别沿用 box，放入时用 place 的 on 参数指定该篮。优先在篮内远离搬运抓取边的一半分开放置，给抓取篮沿留出空间。可预测不同篮内偏移点，例如 [0.05, -0.06] 和 [0.05, 0.06]，只执行无阻挡且风险在限值内的回执。
   同一清单项也必须逐件执行，禁止攒到整项拣完再集中登记。每次只从库位取一件，按以下顺序循环：
   ① 放置后立即用 Ego 核实本件来源、物料、已入本单篮子且已松手。仅 place 成功不足以确认。若不确定，只补充观测，不抓下一件；仍无法确认则按第 5 步转人工核对。
   ② 确认后立即在本次 run_code 内生成唯一 pick_id，await PUT 物料服务 /picks/该ID，传 order_id、line_id、material_code、location_code、quantity: 1。核对成功回执中的 pick_id 和本笔明细。已登记的篮内件重新摆放不重复扣减。
   ③ 回执不明时 GET /picks?order_id={order_id} 核对，重试只用原 pick_id 和原请求。仍不明确则停止并转人工核对。确认本件扣减成功后才能抓取下一件。按本项已登记数量计算剩余件数。例如需求 2 件，先确认第 1 件登记为 1/2，再抓第 2 件。
3. 当前项拣足且对应扣减全部确认后，PUT 下单服务 /orders/{order_id}/lines/清单项ID/completion，
   传 {{"picked_quantity":实拣件数}}，回写成功后再开始下一项。
4. 清单都完成后，确认篮内物料齐套，PATCH /orders/{order_id}/execution 传 {{"stage":"交付"}}。
   将整个篮子送到固定交付点。确认橙色开口篮后，保留 box 类别，用 ego_annotate 补齐 graspable、container、pourable 三个 affordance。这样 pick 会从篮沿抓取并缓慢搬运。只执行可行且在风险限值内的篮沿抓取回执。抓起后检查物料有无掉落，随后用 place 的 on 参数指向交付台。观察确认篮子已落在交付台上、两手均已松开、已拣物料随篮一同到达后，PUT /orders/{order_id}/result，
   传 {{"status":"已完成","delivery_point":"{destination['code']}","released":true}}。
5. 执行中发现实物不足时，保留已扣减的库存，回写「缺货」、已拣件数与短缺数量，保持篮子原处。
   无法确认入篮、扣减或交付时停止动作，PUT /orders/{order_id}/result，
   传 {{"status":"待人工核对","reason":"中断环节及未知事项"}}。避免重做状态未知的动作。
"""
