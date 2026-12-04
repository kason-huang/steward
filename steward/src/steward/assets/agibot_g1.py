"""Prepared native MJCF and scene metadata for the AgiBot G1 kitchen body."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from zipfile import BadZipFile

import mujoco
import numpy as np

from steward.assets.generators import TEMPLATE_ID
from steward.math3d import matrix_from_quat, pose_compose, quat_from_axis_angle, quat_from_matrix
from steward.scene.schema import Entity, Joint, Link, RigidTree, exact, pose, primitive

BODY_ID = "agibot-g1"
MODEL_FILE = "steward-agibot-g1.xml"
ARCHIVE_ENV = "STEWARD_AGIBOT_G1_MJCF"
_WHEEL_MODELS = Path(__file__).resolve().with_name(BODY_ID)
_CHECKOUT_MODELS = Path(__file__).resolve().parents[3] / "assets" / BODY_ID
_DEFAULT_ARCHIVE = (_WHEEL_MODELS if _WHEEL_MODELS.is_dir() else _CHECKOUT_MODELS) / "g1.zip"
NATIVE_ROOT = "/G01/base_link"
ROOT_JOINTS = ("base_x", "base_y", "base_yaw")
ROOT_CONTROLS = ("root_x", "root_y", "root_yaw")
TIMESTEP = 0.0005
BASE_CLEARANCE = 0.003  # The base mesh extends 1.4 mm below its floor-level origin.
LIFT = "idx01_body_joint1"
ARM_JOINTS = tuple(f"idx{20 + i}_arm_l_joint{i}" for i in range(1, 8))
RIGHT_ARM_JOINTS = tuple(f"idx{60 + i}_arm_r_joint{i}" for i in range(1, 8))
JAW = "idx41_gripper_l_outer_joint1"
RIGHT_JAW = "idx81_gripper_r_outer_joint1"
GRIPPER = "steward_left_tcp"
RIGHT_GRIPPER = "steward_right_tcp"
FINGERS = ("gripper_l_inner_link4", "gripper_l_outer_link4")
RIGHT_FINGERS = ("gripper_r_inner_link4", "gripper_r_outer_link4")
CAMERA = "head_camera"
WRIST_CAMERAS = {"left": "L_wrist_camera", "right": "R_wrist_camera"}
GRIPPER_OPEN = 0.785398
GRIPPER_CLOSED = -0.10  # Limited closing preload against the native joint stop.
# RobotAgentBench G1_omnipicker/robot.usda camera transforms and OpenCV pinhole intrinsics.
RAB_CAMS = {
    "head": ("head_link2", (0.0858, -0.04119, 0), (0, 0.7071067812, 0, -0.7071067812),
             (1280, 800), (646, 646, 640, 400)),
    "left": ("gripper_l_base_link", (-0.075933761, 0.009, 0.0205),
             (0.142199269, 0.686838304, -0.698931736, -0.139738832),
             (848, 480), (433.96704, 433.44678, 424.9142, 241.96855)),
    "right": ("gripper_r_base_link", (0.07593, -0.009, 0.021),
              (-0.139738832, -0.698931736, -0.686838304, -0.142199269),
              (848, 480), (433.73813, 433.21445, 425.91937, 236.6513)),
}
# The right arm and head use recorded source pose 042. The left arm starts above the worktop.
HOME = {
    LIFT: 0.55, "idx02_body_joint2": 0.2618,
    "idx11_head_joint1": 0.0, "idx12_head_joint2": 0.436329,
    **dict(zip(ARM_JOINTS, (-1.30290, 0.96685, 0.84515, -1.79654, 1.94022, 2.02802, -0.94568), strict=True)),
    **dict(zip(RIGHT_ARM_JOINTS, (1.073699, -0.611476, -0.280692, 1.285297, -0.730429, -1.481055, 0.187509), strict=True)),
    JAW: GRIPPER_OPEN, "idx31_gripper_l_inner_joint1": -GRIPPER_OPEN,
    RIGHT_JAW: GRIPPER_OPEN, "idx71_gripper_r_inner_joint1": -GRIPPER_OPEN,
}


def camera_sensor() -> dict:
    """Describe the downward RGB-D survey camera in base coordinates."""
    return {"id": CAMERA, "kind": "rgbd", "mount": pose([0.43, 0, 1.78], quat_from_axis_angle([0, 1, 0], 0.57)),
            "intrinsics": {"width": 960, "height": 720, "fovy": 65.0}}


def _path() -> Path:
    path = Path(os.environ.get(ARCHIVE_ENV, str(_DEFAULT_ARCHIVE))).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"G1 MJCF archive does not exist: {path}. Restore the bundled model or set {ARCHIVE_ENV}.")
    return path


def wrist_sensor(arm: str) -> dict:
    """RGB-D sensor in its native wrist link frame, using the centered Ego projection."""
    _, position, rotation, (width, height), (_, fy, _, _) = RAB_CAMS[arm]
    axes = np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]])
    return {"id": WRIST_CAMERAS[arm], "kind": "rgbd",
            "mount": pose(position, quat_from_matrix(matrix_from_quat(rotation) @ axes.T)),
            "intrinsics": {"width": width, "height": height, "fovy": float(np.degrees(2 * np.arctan(height / (2 * fy))))},
            "onDemand": True, "renderNearM": 0.02}


def restore_wrist_cameras(entity: Entity) -> None:
    """Register the native wrist sensors on saved G1 assets from before their exposure."""
    for arm in WRIST_CAMERAS:
        link = entity.rigid.link(RAB_CAMS[arm][0])
        sensor = wrist_sensor(arm)
        if not any(existing["id"] == sensor["id"] for existing in link.sensors):
            link.sensors.append(sensor)


@lru_cache(maxsize=2)
def _load(path: Path, revision: int) -> tuple[bytes, mujoco.MjModel]:
    try:
        spec = mujoco.MjSpec.from_zip(str(path))
        sensor = camera_sensor()
        mount = sensor["mount"]
        axes = matrix_from_quat(mount["q"]) @ np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]])
        camera = spec.camera(CAMERA) or spec.body(NATIVE_ROOT).add_camera(name=CAMERA)
        camera.pos, camera.quat, camera.fovy = mount["p"], quat_from_matrix(axes), sensor["intrinsics"]["fovy"]
        for key, (link, pos, quat, (width, height), (fx, fy, cx, cy)) in RAB_CAMS.items():
            spec.body(f"/G01/{link}").add_camera(
                name=f"rab_{key}", pos=pos, quat=quat, resolution=(width, height), sensor_size=(1, height / width),
                focal_pixel=(fx, fy), principal_pixel=(cx - width / 2, height / 2 - cy))
        for arm in WRIST_CAMERAS:
            link, pos, quat, _, _ = RAB_CAMS[arm]
            sensor = wrist_sensor(arm)
            spec.body(f"/G01/{link}").add_camera(
                name=sensor["id"], pos=pos, quat=quat, fovy=sensor["intrinsics"]["fovy"])
        # TCP at the calibrated native pad contact height.
        spec.body(GRIPPER).pos = [0.020, 0, 0.025]
        right_tcp = spec.body(RIGHT_GRIPPER) or spec.body("/G01/gripper_r_center_link").add_body(name=RIGHT_GRIPPER)
        right_tcp.pos = [0.020, 0, 0.025]
        for body in spec.bodies:
            if body.name.startswith("/G01/") and not body.name.startswith("/G01/gripper_"):
                body.gravcomp = 0.8
        model = spec.compile()
        model.body(NATIVE_ROOT)
        model.body(GRIPPER)
        model.camera(CAMERA)
        for name in (*FINGERS, *RIGHT_FINGERS):
            model.body(f"/G01/{name}")
        for name in (*ROOT_JOINTS, *ARM_JOINTS, *RIGHT_ARM_JOINTS, LIFT, JAW, RIGHT_JAW):
            model.joint(name if name in ROOT_JOINTS else f"/G01/joints/{name}")
        for name in (*ROOT_CONTROLS, *(joint for joint in HOME if "inner_joint" not in joint)):
            model.actuator(name)
        if sum(model.eq_type == mujoco.mjtEq.mjEQ_CONNECT) != 4:
            raise ValueError("expected four gripper connect constraints")
        return spec.to_xml().encode(), model
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        raise ValueError(f"Cannot load G1 MJCF archive {path}: {exc}") from exc


def native_model() -> tuple[bytes, mujoco.MjModel]:
    """Read the local attachable XML and its compiled model."""
    path = _path()
    return _load(path, path.stat().st_mtime_ns)


def native_body_name(link: str) -> str:
    """Map a Steward link to its unprefixed native name."""
    return link if link in (GRIPPER, RIGHT_GRIPPER) else f"/G01/{'base_link' if link == 'base' else link}"


def native_joint_name(joint: str) -> str:
    """Map a native scalar joint ID to the name used in MJCF."""
    return f"/G01/joints/{joint}"


def g1_entity() -> Entity:
    """Describe the attached links and joints used by the world and Ego runtime."""
    _, model = native_model()
    names = ["world", "base", *(model.body(i).name.rsplit("/", 1)[-1] for i in range(2, model.nbody))]
    links, joints = [], []
    for body, name in enumerate(names[1:], 1):
        collision = [
            primitive("box", 2 * model.geom_aabb[g, 3:],
                      pose_compose(pose(model.geom_pos[g], model.geom_quat[g]), pose(model.geom_aabb[g, :3])))
            for g in range(model.body_geomadr[body], model.body_geomadr[body] + model.body_geomnum[body])
            if model.geom_contype[g] or model.geom_conaffinity[g]
        ]
        link = Link(name, name, geometry={"collision": collision})
        links.append(link)
        if name == "base":
            # The planner reads a base-centred footprint from the first collision primitive.
            corners = []
            for geom in collision:
                center = np.asarray(geom["pose"]["p"])
                radii = np.abs(matrix_from_quat(geom["pose"]["q"])) @ (np.asarray(geom["size"]) / 2)
                corners.append((center - radii, center + radii))
            low, high = np.min([a for a, _ in corners], axis=0), np.max([b for _, b in corners], axis=0)
            width, depth = 2 * np.maximum(abs(low[:2]), abs(high[:2]))
            link.geometry["collision"] = [primitive("box", [width, depth, high[2] - low[2]],
                                                     pose([0, 0, (low[2] + high[2]) / 2]))]
            link.sensors = [camera_sensor()]
            continue
        if name in (GRIPPER, RIGHT_GRIPPER):
            jaw = JAW if name == GRIPPER else RIGHT_JAW
            link.affordances = [exact("grasp-point"), exact({"finger-targets": {jaw: [GRIPPER_CLOSED, GRIPPER_OPEN]}})]
        parent = names[model.body_parentid[body]]
        origin = exact(pose(model.body_pos[body], model.body_quat[body]))
        if not model.body_jntnum[body]:
            joints.append(Joint(f"{name}-mount", parent, name, exact("fixed"), origin, exact([]), exact([])))
            continue
        joint = model.joint(model.body_jntadr[body])
        short = joint.name.rsplit("/", 1)[-1]
        kind = "prismatic" if model.jnt_type[joint.id] == mujoco.mjtJoint.mjJNT_SLIDE else "revolute"
        joints.append(Joint(short, parent, name, exact(kind), origin, exact([HOME.get(short, 0.0)]),
                            exact([0.0]), anchor=exact(joint.pos.tolist()), axis=exact(joint.axis.tolist()),
                            limits=exact(dict(zip(("lo", "hi"), joint.range.tolist(), strict=True))),
                            actuator={"kind": "position"} if short in HOME and "inner_joint" not in short else None))
    entity = Entity(TEMPLATE_ID, "robot", exact(BODY_ID), exact(pose()),
                    body=RigidTree(exact("planar"), links, joints), asset={"id": BODY_ID},
                    state_vars={"gripper": exact("open")})
    restore_wrist_cameras(entity)
    return entity


def restore_right_tcp(entity: Entity) -> None:
    """Add the right TCP link to older saved G1 scenes without replacing their joint settings."""
    if any(link.id == RIGHT_GRIPPER for link in entity.rigid.links):
        return
    template = g1_entity().rigid
    entity.rigid.links.append(template.link(RIGHT_GRIPPER))
    entity.rigid.joints.append(next(joint for joint in template.joints if joint.child == RIGHT_GRIPPER))
