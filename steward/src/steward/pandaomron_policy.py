"""Run real S2 and Xiaomi inference against an already loaded Steward kitchen."""

import argparse
from collections import deque
from io import BytesIO
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from steward.math3d import quat_from_yaw
from steward.net import HttpError, call
from steward.robocasa_control import EpisodeControl
from steward.robocasa_handoff import choose_plan, localize, navigate, settle
from steward.robocasa_online import validated_chunk


class StewardKitchen:
    """Read robot observations and send policy frames without sharing simulator memory."""

    def __init__(self, robot, wca, camera_keys):
        self.robot = robot
        self.wca = wca
        self.camera_keys = camera_keys
        self.ticket = None
        self.owner = None

    def lease(self, *, release=False):
        self.owner = call("POST", f"{self.robot}/pandaomron/control", {
            "episode": self.ticket["episode"], "owner": self.owner, "release": release,
        })["owner"]

    def read(self):
        current = call("GET", f"{self.robot}/pandaomron/state")
        if self.ticket is not None and self.ticket["episode"] != current["episode"]:
            raise RuntimeError("Steward episode changed during the policy session")
        self.ticket = current
        state = np.asarray(current["state"], dtype=np.float32)
        w, x, y, z = quat_from_yaw(state[13])
        return {"policy_state": state, "instruction": current["instruction"],
                "state.base_position": state[8:11], "state.base_rotation": (x, y, z, w),
                "state.end_effector_position_relative": state[:3]}

    def images(self):
        frames = {}
        for key in self.camera_keys:
            name = key.removeprefix("video.")
            pixels = call("GET", f"{self.robot}/camera/rgb?camera={name}&width=256&height=256")
            with Image.open(BytesIO(pixels)) as image:
                frames[key] = np.asarray(image.convert("RGB"))
        ticket = call("GET", f"{self.robot}/pandaomron/state")
        if (ticket["episode"], ticket["step"]) != (self.ticket["episode"], self.ticket["step"]):
            raise RuntimeError("Steward advanced during the camera capture")
        return frames

    def reset(self, seed=None):
        self.ticket = None
        return self.read(), {}

    def step(self, action):
        body = {"episode": self.ticket["episode"], "step": self.ticket["step"],
                "frame": np.asarray(action, dtype=float).tolist(), "owner": self.owner}
        while True:
            try:
                call("POST", f"{self.robot}/pandaomron/frame", body)
                break
            except HttpError as exc:
                current = call("GET", f"{self.robot}/pandaomron/state")
                if exc.status != 409 or not current.get("paused") or any(
                    body[key] != current[key] for key in ("episode", "step")
                ):
                    raise
                time.sleep(0.25)
        observation = self.read()
        goal = call("GET", f"{self.wca}/wca/goal")["goal"]
        return observation, 0, False, False, {"success": bool(goal["complete"])}


def run(args) -> bool:
    import imageio.v2 as imageio
    from eval_robocasa365 import entry

    env = StewardKitchen(args.robot, args.wca, entry.CAMERA_KEYS)
    control = EpisodeControl(env, args.output.name)
    observation, _ = control.reset(None)
    instruction = observation["instruction"]
    nav_map = json.loads(args.navigation_map.read_text()) if args.navigation_map else None
    args.output.mkdir(parents=True, exist_ok=False)
    events = []
    result = {"success": False, "events": events, "policy_steps": 0,
              "instruction": instruction, "warmup_requests": args.warmup}
    client = None

    def event(detail):
        events.append(detail)
        with (args.output / "events.jsonl").open("a") as log:
            log.write(json.dumps(detail) + "\n")

    try:
        mode = choose_plan(args.dsh, args.output, instruction, localize(observation), nav_map)
        event({"event": "s2_plan", "mode": mode})
        env.lease()
        if mode == "navigate_then_policy":
            segment = control.begin("s2-navigation", "approach")
            observation, receipt = navigate(control, segment, lambda frame: frame, nav_map)
            control.release(segment)
            event({"event": "navigation_settled", **receipt})
            env.lease()
        segment = control.begin("xiaomi-vla", "online-policy")
        event({"event": "policy_acquired", "physics_step": env.ticket["step"]})
        client = entry.EvalClient(str(args.checkpoint), "127.0.0.1", args.port, "robocasa365", 0.95)
        client.client.client_socket.settimeout(60)
        history = deque(maxlen=4)
        history.append((observation, env.images()))

        def infer():
            states = entry.sample_history(deque(state["policy_state"] for state, _ in history), 4, 1)
            images = {key: entry.sample_history(deque(frames[key] for _, frames in history), 4, 1)
                      for key in entry.CAMERA_KEYS}
            return validated_chunk(client.infer(states, images, instruction), 12, 16)

        for _ in range(args.warmup):
            infer()
        queue = deque()
        success = False
        gripper = 0.0
        try:
            with ((args.output / "steps.jsonl").open("x", buffering=1) as evidence,
                  imageio.get_writer(args.output / "cameras.mp4", fps=5) as video):
                video.append_data(np.concatenate(tuple(history[-1][1].values()), axis=1))
                for i in range(args.steps):
                    ticket, _ = control.read(segment)
                    if not queue:
                        queue.extend(infer())
                    action = queue.popleft()
                    observation, _, _, _, info = control.step(ticket, action)
                    gripper = float(action[6])
                    # The policy consumes every second observation and executes 16 actions per inference.
                    if (i + 1) % 2 == 0:
                        history.append((observation, env.images()))
                    success = info["success"]
                    result["policy_steps"] = i + 1
                    evidence.write(json.dumps({"step": i + 1, "physics_step": env.ticket["step"],
                                               "state": observation["policy_state"].tolist(),
                                               "action": action.tolist(), "success": success}) + "\n")
                    if (i + 1) % 4 == 0 or success:
                        frames = env.images() if (i + 1) % 2 else history[-1][1]
                        video.append_data(np.concatenate(tuple(frames.values()), axis=1))
                    if success:
                        break
        finally:
            braking = control.brake(segment)
            env.lease()
            observation, final_success, details = settle(control, braking, lambda frame: frame, gripper)
            control.release(braking)
            event({"event": "policy_released", "physics_step": env.ticket["step"], **details})
            result["success"] = success and final_success
            result["steward_goal"] = call("GET", f"{env.wca}/wca/goal")["goal"]
    except Exception as exc:
        result["error"] = str(exc)
        raise
    finally:
        if client is not None:
            client.close()
        if env.owner is not None:
            try:
                env.lease(release=True)
            except HttpError:
                pass  # Episode replacement already invalidated the lease.
        (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)
    return result["success"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--dsh", type=Path, required=True)
    parser.add_argument("--navigation-map", type=Path)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--warmup", type=int, default=0)
    parser.add_argument("--port", type=int, default=19186)
    parser.add_argument("--wca", default="http://127.0.0.1:7503")
    parser.add_argument("--robot", default="http://127.0.0.1:7504")
    return 0 if run(parser.parse_args()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
