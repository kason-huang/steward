"""Reserve the World Console's operation controls for a factory order."""

from dataclasses import dataclass
from secrets import compare_digest
from threading import Lock
from time import monotonic

from steward.net import HttpError


@dataclass
class Reservation:
    order: str
    token: str
    expires: float
    dispatch: dict | None = None


class OrderControls:
    lease_seconds = 45

    def __init__(self, host):
        self.host = host
        self.lock = Lock()
        self.reservation = None

    def _busy(self):
        return any(self.host.chat.turn_status(name)[0] for name in self.host.chat.agents)

    def _active(self):
        current = self.reservation
        if current is not None and monotonic() >= current.expires and not self._busy():
            self.reservation = None
        return self.reservation

    def active_order(self):
        with self.lock:
            current = self._active()
            return current.order if current else None

    def operator(self, handler):
        def guarded(query, body):
            with self.lock:
                if self._active():
                    raise HttpError(409, "工厂订单执行中，此操作暂不可用")
                return handler(query, body)
        return guarded

    def request(self, body):
        action, order, token = (body.get(key) for key in ("action", "order_id", "token"))
        if not isinstance(order, str) or not order or not isinstance(token, str) or not token.isascii():
            raise HttpError(400, "需要订单号和操作凭据")
        with self.lock:
            current = self._active()
            if action == "reserve":
                if current:
                    if current.order == order and compare_digest(current.token, token):
                        return {"reserved": True}
                    raise HttpError(409, "工厂订单执行中")
                sim = self.host.sim
                scenario = self.host.scenario or {}
                if (sim is None or sim.paused or scenario.get("name") != body.get("scenario")
                        or body.get("robot") not in scenario.get("robots", ())):
                    raise HttpError(409, "请先等待工厂仿真就绪")
                if self._busy():
                    raise HttpError(409, "Steward Harness 正忙")
                reason = self.host.chat.unavailable_reason("robot")
                if reason:
                    raise HttpError(503, reason)
                self.reservation = Reservation(order, token, monotonic() + self.lease_seconds)
                return {"reserved": True}
            if current is None and action == "release":
                return {"released": True}
            if current is None or current.order != order or not compare_digest(current.token, token):
                raise HttpError(409, "订单操作凭据已失效")
            if action == "release":
                if self._busy():
                    return {"released": False}
                self.reservation = None
                return {"released": True}
            if action == "run":
                message = body.get("message")
                if not isinstance(message, str) or not message.strip():
                    raise HttpError(400, "任务内容不能为空")
                if current.dispatch is None:
                    self.host.chat.reset("robot")
                    current.dispatch = self.host.chat.send("robot", message)
                current.expires = monotonic() + self.lease_seconds
                return current.dispatch
            if action == "renew":
                current.expires = monotonic() + self.lease_seconds
                return {"renewed": True}
            raise HttpError(400, "未知订单操作")
