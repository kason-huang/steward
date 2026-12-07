"""Task-bound policy segments. The Runtime dispatch lock owns admission and terminal events."""

from __future__ import annotations

from concurrent.futures import CancelledError
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import threading
import time
from typing import TYPE_CHECKING
import uuid

from steward import rab_g1
from steward.authoring.imported_kitchens import PANDAOMRON
from steward.ego.pandaomron import run_xiaomi
from steward.net import HttpError, call

if TYPE_CHECKING:
    from steward.ego.runtime import EgoRuntime


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


@dataclass(frozen=True)
class PolicyConfig:
    id: str
    adapter: str
    checkpoint: str
    endpoint: str
    frames_per_inference: int
    segment_frames: int
    task_frames: int
    timeout_s: float
    wall_budget_s: float
    warmup: int = 0

    @classmethod
    def load(cls, name, data):
        adapter = data["adapter"]
        if adapter not in ("internvla-http", "fixed", "xiaomi-http"):
            raise ValueError(f"unknown policy adapter {adapter!r}")
        endpoint = _text(data.get("endpoint"), "endpoint") if adapter != "fixed" else ""
        config = cls(_text(name, "policy id"), adapter, _text(data.get("checkpoint"), "checkpoint"),
                     endpoint, data.get("framesPerInference", 6), data.get("segmentFrames", 30),
                     data.get("taskFrames", 600), data.get("timeoutS", 60), data.get("wallBudgetS", 180),
                     data.get("warmup", 0))
        if type(config.warmup) is not int or not 0 <= config.warmup <= 102:
            raise ValueError("policy warmup must be an integer from 0 to 102")
        for value in (config.frames_per_inference, config.segment_frames, config.task_frames):
            if type(value) is not int or value < 1:
                raise ValueError("policy frame budgets must be positive integers")
        if config.frames_per_inference > (16 if adapter == "xiaomi-http" else rab_g1.MAX_FRAMES):
            raise ValueError("policy execution block exceeds the adapter contract")
        for value in (config.timeout_s, config.wall_budget_s):
            if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
                raise ValueError("policy time budgets must be positive and finite")
        if config.timeout_s > 600:
            raise ValueError("policy inference timeout exceeds the HTTP client's 600 second limit")
        return config


class InternVLA:
    def __init__(self, config):
        try:
            from robotagentbench.model_examples.internvla import codec
            from robotagentbench.model_examples.internvla._server_projection import ActionAdapter
            from robotagentbench.model_examples.internvla.http import Client
        except ImportError as exc:
            raise ValueError("install the pinned RobotAgentBench codec in the Ego environment") from exc
        self.projector = ActionAdapter
        self.codec = codec
        self.config = config
        self.client_type = Client
        Client(config.endpoint, config.timeout_s)  # Validate deployment settings at bind time.

    def predict(self, contract, observation, remaining, timeout):
        client = self.client_type(self.config.endpoint, timeout)
        prediction = client.infer(self.codec.inference_request(contract, observation))
        actions = prediction.get("actions") if isinstance(prediction, dict) else None
        if not isinstance(actions, list) or not actions or len(actions) > contract["max_tool_steps"]:
            raise ValueError("invalid model action batch length")
        prior = dict(zip(rab_g1.BASE_FIELDS, observation["previous_base"], strict=True))
        # Project only the prefix to be executed, starting from the last acknowledged base command.
        projection = self.projector(contract)
        projection.previous = list(observation["previous_base"])
        frames, report = projection.project(actions[:remaining])
        request, _ = self.codec.action_request({**prediction, "actions": frames}, observation, contract, prior)
        evidence = {"version": report["version"], "deadband": report["deadband"],
                    "previousBase": list(observation["previous_base"]), "events": report["events"]}
        return request["actions"], len(actions), evidence


class FixedPolicy:
    """Hold the observed arm pose and stationary base to exercise dispatch with a deterministic model."""
    def predict(self, contract, observation, remaining, timeout):
        frame = [observation["joints"][name] for name in contract["action_order"][:20]] + [0., 0.]
        count = min(50, remaining)
        return [frame.copy() for _ in range(count)], 50, None


@dataclass
class Binding:
    session: str
    task: str
    owner: str
    original_instruction: str
    context: str
    episode: str
    config: PolicyConfig
    adapter: InternVLA | FixedPolicy | None
    frames_used: int = 0


@dataclass
class Segment:
    binding: Binding
    instruction: str
    epoch: str
    generation: int
    deadline: float
    snapshot: dict
    timer: threading.Timer | None = None
    finished: threading.Event = field(default_factory=threading.Event)


