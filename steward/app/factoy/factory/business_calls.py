"""Relay and record the business HTTP calls issued for one factory order."""

import json
import logging
from collections import deque
from threading import Lock
from time import time
from urllib.parse import quote, urlencode

from steward.net import HttpError, call


def read_calls(path):
    try:
        with path.open(encoding="utf-8") as stream:
            return [json.loads(line) for line in deque(stream, maxlen=300) if line.endswith("\n")]
    except FileNotFoundError:
        return []


class BusinessCalls:
    def __init__(self, order_id, orders, materials, world, log):
        self.order_id = order_id
        self.orders = orders
        self.materials = materials
        self.world = world
        self.log = log
        self.lock = Lock()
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
            case "PUT", ("inventory-service", "picks", _) if body.get("order_id") == self.order_id:
                return self.relay("inventory", self.materials, method, path[1:], {}, body)
            case _:
                raise HttpError(404, "找不到本单的业务接口")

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
            self.record(service, method, target, status)

    def record(self, service, method, target, status):
        epoch = time()
        try:
            sim_time = call("GET", self.world + "/wca/status", timeout=0.4).get("t")
        except (HttpError, OSError):
            sim_time = None
        try:
            with self.lock:
                self.last_id += 1
                event = {"id": self.last_id, "service": service, "method": method, "path": target,
                         "status": status, "sim_time": sim_time, "epoch": epoch}
                with self.log.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            logging.exception("Unable to record factory business call")
