"""Replay an offline reference trace through Steward's live PandaOmron robot port."""

import argparse
import json
from pathlib import Path

import numpy as np

from steward.net import HttpError, call


ACTION_FIELDS = ("action.end_effector_position", "action.end_effector_rotation",
                 "action.gripper_close", "action.base_motion", "action.control_mode")


def replay(reference: Path, scenario: str, wca: str, robot: str, output: Path) -> dict:
    call("POST", f"{wca}/wca/episode", {"action": "load", "scenario": scenario}, timeout=30)
    obs = call("GET", f"{robot}/pandaomron/state")
    owner = call("POST", f"{robot}/pandaomron/control", {"episode": obs["episode"]})["owner"]
    episode = obs["episode"]
    first_difference = None
    control_step = 0
    result = False
    maximum = {"base_m": 0.0, "tcp_m": 0.0, "fingers_m": 0.0}
    try:
        with reference.open() as source, output.open("x") as evidence:
            for line in source:
                row = json.loads(line)
                control_step = row["step"]
                frame = [value for field in ACTION_FIELDS for value in row["action"][field]]
                receipt = call("POST", f"{robot}/pandaomron/frame", {
                    "episode": episode, "step": obs["step"], "frame": frame, "owner": owner,
                })
                obs = call("GET", f"{robot}/pandaomron/state")
                if (receipt["episode"], receipt["step"]) != (obs["episode"], obs["step"]):
                    raise RuntimeError("World advanced between the action and next observation")
                goal = call("GET", f"{wca}/wca/goal")["goal"]
                result = bool(goal["complete"])
                if result != row["success"] and first_difference is None:
                    first_difference = row["step"]
                state = np.asarray(obs["state"])
                for name, current, expected in (
                    ("base_m", state[8:11], row["position"]),
                    ("tcp_m", state[:3], row["ee_rel"]),
                    ("fingers_m", state[6:8], row["gripper_qpos"]),
                ):
                    maximum[name] = max(maximum[name], float(np.linalg.norm(current - expected)))
                evidence.write(json.dumps({"control_step": row["step"], "state": obs,
                                           "goal": goal, "reference_success": row["success"]}) + "\n")
    finally:
        try:
            call("POST", f"{robot}/pandaomron/control", {"episode": episode, "owner": owner, "release": True})
        except HttpError:
            pass  # A replaced episode has already released this controller.
    if control_step == 0:
        raise ValueError("Reference contains no actions")
    return {"scenario": scenario, "controls": control_step, "success": result,
            "first_score_difference": first_difference, "max_difference": maximum}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario")
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wca", default="http://127.0.0.1:7503")
    parser.add_argument("--robot", default="http://127.0.0.1:7504")
    args = parser.parse_args()
    result = replay(args.reference, args.scenario, args.wca, args.robot, args.output)
    print(json.dumps(result))
    return 0 if result["success"] and result["first_score_difference"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
