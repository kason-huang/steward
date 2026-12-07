"""Reproduce selected successful Xiaomi target50 episodes in native RoboCasa365."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import gymnasium as gym
import numpy as np
import robocasa  # Registers benchmark Gym environments.
from robocasa.utils.dataset_registry import TASK_SET_REGISTRY
from robocasa.utils.dataset_registry_utils import get_task_horizon
from robocasa.utils.env_utils import convert_action
from robocasa.utils.object_utils import check_obj_in_receptacle
from robocasa.utils.subtask_labeling.brewing.prepare_coffee import PrepareCoffeeLabeler
from robocasa.utils.subtask_labeling.loading_dishwasher.load_dishwasher import LoadDishwasherLabeler
from robocasa.utils.subtask_labeling.storing_leftovers.store_leftovers_in_bowl import (
    StoreLeftoversInBowlLabeler,
    SUBTASK_NAV,
)
from eval_robocasa365 import entry

from steward.robocasa_preview import camera_calibration

CASES = {
    "OpenCabinet": (0, 257),
    "StoreLeftoversInBowl": (0, 1607),
    "LoadDishwasher": (1, 1058),
    "PrepareCoffee": (1, 1208),
}
FIRST_BATCH = ("OpenCabinet", "StoreLeftoversInBowl", "LoadDishwasher")
LABELERS = {
    "StoreLeftoversInBowl": StoreLeftoversInBowlLabeler,
    "LoadDishwasher": LoadDishwasherLabeler,
    "PrepareCoffee": PrepareCoffeeLabeler,
}


def digest(array):
    return hashlib.sha256(np.ascontiguousarray(array).tobytes()).hexdigest()


def base_observation(obs):
    return {
        "position": obs["state.base_position"].tolist(),
        "rotation_xyzw": obs["state.base_rotation"].tolist(),
        "ee_rel": obs["state.end_effector_position_relative"].tolist(),
        "gripper_qpos": obs["state.gripper_qpos"].tolist(),
    }


class RecordEpisode(gym.Wrapper):
    def __init__(self, env, output):
        super().__init__(env)
        self.output = output
        self.trace = (output / "native-steps.jsonl").open("x", encoding="utf-8")
        self.step_index = 0
        self.control_owner = "xiaomi-vla"
        self.labeler = None
        self.history = []
        self.success = False

    def reset(self, *, seed=None, options=None):
        obs, info = super().reset(seed=seed, options=options)
        native = self.env.unwrapped.env
        qpos, qvel = np.asarray(native.sim.data.qpos).copy(), np.asarray(native.sim.data.qvel).copy()
        np.savez(self.output / "initial-state.npz", qpos=qpos, qvel=qvel)
        meta = native.get_ep_meta()
        labeler_type = LABELERS.get(self.env.spec.id.rsplit("/", 1)[1])
        if labeler_type is not None:
            self.labeler = labeler_type()
            self.labeler.setup(native, meta)
            self.history.append(self.labeler.per_step(native, 0))
        initial = {
            "seed": seed,
            "layout_id": meta.get("layout_id"),
            "style_id": meta.get("style_id"),
            "robot": type(native.robots[0].robot_model).__name__,
            "control_hz": native.control_freq,
            "instruction": obs["annotation.human.task_description"],
            "action_keys": sorted(self.action_space.spaces),
            "qpos_sha256": digest(qpos),
            "qvel_sha256": digest(qvel),
            "cameras": {key: {"shape": list(obs[key].shape), "sha256": digest(obs[key])}
                        for key in entry.CAMERA_KEYS},
            "camera_calibration": {
                key: camera_calibration(native.sim, name, *obs[key].shape[:2])
                for key, name in zip(entry.CAMERA_KEYS, self.env.unwrapped.camera_names, strict=True)
            },
            **base_observation(obs),
        }
        (self.output / "initial.json").write_text(json.dumps(initial, indent=2) + "\n")
        return obs, info

    def step(self, action):
        obs, reward, terminated, truncated, info = super().step(action)
        self.step_index += 1
        self.success = bool(info.get("success", False))
        if self.labeler is not None:
            self.history.append(self.labeler.per_step(self.env.unwrapped.env, self.step_index))
        row = {"step": self.step_index, "controlOwner": self.control_owner, "success": self.success,
               "action": {key: value.tolist() for key, value in action.items()}, **base_observation(obs)}
        self.trace.write(json.dumps(row) + "\n")
        if self.step_index % 16 == 0:
            self.trace.flush()
        return obs, reward, terminated, truncated, info

    def close(self):
        self.trace.close()
        try:
            if self.labeler is not None and self.step_index:
                if isinstance(self.labeler, StoreLeftoversInBowlLabeler):
                    self.record_leftovers()
                else:
                    self.record_phases()
        finally:
            super().close()

    def record_leftovers(self):
        """Save privileged labeler and task criteria as Observer evidence."""
        native = self.env.unwrapped.env
        labels = self.labeler.resolve(self.history)
        indices = np.flatnonzero(labels.subtask_name == SUBTASK_NAV)
        navigation = []
        for segment in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1):
            if segment.size:
                start, end = int(segment[0]), int(segment[-1])
                direct = np.linalg.norm(self.history[end]["base_xy"] - self.history[start]["base_xy"])
                navigation.append({
                    "start_step": start,
                    "end_step": end,
                    "displacement_m": float(direct),
                    "bowl_grasp_frames": sum(item["grasp_bowl"] for item in self.history[start:end + 1]),
                })
        evidence = {
            "native_success": self.success,
            "chicken_in_bowl": bool(check_obj_in_receptacle(native, "chicken_drumstick", "bowl")),
            "vegetable_in_bowl": bool(check_obj_in_receptacle(native, "vegetable", "bowl")),
            "bowl_supported_by_fridge": bool(native.fridge.check_rack_contact(native, "bowl")),
            "minimum_navigation_m": self.labeler.MIN_NAV_DIST,
            "navigation": navigation,
            "label_issues": self.labeler.validate(labels),
            "label_summary": labels.debug,
        }
        (self.output / "leftovers-observer.json").write_text(json.dumps(evidence, indent=2) + "\n")

    def record_phases(self):
        """Save official phase intervals without exposing label data to the acting client."""
        labels = self.labeler.resolve(self.history)
        boundaries = [0, *np.flatnonzero(np.diff(labels.subtask_idx) != 0) + 1, len(self.history)]
        phases = [
            {"start_step": int(start), "end_step_exclusive": int(end), "stage": str(labels.subtask_stage[start]),
             "task": str(labels.subtask_name[start]), "instruction": str(labels.subtask_lang[start])}
            for start, end in zip(boundaries, boundaries[1:])
        ]
        evidence = {"native_success": self.success, "phases": phases, "label_issues": self.labeler.validate(labels)}
        (self.output / "phases-observer.json").write_text(json.dumps(evidence, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--server-port", type=int, default=19186)
    parser.add_argument("--task", action="append", choices=CASES)
    parser.add_argument("--reset-only", action="store_true")
    opts = parser.parse_args()
    opts.output.mkdir(parents=True, exist_ok=False)
    selected = opts.task or FIRST_BATCH
    args = entry.parse_args(["--model-path", str(opts.checkpoint),
                             "--server-addr", "127.0.0.1", "--server-port", str(opts.server_port),
                             "--save-videos"])
    indices, _ = entry.select_tasks(args, TASK_SET_REGISTRY)

    def make_recorded(env_id, **kwargs):
        task = env_id.split("/")[-1]
        return RecordEpisode(gym.make(env_id, **kwargs), opts.output / task)

    gym_with_trace = SimpleNamespace(make=make_recorded)
    if opts.reset_only:
        for task in selected:
            (opts.output / task).mkdir()
            env = make_recorded(f"robocasa/{task}", split=args.split, seed=args.seed)
            try:
                entry.reset_env(env, CASES[task][1])
                print((opts.output / task / "initial.json").read_text(), flush=True)
            finally:
                env.close()
        return

    client = entry.EvalClient(args.model_path, args.server_addr, args.server_port, args.robot_type, args.crop_ratio)
    stats = {}
    try:
        for task in selected:
            episode, published_seed = CASES[task]
            actual_seed = args.seed + indices[task] * args.num_trials + episode
            if actual_seed != published_seed:
                raise RuntimeError(f"{task} task index drift: seed {actual_seed}, expected {published_seed}")
            stats[task] = entry.evaluate_task(task, indices[task], args, client, gym_with_trace,
                                               get_task_horizon, convert_action, opts.output,
                                               episode_indices=[episode])
            print(json.dumps(stats[task]), flush=True)
    finally:
        client.close()
    summary = entry.build_summary(args, stats)
    (opts.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
