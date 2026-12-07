"""PandaOmron robot-port transport and Xiaomi segment execution."""

from base64 import b64encode
from collections import deque
from concurrent.futures import CancelledError
import json
from pathlib import Path
import time

import numpy as np

from steward.net import HttpError, call
from steward.math3d import quat_from_yaw
from steward.robocasa_control import EpisodeControl
from steward.robocasa_handoff import navigate
from steward.robocasa_online import validated_chunk

CAMERAS = ("robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand")


class PandaOmron:
    def __init__(self, url: str, check):
        self.url, self.check = url, check
        self.ticket = None
        self.owner = None
        self.yield_motion = False

    def read(self):
        self.check()
        state = call("GET", f"{self.url}/pandaomron/state")
        if self.ticket is not None and self.ticket["episode"] != state["episode"]:
            raise CancelledError("Episode changed")
        self.ticket = state
        values = np.asarray(state["state"], dtype=np.float32)
        w, x, y, z = quat_from_yaw(values[13])
        return {"policy_state": values, "state.base_position": values[8:11],
                "state.base_rotation": (x, y, z, w), "state.end_effector_position_relative": values[:3]}

    def reset(self, seed=None):
        return self.read(), {}

    def lease(self, *, release=False):
        self.owner = call("POST", f"{self.url}/pandaomron/control", {
            "episode": self.ticket["episode"], "owner": self.owner, "release": release,
        })["owner"]

    def step(self, frame):
        request = {key: self.ticket[key] for key in ("episode", "step")}
        request.update(owner=self.owner, frame=np.asarray(frame, dtype=float).tolist())
        while True:
            self.check()
            try:
                response = call("POST", f"{self.url}/pandaomron/frame", request)
                break
            except HttpError as exc:
                current = call("GET", f"{self.url}/pandaomron/state")
                if (exc.status != 409 or not current.get("paused") or
                        any(request[key] != current[key] for key in ("episode", "step"))):
                    raise
                time.sleep(0.1)
        self.yield_motion = response["yieldMotion"]
        return self.read(), 0, False, False, {"success": self.yield_motion}

    def sample(self, observation):
        images = {
            name: b64encode(call("GET", f"{self.url}/camera/rgb?camera={name}&width=256&height=256")).decode()
            for name in CAMERAS
        }
        ticket = call("GET", f"{self.url}/pandaomron/state")
        if any(ticket[key] != self.ticket[key] for key in ("episode", "step")):
            raise CancelledError("Episode advanced during the synchronized camera capture")
        return observation["policy_state"].tolist(), images


def navigate_pandaomron(runtime, job, plan):
    def check():
        motion = runtime.link.motion_status()
        if motion["epoch"] != job.motion_epoch or motion["state"] != "ready":
            raise CancelledError("Navigation is no longer current")

    body = PandaOmron(runtime.link.url, check)
    control = EpisodeControl(body, job.id)
    control.reset(None)
    body.lease()
    segment = control.begin("navigate", "approach")
    try:
        _, result = navigate(control, segment, lambda frame: frame, plan["map"], planned=plan["approach"])
        job.postcondition = result
    except Exception:
        # A cancelled job's replacement hold already revoked the lease.
        try:
            check()
        except CancelledError:
            pass
        else:
            runtime.link.hold_motion("protection")
        raise
    else:
        control.release(segment)
        body.lease(release=True)


def run_xiaomi(jobs, job):
    binding = job.binding
    config = binding.config
    body = PandaOmron(jobs.rt.link.url, lambda: jobs.check(job))
    record = Path(jobs.rt.out_dir) / f'{job.snapshot["jobId"]}.jsonl' if jobs.rt.out_dir else None
    with jobs.rt._dispatch_lock:
        jobs.check(job)
        observation = body.read()
        if str(body.ticket["episode"]) != binding.episode:
            raise CancelledError("Episode changed")
        body.lease()
    history = deque((body.sample(observation),), maxlen=4)
    actions = deque()
    warmup = config.warmup if binding.frames_used == 0 and jobs.rt.pandaomron_map() else 0
    job.snapshot["warmupRequests"] = warmup

    def infer():
        samples = [history[0]] * (4 - len(history)) + list(history)
        start = time.monotonic()
        deadline = min(job.deadline, start + config.timeout_s)
        with jobs.rt._dispatch_lock:
            jobs.check(job)
            jobs._deadline(job, deadline, "inference-timeout")
        data = call("POST", f"{config.endpoint.rstrip('/')}/infer", {
            "states": [state for state, _ in samples], "images": [images for _, images in samples],
            "instruction": job.instruction,
        }, timeout=deadline - start)
        with jobs.rt._dispatch_lock:
            jobs.check(job)
            jobs._deadline(job, job.deadline, "segment-timeout")
        actions = np.asarray(data.get("actions", []), dtype=float)
        return validated_chunk(actions, 12, config.frames_per_inference)

    for _ in range(warmup):
        infer()
    while (job.snapshot["executedFrames"] < config.segment_frames and binding.frames_used < config.task_frames):
        jobs.check(job)
        if not actions:
            actions.extend(infer())
            job.snapshot["batches"] += 1
        action = actions.popleft()
        observation, *_ = body.step(action)
        binding.frames_used += 1
        job.snapshot["executedFrames"] += 1
        job.snapshot.update(lastStep=body.ticket["step"], simTime=body.ticket["time"])
        if record is not None:
            with record.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"step": body.ticket["step"], "action": action.tolist(),
                                         "state": observation["policy_state"].tolist()}) + "\n")
        if job.snapshot["executedFrames"] % 2 == 0:
            history.append(body.sample(observation))
        if body.yield_motion:
            return "motion-review"
    return "review-boundary"
