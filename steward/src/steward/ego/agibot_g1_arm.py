"""G1 left-arm inverse kinematics and feedback for Steward kitchen skills."""

from __future__ import annotations

import math
import threading
from functools import lru_cache
from typing import TYPE_CHECKING

import mujoco
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from steward.assets.agibot_g1 import (ARM_JOINTS, GRIPPER, GRIPPER_OPEN,
                                      HOME, JAW, LIFT, RIGHT_ARM_JOINTS, RIGHT_GRIPPER, RIGHT_JAW,
                                      ROOT_JOINTS, native_joint_name, native_model)
from steward.ego.arm import Arm, ArmGeometry, VIRTUAL_JOINTS
from steward.ego.motion_errors import OutOfReach
from steward.ego.motion_policy import MotionPolicyConfig, PlanarMotionPolicy
from steward.ego.s0 import BodyControl, BodyMove, TcpPose
from steward.math3d import matrix_from_quat, quat_from_matrix

if TYPE_CHECKING:
    from steward.ego.skills import Job, SkillExecutor

STOW_LIFT = 1.10
MIN_WORK_SURFACE_LIFT = 0.44
STOW_REACH = 0.25
CARRY_REACH = 0.35
TOOL_DOWN = np.diag([-1.0, 1.0, -1.0])


class AgiBotG1MotionPolicy(PlanarMotionPolicy):
    """Extend above the work surface before lowering the four-bar fingers."""

    def approach(self, driver: SkillExecutor, plan: dict, xy: list[float], lift: float) -> None:
        clearance = max(float(plan.get("approachLift") or 0.0), lift + 0.10, STOW_LIFT)
        driver._set_joint("lift", clearance)
        driver._reach_out(xy, plan.get("wristPitch"))
        driver._set_joint("lift", lift)

    def exit(self, driver: SkillExecutor, plan: dict) -> None:
        state = driver._state()
        if not state["gripper"]["holding"]:
            super().exit(driver, plan)
            return
        driver._set_joint("lift", max(float(state["joints"]["lift"]), STOW_LIFT))
        reach = max(CARRY_REACH, float(plan.get("retractReach", 0.0)))
        current = float(driver._state()["joints"]["reach"])
        driver._ramp_joint("reach", reach, abs(current - reach) / driver.config.gentle_lift_speed)

    def prepare_dock(self, driver: SkillExecutor, job: Job, plan: dict, retract: bool) -> None:
        if retract and driver._state()["gripper"]["holding"]:
            self.exit(driver, plan)
            return
        super().prepare_dock(driver, job, plan, retract)


