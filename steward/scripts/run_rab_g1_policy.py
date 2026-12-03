"""Run the original RobotAgentBench InternVLA HTTP codec against Steward G1."""

from __future__ import annotations

import argparse
import json
from uuid import uuid4

from steward.net import call


def run(args):
    from robotagentbench.interfaces.mobile_base import NAMES
    from robotagentbench.model_examples.internvla import codec
    from robotagentbench.model_examples.internvla.http import Client

    ego = args.ego_url.rstrip("/")
    policy = Client(args.policy_url, args.inference_timeout)
    contract = codec.contract(call("GET", f"{ego}/ego/rab/contract"))
    owner = f"rab-policy-{uuid4().hex}"
    scope = {"owner": owner, "taskId": owner}
    remaining = args.steps
    call("POST", f"{ego}/ego/control", {"action": "acquire", "owner": owner})
    try:
        episode = None
        while remaining:
            observation = call("GET", f"{ego}/ego/rab/observation", timeout=20)
            if episode is None:
                episode = observation["episode_id"]
            if observation["episode_id"] != episode:
                raise RuntimeError("Steward reset the episode during the policy run")
            observation.update(instruction=args.instruction, context=args.context)
            prediction = policy.infer(codec.inference_request(contract, observation))
            if isinstance(prediction, dict) and isinstance(prediction.get("actions"), list):
                prediction = {**prediction, "actions": prediction["actions"][:min(remaining, args.frames_per_inference)]}
            previous = dict(zip(NAMES, observation["previous_base"], strict=True))
            request, _ = codec.action_request(prediction, observation, contract, previous)
            chunk = {key: request[key] for key in ("episode_id", "expected_step", "actions")}
            chunk["time_s"] = observation["time_s"]
            result = call("POST", f"{ego}/ego/body/command", {**scope, "rabActions": chunk},
                          timeout=20 + 0.30 * len(chunk["actions"]))
            remaining -= result["frames"]
            print(json.dumps(result), flush=True)
    finally:
        call("POST", f"{ego}/ego/control", {"action": "release", "owner": owner})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ego-url", required=True, help="Steward Ego API base URL")
    parser.add_argument("--policy-url", required=True, help="Original RobotAgentBench model server /infer URL")
    parser.add_argument("--instruction", required=True)
    parser.add_argument("--context", default="")
    parser.add_argument("--steps", type=int, required=True, help="Total number of 20 Hz action frames")
    parser.add_argument("--frames-per-inference", type=int, default=30)
    parser.add_argument("--inference-timeout", type=float, default=60)
    args = parser.parse_args()
    if args.steps < 1 or not 1 <= args.frames_per_inference <= 600:
        parser.error("steps must be positive and frames-per-inference must be in [1, 600]")
    run(args)


if __name__ == "__main__":
    main()