class PolicyJobs:
    def __init__(self, runtime: EgoRuntime):
        self.rt = runtime
        self.configs = {}
        path = os.environ.get("STEWARD_POLICY_CONFIG")
        if path and runtime.body_id in ("agibot-g1", PANDAOMRON):
            for name, row in json.loads(Path(path).read_text())["policies"].items():
                if (row.get("adapter") == "xiaomi-http") == (runtime.body_id == PANDAOMRON):
                    self.configs[name] = PolicyConfig.load(name, row)
        self.bindings: dict[str, Binding] = {}
        self.jobs: dict[str, Segment] = {}
        self.keys: dict[tuple[str, str], str] = {}
        self.active: Segment | None = None

    def catalog(self):
        return [{"id": cfg.id, "adapter": cfg.adapter, "checkpoint": cfg.checkpoint,
                 **self._describe_adapter(cfg.adapter)} for cfg in self.configs.values()]

    @staticmethod
    def _describe_adapter(adapter: str) -> dict:
        if adapter == "internvla-http":
            return {"family": "vla", "model": "InternVLA-A1.5-RAB", "interface": "HTTP POST /infer",
                    "protocol": "robotagentbench.internvla.infer.v1"}
        if adapter == "xiaomi-http":
            return {"family": "vla", "model": "Xiaomi-Robotics-1-RoboCasa365", "interface": "HTTP POST /infer"}
        return {"family": "test", "model": "Fixed hold", "interface": "Runtime 内置固定输出"}

    def bind(self, body):
        rt = self.rt
        session = _text(body.get("sessionId"), "sessionId")
        task = _text(body.get("taskId"), "taskId")
        owner = _text(body.get("owner"), "owner")
        config = self.configs.get(body.get("policyId"))
        context = body.get("context", "")
        instruction = body.get("instruction", "")
        if config is None or not isinstance(context, str) or not isinstance(instruction, str):
            raise ValueError("unknown policy or invalid public task text")
        with rt._dispatch_lock:
            rt._check_task(task)
            if rt.control_owner != owner:
                raise PermissionError("binding requires current task control")
            identity = rt.link.identity()
            if rt.body_id == PANDAOMRON:
                if identity.get("pandaomronTimingIssue", True):
                    raise ValueError("PandaOmron policy needs --freeze-idle")
            elif "rabTimingIssue" not in identity or identity["rabTimingIssue"] is not None:
                raise ValueError("G1 policy needs --freeze-idle and a 20 Hz compatible timestep")
            episode = self._episode()
            existing = self.bindings.get(task)
            if existing is not None:
                if ((existing.session, existing.owner, existing.episode, existing.config, existing.context,
                     existing.original_instruction) != (session, owner, episode, config, context, instruction)):
                    raise PermissionError("policy binding conflicts with the existing task")
            else:
                adapter = (None if config.adapter == "xiaomi-http" else
                           InternVLA(config) if config.adapter == "internvla-http" else FixedPolicy())
                if adapter is not None:
                    contract = rt.rab_contract()
                if isinstance(adapter, InternVLA):
                    adapter.codec.contract(contract)
                self.bindings[task] = Binding(session, task, owner, instruction, context, episode, config, adapter)
            return {"sessionId": session, "taskId": task, "policyId": config.id, "episodeId": episode}

    def _episode(self):
        if self.rt.body_id == PANDAOMRON:
            return str(self.rt.link.motion_status()["episode"])
        return call("GET", f"{self.rt.link.url}/rab/state", timeout=2)["episode_id"]

    def status(self, job_id, session, task):
        with self.rt._dispatch_lock:
            job = self.jobs.get(job_id)
            if job is None or (job.binding.session, job.binding.task) != (session, task):
                raise KeyError("unknown policy job in this task")
            return dict(job.snapshot)

    def run(self, body):
        rt = self.rt
        task, session, segment, instruction, owner = (
            _text(body.get(k), k) for k in ("taskId", "sessionId", "segmentId", "instruction", "owner"))
        revision = body.get("intentRevision")
        with rt._dispatch_lock:
            binding = self.bindings.get(task)
            if binding is None or (binding.session, binding.owner) != (session, owner):
                raise PermissionError("task has no matching hybrid session")
            rt._check_task(task)
            if owner != rt.control_owner:
                raise PermissionError("policy dispatch requires current task control")
            rt._check_intent_revision(owner, revision)
            key = (task, segment)
            if key in self.keys:
                previous = self.jobs[self.keys[key]]
                if previous.instruction != instruction or previous.snapshot["intentRevision"] != revision:
                    raise ValueError("segment id already used with different inputs")
                return dict(previous.snapshot)
            current = rt.executor.current
            if self.active or rt._direct_motion or (current and current.state == "running"):
                raise PermissionError("robot has an active motion owner")
            if binding.frames_used >= binding.config.task_frames:
                raise ValueError("parent task policy frame budget exhausted")
            epoch = rt._ready_motion_epoch()
            if self._episode() != binding.episode:
                raise PermissionError("policy binding belongs to an earlier episode")
            job_id = f"pj-{uuid.uuid4().hex}"
            snapshot = {"jobId": job_id, "sessionId": session, "taskId": task, "segmentId": segment,
                        "instruction": instruction, "intentRevision": revision, "policyId": binding.config.id,
                        "adapter": binding.config.adapter, "checkpoint": binding.config.checkpoint,
                        "episodeId": binding.episode, "state": "running", "reason": None,
                        "startedAt": time.time(), "batches": 0, "executedFrames": 0}
            job = Segment(binding, instruction, epoch, rt._generation,
                          time.monotonic() + binding.config.wall_budget_s, snapshot)
            self._record(job, "start", originalInstruction=binding.original_instruction, context=binding.context,
                         framesPerInference=binding.config.frames_per_inference,
                         segmentFrames=binding.config.segment_frames, taskFrames=binding.config.task_frames,
                         wallBudgetS=binding.config.wall_budget_s, timeoutS=binding.config.timeout_s)
            self.active = self.jobs[job_id] = job
            self.keys[key] = job_id
            self._deadline(job, job.deadline, "segment-timeout")
            threading.Thread(target=self._execute, args=(job,), name="ego-policy-segment", daemon=True).start()
            return dict(snapshot)

    def _record(self, job, event, **detail):
        if self.rt.out_dir is not None:
            self.rt.out_dir.mkdir(parents=True, exist_ok=True)
            with (self.rt.out_dir / "policy-jobs.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"event": event, **job.snapshot, **detail}, ensure_ascii=False) + "\n")

    def check(self, job):
        if self.active is not job or job.snapshot["state"] != "running":
            raise CancelledError()
        if self.rt._generation != job.generation:
            raise PermissionError("episode-changed")
        if time.monotonic() >= job.deadline:
            raise TimeoutError("segment wall budget exhausted")

    def _deadline(self, job, deadline, reason):
        """Fence stalled camera/model I/O without waiting for the network call to return."""
        if job.timer:
            job.timer.cancel()

        def expire():
            with self.rt._dispatch_lock:
                if self.active is job and job.snapshot["state"] == "running" and job.timer is timer:
                    self.stop("failed", reason, "control-handoff", "policy deadline elapsed")
        timer = threading.Timer(max(0., deadline - time.monotonic()), expire)
        timer.daemon = True
        job.timer = timer
        timer.start()

    def _execute(self, job):
        rt, b = self.rt, job.binding
        outcome, reason, error = "returned", "review-boundary", None
        try:
            config = b.config
            if config.adapter == "xiaomi-http":
                reason = run_xiaomi(self, job)
                return
            contract = rt.rab_contract()
            while True:
                with rt._dispatch_lock:
                    self.check(job)
                    remaining = min(config.segment_frames - job.snapshot["executedFrames"],
                                    config.task_frames - b.frames_used, config.frames_per_inference)
                    if remaining <= 0:
                        break
                obs = rt.rab_observation(policy_job=job)
                if obs["episode_id"] != b.episode:
                    raise PermissionError("episode-changed")
                if (obs.get("image_step") != obs.get("step")
                        or set(obs.get("images", {})) != set(contract["camera_order"])):
                    outcome, reason, error = "failed", "invalid-observation", "unsynchronized or missing G1 cameras"
                    break
                obs.update(instruction=job.instruction, context=b.context)
                start = time.monotonic()
                inference_deadline = min(job.deadline, start + config.timeout_s)
                with rt._dispatch_lock:
                    self.check(job)
                    self._deadline(job, inference_deadline, "inference-timeout")
                try:
                    frames, count, projection = b.adapter.predict(contract, obs, remaining, inference_deadline - start)
                    rab_g1.decode(frames, contract["joint_limits"], tuple(obs["previous_base"]))
                except ValueError as exc:
                    outcome, reason, error = "failed", "invalid-prediction", str(exc)
                    break
                except TimeoutError as exc:
                    outcome, reason, error = "failed", "inference-timeout", str(exc)
                    break
                inference_s = time.monotonic() - start
                with rt._dispatch_lock:
                    self.check(job)
                    if time.monotonic() >= inference_deadline:
                        outcome, reason, error = "failed", "inference-timeout", "inference deadline elapsed"
                        break
                    self._deadline(job, job.deadline, "segment-timeout")
                chunk = {"episode_id": obs["episode_id"], "expected_step": obs["step"],
                         "time_s": obs["time_s"], "actions": frames}
                request = {"owner": b.owner, "taskId": b.task, "intentRevision": job.snapshot["intentRevision"],
                           "rabActions": chunk}
                def interrupted():
                    return (job.snapshot["state"] != "running" or time.monotonic() >= job.deadline
                            or rt._generation != job.generation)

                result = rt._rab_actions(request, interrupted, policy_job=job)
                with rt._dispatch_lock:
                    b.frames_used += result["frames"]
                    job.snapshot["executedFrames"] += result["frames"]
                    job.snapshot["batches"] += 1
                    job.snapshot.update(lastStep=result["step"], simTime=result["time_s"])
                    self._record(job, "batch", observationStep=obs["step"], observationTime=obs["time_s"],
                                 imageStep=obs["image_step"], cameras=list(contract["camera_order"]),
                                 inferenceS=inference_s, predictedFrames=count, appliedFrames=result["frames"],
                                 actionProjection=projection)
        except CancelledError:
            outcome, reason = "cancelled", "interrupted"
        except TimeoutError as exc:
            outcome, reason, error = "failed", "segment-timeout", str(exc)
        except Exception as exc:  # Protocol, network and motion faults terminate this job.
            outcome, reason, error = "failed", "execution-failed", str(exc)
        finally:
            with rt._dispatch_lock:
                if self.active is job and job.snapshot["state"] == "running":
                    self.stop(outcome, reason, "control-handoff", error)

    def episode_changed(self, job):
        with self.rt._dispatch_lock:
            if self.active is job and job.generation != self.rt._generation:
                self._finish(job, "cancelled", "episode-changed")

    def hold_failed(self, job, error):
        self.rt._hold_unconfirmed = True
        self._finish(job, "failed", "standstill-unconfirmed", str(error))

    def stop(self, outcome, reason, hold_reason, error=None):
        job = self.active
        if job is None:
            return
        if error:
            job.snapshot["error"] = error
        try:
            # A reset installs fresh motion authority. Never hold the replacement episode.
            current = self.rt.link.motion_status()
            if str(current["episode"]) != job.binding.episode or self.rt._generation != job.generation:
                self._finish(job, "cancelled", "episode-changed")
                return
            if current["epoch"] != job.epoch:
                if current["state"] == "ready":
                    self._finish(job, "cancelled", "motion-epoch-changed")
                else:
                    self.stopping(job, "cancelled", "protection", current)
                return
            hold = self.rt.link.hold_motion(hold_reason)
        except (HttpError, OSError) as exc:
            self.hold_failed(job, exc)
            return
        self.stopping(job, outcome, reason, hold)

    def stopping(self, job, outcome, reason, hold):
        """Caller holds dispatch lock and has installed the World motion fence."""
        already_stopping = job.snapshot["state"] == "stopping"
        if not already_stopping:
            job.snapshot["segmentOutcome"] = {"state": outcome, "reason": reason, "error": job.snapshot.get("error")}
        if job.timer:
            job.timer.cancel()
        job.snapshot.update(state="stopping", reason=reason, pendingOutcome=outcome)
        if not already_stopping:
            threading.Thread(target=self._settle, args=(job, hold), name="ego-policy-handoff", daemon=True).start()

    def _settle(self, job, hold):
        rt = self.rt
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:
                with rt._dispatch_lock:
                    if self.active is not job:
                        return
                    motion = rt.link.motion_status()
                    job.snapshot["handoff"] = {k: motion.get(k) for k in ("state", "t", "reason")}
                    if motion.get("episode") != hold.get("episode"):
                        self._finish(job, "cancelled", "episode-changed")
                        return
                    if motion["state"] == "held":
                        outcome = job.snapshot["pendingOutcome"]
                        if outcome != "cancelled" and motion["epoch"] == hold["epoch"] and motion["reason"] == "control-handoff":
                            # The segment owns this (now stationary) temporary handoff.
                            rt._resume_held_motion(motion["epoch"])
                        elif outcome != "cancelled":
                            self._finish(job, "cancelled", "protection")
                            return
                        self._finish(job, outcome, job.snapshot["reason"])
                        return
                time.sleep(.05)
            raise TimeoutError("could not confirm policy handoff standstill")
        except (OSError, HttpError, ValueError, KeyError) as exc:
            with rt._dispatch_lock:
                rt._hold_unconfirmed = True
                self._finish(job, "failed", "standstill-unconfirmed", str(exc))

    def _finish(self, job, state, reason, error=None):
        if self.active is not job:
            return
        if job.timer:
            job.timer.cancel()
        job.snapshot.pop("pendingOutcome", None)
        job.snapshot.update(state=state, reason=reason, finishedAt=time.time())
        if error:
            job.snapshot["error"] = error
        self.active = None
        job.finished.set()
        self.rt.monitor.policy_finished(dict(job.snapshot))
        self._record(job, "finish")