class AgiBotG1Arm(Arm):
    """Solve one arm and torso height from native joint limits and measured encoders."""

    def __init__(self, *, right: bool = False):
        _, self.model = native_model()
        self.data = mujoco.MjData(self.model)
        self._lock = threading.Lock()
        self.names = (LIFT, *(RIGHT_ARM_JOINTS if right else ARM_JOINTS))
        gripper = RIGHT_GRIPPER if right else GRIPPER
        joints = [self.model.joint(native_joint_name(name)) for name in self.names]
        self.qadr = [int(j.qposadr[0]) for j in joints]
        self._dofadr = [int(j.dofadr[0]) for j in joints]
        self._servo_gain = np.array([self.model.actuator(name).gainprm[0] for name in self.names])
        self.bounds = np.array([j.range for j in joints]).T
        self.tcp = self.model.body(gripper).id
        self.home = np.array([HOME[name] for name in self.names])
        self._home_qpos = self.data.qpos.copy()
        for name, q in HOME.items():
            self._home_qpos[self.model.joint(native_joint_name(name)).qposadr[0]] = q
        self._observed = self.home.copy()
        self._episode = None
        self._torso = int(self.model.joint(native_joint_name("idx02_body_joint2")).qposadr[0])
        self._endpoint = lru_cache(maxsize=512)(self._home_solution)
        self._target = None
        self._solution = None
        super().__init__(ArmGeometry(tool_offset=0.28, lateral=-0.24 if right else 0.24, reach_min=0.17, reach_max=0.48,
                                     lift_min=MIN_WORK_SURFACE_LIFT, lift_max=1.32,
                                     wrist_yaw_max=3.1, wrist_roll_max=0.25,
                                     gripper=gripper, wrist_pitch_max=0.65, jaw_opening=0.11),
                         AgiBotG1MotionPolicy(MotionPolicyConfig(approach_floor=STOW_LIFT,
                                                               intermediate_reaches=(0.22, 0.30, 0.38))))

    def _fk(self, q, torso_tilt):
        self.data.qpos[:] = self._home_qpos
        self.data.qpos[self.qadr] = q
        self.data.qpos[self._torso] = torso_tilt
        mujoco.mj_kinematics(self.model, self.data)
        return self.data.xpos[self.tcp].copy(), self.data.xmat[self.tcp].reshape(3, 3).copy()

    def tool_rotation(self, yaw: float, roll: float, pitch: float = 0.0):
        return Rotation.from_euler("ZYX", [yaw, -pitch, -roll]).as_matrix() @ TOOL_DOWN

    def _feedback(self, joints: dict) -> tuple[dict, float]:
        if not all(name in joints for name in self.names):
            return {}, self.geometry.lateral
        encoders = np.array([joints[name] for name in self.names])
        with self._lock:
            p, r = self._fk(encoders, joints.get("idx02_body_joint2", HOME["idx02_body_joint2"]))
        flat = r @ TOOL_DOWN
        pitch = max(0.0, float(np.arcsin(np.clip(flat[2, 0], -1, 1))))
        return {"lift": float(p[2]), "reach": float(p[0]) - self.geometry.tool_offset,
                "wrist_yaw": float(np.arctan2(flat[1, 0], flat[0, 0])),
                "wrist_roll": -float(np.arctan2(flat[2, 1], flat[2, 2])), "wrist_pitch": pitch}, float(p[1])

    def virtualize(self, state: dict) -> dict:
        result = super().virtualize(state)
        encoders = state.get("joints") or {}
        with self._lock:
            episode = state.get("episode")
            if episode is not None and episode != self._episode:
                self._episode = episode
                self._target = self._solution = None
                self._observed = self.home.copy()
            if all(name in encoders for name in self.names):
                self._observed = np.array([encoders[name] for name in self.names])
        joints, lateral = self._feedback(encoders)
        return {**result, "joints": {**result["joints"], **joints}, "armLateral": lateral}

    def joints_of(self, joints: dict, odometry: dict) -> dict:
        return self._feedback(joints)[0]

    def _solve(self, target: tuple[float, ...], seed: np.ndarray) -> np.ndarray | None:
        lift, reach, yaw, roll, pitch = target
        p = np.array([self.geometry.tool_offset + reach, self.geometry.lateral, lift])
        r = self.tool_rotation(yaw, roll, pitch)
        return self._solve_pose(p, r, seed, HOME["idx02_body_joint2"])

    def _solve_pose(self, p, r, seed, tilt):
        def error(q):
            pos, rot = self._fk(q, tilt)
            angles = Rotation.from_matrix(r @ rot.T).as_rotvec()
            return np.concatenate((pos - p, 0.13 * angles, 0.003 * (q - seed)))

        solution = least_squares(error, np.clip(seed, *self.bounds), bounds=self.bounds, max_nfev=42)
        residual = error(solution.x)
        if np.linalg.norm(residual[:3]) <= 0.006 and np.linalg.norm(residual[3:6]) <= 0.006:
            return solution.x
        return None

    def _home_solution(self, target: tuple[float, ...]) -> np.ndarray | None:
        return self._solve(target, self.home)

    def _static_targets(self, joints: np.ndarray, encoders: dict) -> np.ndarray:
        """Offset position servos by the static load at the desired joint configuration."""
        self.data.qpos[:] = self._home_qpos
        for name in HOME:
            self.data.qpos[self.model.joint(native_joint_name(name)).qposadr[0]] = encoders[name]
        self.data.qpos[self.qadr] = joints
        self.data.qvel[:] = 0
        mujoco.mj_forward(self.model, self.data)
        load = (self.data.qfrc_bias - self.data.qfrc_passive)[self._dofadr]
        return np.clip(joints + load / self._servo_gain, *self.bounds)

    def reachable(self, lift: float, reach: float, wrist_yaw: float = 0.0,
                  wrist_roll: float = 0.0, wrist_pitch: float = 0.0) -> bool:
        if not super().reachable(lift, reach, wrist_yaw, wrist_roll, wrist_pitch):
            return False
        with self._lock:
            return self._endpoint((lift, reach, wrist_yaw, wrist_roll, wrist_pitch)) is not None

    def pitch_for(self, lift: float, reach: float, wrist_yaw: float = 0.0,
                  wrist_roll: float = 0.0) -> float | None:
        return next((pitch for pitch in (0.22, 0.0, 0.4, 0.6)
                     if self.reachable(lift, reach, wrist_yaw, wrist_roll, pitch)), None)

    def min_lift_for(self, reach: float, wrist_pitch: float = 0.0, *,
                     wrist_yaw: float = 0.0, lo: float | None = None, hi: float | None = None) -> float | None:
        low = max(self.geometry.lift_min, lo) if lo is not None else self.geometry.lift_min
        high = min(self.geometry.lift_max, hi) if hi is not None else self.geometry.lift_max
        if low > high:
            return None
        return next((float(h) for h in np.linspace(low, high, 10)
                     if self.reachable(h, reach, wrist_yaw, wrist_pitch=wrist_pitch)), None)

    def command(self, cmd: dict) -> dict:
        out = {key: value for key, value in cmd.items() if key not in (*VIRTUAL_JOINTS, "turnOver")}
        if not any(key in cmd for key in VIRTUAL_JOINTS):
            return out
        with self._lock:
            baseline = self._target or (STOW_LIFT, STOW_REACH, 0.0, 0.0, 0.0)
            target = tuple(float(cmd.get(key, old)) for key, old in zip(VIRTUAL_JOINTS, baseline, strict=True))
            if target != self._target:
                seed = self._solution if self._solution is not None else self._observed
                solution = self._solve(target, seed)
                if solution is None:
                    solution = self._endpoint(target)
                if solution is None:
                    raise OutOfReach(f"G1 tool target lift={target[0]:.3f} reach={target[1]:.3f} has no IK solution")
                self._target, self._solution = target, solution
            out["joints"] = {**out.get("joints", {}), **dict(zip(self.names, self._solution.tolist(), strict=True))}
        return out


