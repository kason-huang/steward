"""RobotAgentBench native22 wire values for the AgiBot G1 in MuJoCo."""

from __future__ import annotations

import math

from steward.assets.agibot_g1 import ARM_JOINTS, JAW, LIFT, RIGHT_ARM_JOINTS, RIGHT_JAW

PROFILE = "g1_omnipicker_jointpos20_basevw_v1"
PERIOD = 0.05
MAX_FRAMES = 600
JOINTS = (*ARM_JOINTS, *RIGHT_ARM_JOINTS, LIFT, "idx02_body_joint2", "idx11_head_joint1", "idx12_head_joint2",
          JAW, RIGHT_JAW)
BASE_FIELDS = ("base_forward_m_s", "base_yaw_rate_rad_s")
BASE_LIMIT = (0.18, 0.25)
BASE_ACCEL = (0.12, 0.30)
GRIPPER_LINKS = {JAW: "steward_left_tcp", RIGHT_JAW: "steward_right_tcp"}
NATIVE_JOINTS = (*JOINTS[:18], *(f"idx{base + suffix:02d}_gripper_{side}_{part}_joint{joint}"
    for side, start in (("l", 30), ("r", 70))
    for part, base in (("inner", start), ("outer", start + 10))
    for suffix, joint in ((1, 1), (2, 3), (3, 4), (9, 0))))


def specification(limits: dict) -> dict:
    """Build the upstream policy contract with limits from this compiled G1."""
    return {"schema": "short_tasks.gpt.robot22.v1", "robot_profile": PROFILE, "control_hz": 20,
            "action_order": [*JOINTS, *BASE_FIELDS], "camera_order": ["head", "left", "right"],
            "joint_units": {name: "m" if name == LIFT else "rad" for name in NATIVE_JOINTS},
            "joint_limits": {name: list(limits[name]) for name in JOINTS}, "max_tool_steps": MAX_FRAMES,
            "base": {"required": True, "fields": list(BASE_FIELDS), "units": ["m/s", "rad/s"],
                     "frame": "robot_forward_and_world_z", "max_abs": list(BASE_LIMIT),
                     "max_acceleration": list(BASE_ACCEL), "control_dt_s": PERIOD,
                     "simultaneous_translation_rotation": False, "executor": "L1_planar_constraints_not_wheels",
                     "mode_switch": "stop command before switching straight/turn",
                     "joint_action_dimensions": 20, "base_action_dimensions": 2}}


def decode(frames: object, limits: dict, previous: tuple[float, float]) -> list[tuple[dict, tuple[float, float]]]:
    """Validate an entire physical-unit chunk before any actuator target changes."""
    if not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES:
        raise ValueError(f"RAB actions must contain 1–{MAX_FRAMES} frames")
    decoded = []
    for idx, frame in enumerate(frames):
        if (not isinstance(frame, list) or len(frame) != 22
                or any(type(value) not in (int, float) or not math.isfinite(value) for value in frame)):
            raise ValueError(f"RAB frame {idx} requires 22 finite numbers")
        joints = dict(zip(JOINTS, frame[:20], strict=True))
        for name, target in joints.items():
            lo, hi = limits[name]
            if not lo <= target <= hi:
                raise ValueError(f"RAB frame {idx} target {name} outside [{lo}, {hi}]")
        v, w = frame[20:]
        if any(abs(value) > cap + 2e-7 for value, cap in zip((v, w), BASE_LIMIT, strict=True)):
            raise ValueError(f"RAB frame {idx} exceeds base speed limits")
        if (abs(v) > 1e-8 and (abs(w) > 1e-8 or abs(previous[1]) > 1e-8)
                or abs(w) > 1e-8 and abs(previous[0]) > 1e-8):
            raise ValueError(f"RAB frame {idx} must stop the base before changing motion mode")
        if any(abs(value - old) > cap * PERIOD + 2e-7
               for value, old, cap in zip((v, w), previous, BASE_ACCEL, strict=True)):
            raise ValueError(f"RAB frame {idx} exceeds base acceleration limits")
        previous = (v, w)
        decoded.append((joints, previous))
    return decoded
