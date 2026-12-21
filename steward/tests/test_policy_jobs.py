"""Policy cancellation, budget enforcement and session isolation without an accelerator."""
import threading
from contextlib import nullcontext

import numpy as np
import pytest

from steward.policy import runtime as rt


class Link:
    def __init__(self):
        self.applied = []

    def proprioception(self):
        return {"episode": 4, "stamp": len(self.applied) / 20}

    def observation(self, cameras, state):
        return self.proprioception()

    def command(self, cmd):
        assert cmd["stamp"] == len(self.applied) / 20
        self.applied.append(cmd)


def runtime():
    space = rt.Space("test", (), "arm", 2, 20, "test")
    return rt.PolicyRuntime(Link(), space, [rt.Policy("test", space, "test", 4, "")], threading.Lock())


def test_batch_and_limit(monkeypatch):
    robot = runtime()
    batches = []

    def request(ws, data, cancel):
        if data["op"] == "infer":
            batches.append(len(data["observations"]))
            return dict(actions=np.ones((4, 2), dtype=np.float32))
        return {"ready": True}

    monkeypatch.setattr(rt, "request", request)
    monkeypatch.setattr(rt, "connect_policy", lambda _: nullcontext())
    with robot.lock:
        job = robot.start("go", "test", 6)
        with pytest.raises(RuntimeError):
            robot.check_idle()
    robot.worker.join(3)
    assert robot.jobs[job["job_id"]].reason == "max_steps_reached"
    assert len(robot.link.applied) == 6
    assert batches == [1, 4]


def test_stop_during_inference(monkeypatch):
    robot = runtime()
    entered = threading.Event()

    def request(ws, data, cancel):
        if data["op"] == "reset":
            return {"ready": True}
        entered.set()
        assert cancel.wait(2)
        return dict(actions=np.ones((4, 2), dtype=np.float32))

    monkeypatch.setattr(rt, "request", request)
    monkeypatch.setattr(rt, "connect_policy", lambda _: nullcontext())
    with robot.lock:
        job = robot.start("go", "test", 6)
    assert entered.wait(2)
    with robot.lock:
        robot.active.stop()
    robot.worker.join(3)
    assert robot.jobs[job["job_id"]].reason == "cancelled"
    assert not robot.link.applied
    robot.check_idle()


@pytest.mark.parametrize("error, blocked", [(rt.HttpError(409, "old episode"), False), (TimeoutError(), True)])
def test_failed_control_handover(monkeypatch, error, blocked):
    robot = runtime()

    def command(cmd):
        raise error

    def request(ws, data, cancel):
        return dict(ready=True, actions=np.ones((4, 2), dtype=np.float32))

    monkeypatch.setattr(rt, "request", request)
    monkeypatch.setattr(rt, "connect_policy", lambda _: nullcontext())
    robot.link.command = command
    with robot.lock:
        job = robot.start("go", "test", 6)
    robot.worker.join(3)
    assert robot.jobs[job["job_id"]].state == "failed"
    assert robot.unconfirmed is blocked
    if blocked:
        with pytest.raises(RuntimeError, match="unconfirmed"):
            robot.check_idle()
    else:
        robot.check_idle()


def test_preflight_rejection(monkeypatch):
    robot = runtime()
    monkeypatch.setattr(rt, "connect_policy", lambda _: nullcontext())
    monkeypatch.setattr(rt, "request", lambda *args: {"ready": False})
    with pytest.raises(RuntimeError, match="rejected"):
        robot.start("go", None, 1)
    assert not robot.jobs and robot.active is None and not robot.link.applied


def test_stop_between_steps_discards_chunk(monkeypatch):
    robot = runtime()
    first = threading.Event()
    resume = threading.Event()
    initial = robot.link.observation

    def observe(*args, **kwargs):
        if robot.link.applied:
            first.set()
            assert resume.wait(3)
        return initial(*args, **kwargs)

    monkeypatch.setattr(rt, "connect_policy", lambda _: nullcontext())
    monkeypatch.setattr(rt, "request", lambda *args: dict(ready=True, actions=np.ones((4, 2), dtype=np.float32)))
    robot.link.observation = observe
    with robot.lock:
        robot.start("go", None, 4)
    assert first.wait(3)
    with robot.lock:
        robot.active.stop()
        with pytest.raises(RuntimeError):
            robot.check_idle()
    resume.set()
    robot.worker.join(3)
    robot.check_idle()
    assert len(robot.link.applied) == 1


def test_same_dimensions_wrong_controller_rejected():
    robot = runtime()
    robot.space = rt.Space("test", (), "other_frame", 2, 20, "test")
    with pytest.raises(ValueError, match="incompatible"):
        robot.start("go", "test", 4)
    assert not robot.jobs