class AgiBotG1S0(BodyControl):
    """Direct, encoder-confirmed commands for the simulated G1's base and hands."""

    tools = (*BodyControl.tools, "body_move_base", "body_set_lift", "body_execute_rab_actions")
    _base_travel_m = 0.20
    _base_turn_rad = 0.35

    def __init__(self, model: dict, arm: AgiBotG1Arm, *, right: bool = False):
        super().__init__(model)
        self.arm = arm
        self.side = "right" if right else "left"
        self.jaw = RIGHT_JAW if right else JAW
        self.other = None if right else AgiBotG1S0(model, AgiBotG1Arm(right=True), right=True)

    def describe_arm(self) -> dict:
        return {"id": self.side, "gripper": self.arm.geometry.gripper, "poseMode": "spatial",
                "maxBaseStepM": self._base_travel_m, "maxBaseTurnRad": self._base_turn_rad}

    def describe_arms(self) -> list[dict]:
        return [self.describe_arm(), self.other.describe_arm()] if self.other else [self.describe_arm()]

    def select_arm(self, side: object) -> BodyControl:
        if side is None or side == self.side:
            return self
        if side == "right" and self.other is not None:
            return self.other
        raise ValueError("G1 arm must be 'left' or 'right'")

    def measured_pose(self, encoders: dict) -> TcpPose:
        angles = np.array([encoders[name] for name in self.arm.names])
        with self.arm._lock:
            p, r = self.arm._fk(angles, encoders["idx02_body_joint2"])
        return TcpPose(tuple(p.tolist()), tuple(quat_from_matrix(r)))

    def pose_move(self, value: object, encoders: dict) -> BodyMove:
        target = TcpPose.parse(value)
        angles = np.array([encoders[name] for name in self.arm.names])
        with self.arm._lock:
            solution = self.arm._solve_pose(np.asarray(target.position), matrix_from_quat(target.orientation),
                                            angles, encoders["idx02_body_joint2"])
            if solution is None:
                raise ValueError(f"G1 {self.side} arm cannot reach the requested TCP pose")
            # The right arm's unloaded pose error exceeds the S0 TCP tolerance without compensation.
            setpoints = self.arm._static_targets(solution, encoders) if self.side == "right" else solution
        joints = dict(zip(self.arm.names, solution.tolist(), strict=True))
        controls = dict(zip(self.arm.names, setpoints.tolist(), strict=True))

        def accept() -> None:
            with self.arm._lock:
                self.arm._observed = solution
                self.arm._target = self.arm._solution = None

        return BodyMove({"joints": controls}, joints, 0.045, target, accept)

    def gripper_move(self, action: str) -> BodyMove:
        # The simulated actuator applies closing preload past the physical jaw stop.
        encoder_target = GRIPPER_OPEN if action == "open" else self.limits[self.jaw]["lo"]
        return BodyMove({"gripper": {self.arm.geometry.gripper: action}}, {self.jaw: encoder_target}, 0.05)

    def lift_move(self, extension: object) -> BodyMove:
        lo, hi = self.limits[LIFT]["lo"], self.limits[LIFT]["hi"]
        if type(extension) not in (float, int) or not lo <= extension <= hi:
            raise ValueError(f"G1 liftM must be between {lo:g} and {hi:g} metres")
        target = {LIFT: float(extension)}

        def accept() -> None:
            with self.arm._lock:
                self.arm._target = self.arm._solution = None

        return BodyMove({"joints": target}, target, 0.008, accepted=accept)

    def base_move(self, delta: object, encoders: dict) -> BodyMove:
        if (not isinstance(delta, list) or len(delta) != 3
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in delta)):
            raise ValueError("baseDelta requires finite [forward metres, left metres, yaw radians]")
        dx, dy, turn = delta
        if math.hypot(dx, dy) > self._base_travel_m or abs(turn) > self._base_turn_rad:
            raise ValueError("G1 base step exceeds 0.20 m or 0.35 rad; use navigate for longer moves")
        x, y, yaw = (encoders[name] for name in ROOT_JOINTS)
        c, s = math.cos(yaw), math.sin(yaw)
        target = [x + c * dx - s * dy, y + s * dx + c * dy, yaw + turn]
        return BodyMove({"base": target}, dict(zip(ROOT_JOINTS, target, strict=True)), 0.018)
