from types import SimpleNamespace

import pytest

from steward.factory import order_controls
from steward.net import HttpError, call
from steward.world.server import StewardHost


def test_factory_order_locks_world_operator_requests_but_keeps_views_available(tmp_path, monkeypatch):
    now = [100.]
    robot_busy = [False]
    turns = []
    monkeypatch.setattr(order_controls, "monotonic", lambda: now[0])
    monkeypatch.setattr("steward.world.server.console_state", lambda _host: {"loaded": True})
    host = StewardHost(tmp_path)
    real_chat = host.chat

    def send(agent, message, *, node_import):
        assert node_import.endswith("capture-prompts.mjs?order=O-0123456789abcdef")
        turns.append(("run", agent, message))
        robot_busy[0] = True
        return {"accepted": True, "id": 42}

    host.chat = SimpleNamespace(
        agents={"robot": None}, unavailable_reason=lambda _: None,
        turn_status=lambda agent: (robot_busy[0], None, None),
        send=send, reset=lambda agent: turns.append(("reset", agent)),
        state=lambda *_: {"agents": {"robot": {"busy": robot_busy[0]}}, "messages": []},
    )
    host.sim = SimpleNamespace(paused=False, speed=1., time=0.)
    host.scenario = {"name": "factory-picking", "robots": ["w:cobot-1"]}
    host.wca.start()
    base = host.wca.url

    def control(action, **fields):
        return call("POST", base + "/console/factory/order", {
            "action": action,
            "order_id": "O-0123456789abcdef",
            "token": "factory-reservation-token",
            **fields,
        })

    try:
        assert control("reserve", scenario="factory-picking", robot="w:cobot-1")["reserved"]
        for route, body in (
            ("/wca/episode", {"action": "reset"}),
            ("/wca/episode", {"action": "load", "scenario": "test", "body": "cobot-magic"}),
            ("/wca/phase", {"level": "phase1"}),
            ("/wca/clock", {"action": "pause"}),
            ("/wca/clock", {"action": "resume"}),
            ("/wca/clock", {"action": "speed", "value": 0.5}),
            ("/console/chat", {"agent": "robot", "message": "another task"}),
            ("/console/chat/reset", {"agent": "robot"}),
            ("/console/chat/stop", {"agent": "robot"}),
            ("/console/alerts/ack", {}),
        ):
            with pytest.raises(HttpError) as blocked:
                call("POST", base + route, body)
            assert blocked.value.status == 409, route
        view = {"camera": {"lookat": [0, 0, 0.4], "distance": 3, "azimuth": 90, "elevation": -50},
                "fps": 5, "width": 640, "height": 480}
        call("POST", base + "/console/view", view)
        state = call("GET", base + "/console/state")
        assert state["factoryOrder"] == "O-0123456789abcdef"
        assert state["viewSettings"] == view
        assert not call("GET", base + "/console/chat")["agents"]["robot"]["busy"]

        assert control("run", message="pick order") == control("run", message="pick order")
        assert turns == [("reset", "robot"), ("run", "robot", "pick order")]
        now[0] += 60
        assert call("GET", base + "/console/state")["factoryOrder"]
        assert not control("release")["released"]
        control("renew")
        robot_busy[0] = False
        assert control("release")["released"]
        assert call("GET", base + "/console/state")["factoryOrder"] is None
        assert call("POST", base + "/wca/clock", {"action": "pause"})["paused"]
        call("POST", base + "/console/chat/reset", {"agent": "robot"})

        call("POST", base + "/wca/clock", {"action": "resume"})
        assert control("reserve", scenario="factory-picking", robot="w:cobot-1")["reserved"]
        now[0] += 60
        assert call("GET", base + "/console/state")["factoryOrder"] is None
    finally:
        host.chat = real_chat
        host.sim = None
        host.stop()
