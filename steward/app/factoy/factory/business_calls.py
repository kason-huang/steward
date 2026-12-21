"""Relay and record the business HTTP calls issued for one factory order."""

import json
import logging
from collections import deque
from threading import Lock
from time import time
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from steward.factory.single_bag import BAG_SLOTS, SingleBagPicking
from steward.net import HttpError, call


def call_purpose(service, method, target, body=None):
    """Describe the business operation using the request route and known fields."""
    url = urlsplit(target)
    path = tuple(unquote(part) for part in url.path.split("/") if part)
    body = body or {}
    match service, method, path:
        case "orders", "GET", ("orders", _):
            return "读取订单清单"
        case "orders", "PATCH", ("orders", _, "execution"):
            match body.get("stage"):
                case "查库存":
                    return "切换到查库存阶段"
                case "拣选":
                    return "切换到拣选阶段"
                case "交付":
                    return "切换到交付阶段"
            if isinstance(body.get("session_id"), str):
                return "绑定 Ego 会话"
            return "更新订单执行进度"
        case "orders", "PUT", ("orders", _, "lines", line_id, "completion"):
            return f"回写 {line_id} 拣选完成"
        case "orders", "PUT", ("orders", _, "result"):
            match body.get("status"):
                case "已完成":
                    return "回写交付完成"
                case "缺货":
                    return "回写缺货结果"
                case "待人工核对":
                    return "回写待人工核对"
            return "回写整单结果"
        case "inventory", "GET", ("stock",):
            code = parse_qs(url.query).get("material_code", [None])[0]
            return f"核对 {code} 可用库存" if code else "查询可用库存"
        case "inventory", "POST", ("single-bag", "prepare"):
            return "记录单件线缆袋取料前的源框与篮内状态"
        case "inventory", "POST", ("single-bag", "lifted"):
            return "核对单件线缆袋抬离料框"
        case "inventory", "GET", ("picks",):
            return "核对本单扣减记录"
        case "inventory", "PUT", ("picks", _):
            code, quantity = body.get("material_code"), body.get("quantity")
            if isinstance(code, str) and type(quantity) is int and quantity > 0:
                return f"确认入篮并扣减 {code} × {quantity}"
            return "确认入篮并扣减库存"
    return None


def read_calls(path):
    try:
        with path.open(encoding="utf-8") as stream:
            entries = [json.loads(line) for line in deque(stream, maxlen=300) if line.endswith("\n")]
        for entry in entries:
            if "purpose" not in entry:
                entry["purpose"] = call_purpose(entry["service"], entry["method"], entry["path"])
        return entries
    except FileNotFoundError:
        return []


class BusinessCalls:
    def __init__(self, order_id, orders, materials, world, log, config=None):
        self.order_id = order_id
        self.orders = orders
        self.materials = materials
        self.world = world
        self.log = log
        self.lock = Lock()
        self.bag_lock = Lock()
        self.single_bag = SingleBagPicking(world, config) if config and config["name"] == "inventory" else None
        saved = read_calls(log)
        self.last_id = saved[-1]["id"] if saved else 0

    def dispatch(self, method, path, query, body):
        match method, path:
            case (
                ("GET", ("order-service", "orders", order))
                | ("PATCH", ("order-service", "orders", order, "execution"))
                | ("PUT", ("order-service", "orders", order, "lines", _, "completion"))
                | ("PUT", ("order-service", "orders", order, "result"))
            ) if order == self.order_id:
                return self.relay("orders", self.orders, method, path[1:], {}, body)
            case "GET", ("inventory-service", "stock"):
                filters = {key: query[key] for key in ("material_code", "q") if key in query}
                return self.relay("inventory", self.materials, method, path[1:], filters, body)
            case "GET", ("inventory-service", "picks") if query.get("order_id") == self.order_id:
                return self.relay("inventory", self.materials, method, path[1:], {"order_id": self.order_id}, body)
            case "POST", ("inventory-service", "single-bag", ("prepare" | "lifted") as action) if self.single_bag:
                status = 500
                try:
                    with self.bag_lock:
                        result = self.verify_bag(action)
                    status = 200
                    return result
                except HttpError as exc:
                    status = exc.status
                    raise
                finally:
                    target = "/single-bag/" + action
                    self.record("inventory", method, target, status, call_purpose("inventory", method, target))
            case "PUT", ("inventory-service", "picks", pick_id) if body.get("order_id") == self.order_id:
                if self.single_bag and (body.get("material_code") in BAG_SLOTS
                                        or body.get("location_code") in BAG_SLOTS.values()):
                    with self.bag_lock:
                        self.single_bag.authorize(pick_id, body)
                        response = self.relay("inventory", self.materials, method, path[1:], {}, body)
                        self.single_bag.confirm(pick_id)
                        return response
                return self.relay("inventory", self.materials, method, path[1:], {}, body)
            case _:
                raise HttpError(404, "找不到本单的业务接口")

    def verify_bag(self, action):
        order = call("GET", self.orders + "/orders/" + quote(self.order_id, safe=""))
        line_id = order["current_line_id"]
        line = next((line for line in order["lines"] if line["line_id"] == line_id), None)
        slot = BAG_SLOTS.get(line["material_code"]) if line else None
        if order["status"] != "处理中" or order["stage"] != "拣选" or not slot:
            raise HttpError(409, "当前清单项未启用单件线缆袋拣选")
        if action == "prepare":
            return self.single_bag.prepare(slot, line_id)
        return self.single_bag.lifted(line_id)

    def relay(self, service, base, method, path, filters, body):
        target = "/" + "/".join(quote(part, safe="") for part in path)
        if filters:
            target += "?" + urlencode(filters)
        status = 500
        try:
            response = call(method, base + target, body if method != "GET" else None)
            status = 200
            return response
        except HttpError as exc:
            status = exc.status
            raise
        except OSError as exc:
            status = 503
            raise HttpError(status, "业务服务暂时不可用") from exc
        finally:
            self.record(service, method, target, status, call_purpose(service, method, target, body))

    def record(self, service, method, target, status, purpose):
        epoch = time()
        try:
            sim_time = call("GET", self.world + "/wca/status", timeout=2.0).get("t")
        except (HttpError, OSError):
            sim_time = None
        try:
            with self.lock:
                self.last_id += 1
                event = {"id": self.last_id, "service": service, "method": method, "path": target,
                         "status": status, "purpose": purpose, "sim_time": sim_time, "epoch": epoch}
                with self.log.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            logging.exception("Unable to record factory business call")
