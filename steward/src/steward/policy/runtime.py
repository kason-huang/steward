"""Optional policy jobs for an Ego runtime with an exclusive motion worker."""
import base64
import io
import os
import threading
import time
import uuid
from contextlib import ExitStack
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from steward.net import HttpError


@dataclass(frozen=True)
class Space:
    body: str
    cameras: tuple[str, ...]
    action: str
    dimensions: int
    hz: int
    state: str


@dataclass(frozen=True)
class Policy:
    name: str
    space: Space
    description: str
    steps: int
    url: str


def connect_policy(policy):
    from websockets.sync.client import connect
    from .wire import MAX_MESSAGE
    return connect(policy.url, compression=None, proxy=None, max_size=MAX_MESSAGE,
                   open_timeout=3, close_timeout=0.2)


class Cancelled(Exception):
    """Stop waiting without waiting for the accelerator."""


def request(ws, message, cancel=None):
    from .wire import pack, unpack
    ws.send(pack(message))
    timeout = float(os.getenv("STEWARD_POLICY_TIMEOUT", "60")) if message["op"] == "infer" else 3
    if not np.isfinite(timeout) or timeout <= 0:
        raise ValueError("Expected a positive finite policy timeout")
    deadline = time.monotonic() + timeout
    while cancel is None or not cancel.is_set():
        if time.monotonic() >= deadline:
            raise TimeoutError("Policy server timeout")
        try:
            raw = ws.recv(timeout=0.1)
        except TimeoutError:
            continue
        reply = unpack(raw)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        for key in ("session_id", "request_id"):
            if key in message and reply.get(key) != message[key]:
                raise ValueError("Unexpected policy response")
        return reply
    raise Cancelled()


def panorama(obs, space):
    return Image.fromarray(np.concatenate([obs["images"][c] for c in space.cameras], axis=1))


@dataclass
class Job:
    spec: Policy
    instruction: str
    limit: int
    episode: int
    stamp: float
    id: str = field(default_factory=lambda: "policy-" + uuid.uuid4().hex)
    cancel: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    start: float = field(default_factory=time.monotonic)
    end: float | None = None
    steps: int = 0
    calls: int = 0
    state: str = "running"
    reason: str | None = None

    def status(self):
        return dict(job_id=self.id, episode=self.episode, policy=self.spec.name, instruction=self.instruction,
                    state=self.state, reason=self.reason, executed_steps=self.steps, max_steps=self.limit,
                    inference_count=self.calls, elapsed_wall_s=(self.end or time.monotonic()) - self.start,
                    elapsed_sim_s=self.steps / self.spec.space.hz)

    def stop(self):
        if not self.done.is_set():
            self.cancel.set()
            self.state = "stopping"


class PolicyRuntime:
    """Caller holds the Ego motion lock during start, cancellation and handover."""

    def __init__(self, link, space, specs, lock, *, default=None):
        self.link, self.space, self.lock = link, space, lock
        self.specs = {s.name: s for s in specs}
        self.default = default if default is not None else specs[0].name
        self.jobs = {}
        self.active = None
        self.unconfirmed = False
        self.worker = None

    def check_idle(self):
        if self.active or self.unconfirmed:
            raise RuntimeError("Policy motion is active or stop is unconfirmed")

    def list(self):
        rows = []
        for spec in self.specs.values():
            reason = None
            try:
                if spec.space != self.space:
                    raise ValueError("Incompatible robot space")
                with connect_policy(spec) as ws:
                    info = request(ws, {"op": "info"})
                    if info.get("policy") != spec.name or not info.get("ready"):
                        raise ValueError("Policy server mismatch")
            except Exception as exc:
                reason = str(exc)
            rows.append(dict(policy=spec.name, description=spec.description, embodiment=spec.space.body,
                             available=reason is None, reason=reason))
        return dict(default=self.default, policies=rows)

    def start(self, instruction, policy, max_steps):
        self.check_idle()
        spec = self.specs.get(self.default if policy is None else policy)
        if not spec or spec.space != self.space:
            raise ValueError("Unknown policy or incompatible robot space")
        if not isinstance(instruction, str) or not instruction.strip():
            raise ValueError("Policy needs an instruction")
        ceiling = int(os.getenv("STEWARD_POLICY_MAX_STEPS", "600"))
        limit = ceiling if max_steps is None else max_steps
        if type(limit) is not int or not 1 <= limit <= ceiling:
            raise ValueError(f"max_steps must be between 1 and {ceiling}")
        obs = self.observation()
        job = Job(spec, instruction, limit, obs["episode"], obs["stamp"])
        # Admit only a validated, connected session. The worker owns it after launch.
        with ExitStack() as stack:
            ws = stack.enter_context(connect_policy(spec))
            ready = request(ws, dict(op="reset", session_id=job.id, policy=spec.name,
                                     instruction=job.instruction), job.cancel)
            if not ready.get("ready"):
                raise RuntimeError("Server rejected session")
            self.jobs[job.id] = self.active = job
            session = stack.pop_all()
            self.worker = threading.Thread(target=self._run, args=(job, session, ws, obs),
                                           daemon=True, name=job.id)
            try:
                self.worker.start()
            except Exception:
                self.active = None
                del self.jobs[job.id]
                session.close()
                raise
        return job.status()

    def observation(self):
        return self.link.observation(cameras=list(self.space.cameras), state=True)

    def view(self):
        obs = self.observation()
        stream = io.BytesIO()
        panorama(obs, self.space).save(stream, "JPEG", quality=90)
        return dict(jpeg=base64.b64encode(stream.getvalue()).decode(), stamp=obs["stamp"], episode=obs["episode"])

    def _run(self, job, session, ws, obs):
        state, reason = "stopped", "cancelled"
        try:
            with session:
                self._loop(job, ws, obs)
            reason = "max_steps_reached"
        except Cancelled:
            pass
        except Exception as exc:
            state, reason = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            with self.lock:
                job.end, job.state, job.reason = time.monotonic(), state, reason
                self.active = None
                job.done.set()

    def _loop(self, job, ws, obs):
        spec = job.spec
        batch = [obs]
        while job.steps < job.limit:
            if job.cancel.is_set():
                raise Cancelled()
            reply = request(ws, dict(op="infer", session_id=job.id, request_id=str(job.calls),
                                     observations=batch), job.cancel)
            actions = reply["actions"]
            if (actions.shape != (spec.steps, self.space.dimensions) or actions.dtype != np.float32
                    or not np.isfinite(actions).all()):
                raise ValueError("Invalid action chunk")
            job.calls += 1
            batch = []
            for action in actions[:job.limit-job.steps]:
                with self.lock:
                    if job.cancel.is_set() or self.active is not job:
                        raise Cancelled()
                    try:
                        self.link.command(dict(action=action.tolist(), episode=job.episode, stamp=obs["stamp"]))
                    except Exception as exc:
                        # A 4xx is an explicit rejection before actuation. A lost
                        # response or a server failure may hide a completed step.
                        if isinstance(exc, HttpError) and 400 <= exc.status < 500:
                            raise
                        self.unconfirmed = True
                        raise RuntimeError(f"Policy stop unconfirmed: {exc}") from exc
                    job.steps += 1
                obs = self.observation()
                if obs["episode"] != job.episode:
                    raise RuntimeError("Episode reset")
                batch.append(obs)
        request(ws, dict(op="close", session_id=job.id), job.cancel)
