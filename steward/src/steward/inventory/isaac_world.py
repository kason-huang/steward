"""Run inventory physics and rendering in Isaac Sim behind the existing Steward world APIs."""

import json
import logging
import math

import mujoco
import numpy as np

from steward.glrender import encode_image
from steward.inventory import ROBOT_ID
from steward.inventory.isaac_contacts import FINGER_SETTLE_S
from steward.inventory.isaac_process import TIMESTEP, IsaacError, IsaacProcess
from steward.inventory.isaac_worker import ITEM_PREFIX, OVERVIEW_EYE, OVERVIEW_TARGET
from steward.inventory.picking import BASKET, TABLES, add_mjcf
from steward.inventory.world import InventoryWorld
from steward.math3d import matrix_from_quat, pose_compose
from steward.scene.extent import Obb
from steward.scene.mjcf import EntityNames
from steward.scene.schema import Entity, Link, RigidTree, exact, pose
from steward.world.sim import _finger_joints, _npz

_LOG = logging.getLogger(__name__)

# The USD places the base at yaw +90°. Its planar joints translate along world +Y and +X respectively.
_ROOT_AXES = (("mobile_translate_y", 0.0), ("mobile_translate_x", -1.05), ("mobile_rotate", math.pi / 2))


class IsaacInventoryWorld(InventoryWorld):
    """PhysX owns the world state and RTX renders it.

    The MJCF supplies robot joints and warehouse geometry for visibility queries.
    Stock identifiers and visibility boxes come from USD. MuJoCo is never stepped.
    """

    renders_live_state = True

    def __init__(self, scene, *, python, log_path=None, **options):
        self.engine = IsaacProcess(python, log_path)
        self.bin_heights = self.engine.description["bin_heights"]
        self.failure = None
        try:
            super().__init__(scene, timestep=TIMESTEP, **options)
        except BaseException:
            self.engine.close()
            raise

    def _prepare_inventory(self, room):
        from xml.etree import ElementTree

        # The packaged MJCF has separate worldbody sections for the warehouse and stock.
        obsolete = (ITEM_PREFIX, "/World/InventoryFixtures/", "/World/Static/Rack/Beam186_17/")
        for section in room.findall("worldbody"):
            for node in list(section):
                if node.get("name", "").startswith(obsolete):
                    section.remove(node)
        worldbody = room.find("worldbody")
        add_mjcf(worldbody)
        for path, (center, size) in self.engine.description["bounds"].items():
            if path == BASKET:
                continue
            body = ElementTree.SubElement(worldbody, "body", name=path)
            ElementTree.SubElement(body, "joint", type="free", name=path + "::free")
            ElementTree.SubElement(body, "geom", type="box", name=path + "/visibility", contype="0", conaffinity="0",
                                   pos=" ".join(map(str, center)), size=" ".join(str(x / 2) for x in size))
        for path in self.engine.description["fixtures"]:
            geoms = [geom for geom in worldbody.findall("geom")
                     if geom.get("name", "").startswith(path + "/")]
            if not geoms:
                raise IsaacError(f"Inventory fixture has no visibility geometry: {path}")
            body = ElementTree.SubElement(worldbody, "body", name=path)
            for geom in geoms:
                worldbody.remove(geom)
                body.append(geom)

    def _compile_scene(self, scene):
        slots = super()._compile_scene(scene)
        self.timestep = TIMESTEP
        self._fixture_bounds = {}
        self._inventory_appearance = {}
        eid = "w:order-basket"
        basket = Link(BASKET, "basket", affordances=[exact(a) for a in ("graspable", "container", "pourable")])
        tree = RigidTree(exact("free"), [basket])
        body = self.model.body(BASKET)
        self.template.entities.append(Entity(eid, "object", exact("box"), exact(pose(body.pos, body.quat)), tree))
        self.build.names[eid] = EntityNames(root_joints=[BASKET + "::free"], bodies={BASKET: BASKET})
        self._geom_ids[eid] = np.flatnonzero(self.model.geom_bodyid == body.id)
        self._inventory_appearance[eid] = "orange", 1.0
        for path, (center, size) in self.engine.description["fixtures"].items():
            is_rack = path == "/World/Static/Rack"
            category = "storage-rack" if is_rack else "storage-bin"
            eid = "w:rack" if is_rack else "w:bin/" + path.rsplit("/", 1)[-1]
            if path in TABLES:
                category = "table"
                eid = "w:" + path.split("/")[-1].replace("_", "-")
            self._fixture_bounds[eid] = Obb(center, [1.0, 0.0, 0.0, 0.0], size)
            self._inventory_appearance[eid] = "gray" if is_rack else "green", 1.0
            if path in TABLES:
                self._inventory_appearance[eid] = ("blue" if TABLES[path] > 0 else "brown"), 1.0
            affordances = []
            if path in TABLES:
                affordances = [exact("support-surface")]
            elif category == "storage-bin":
                affordances = [exact("container"), exact("receptacle")]
            link = Link(path, category, affordances=affordances)
            self.template.entities.append(Entity(eid, "object", exact(category),
                                                 exact(pose(center)), RigidTree(exact("fixed"), [link])))
            self.build.names[eid] = EntityNames(bodies={path: path})
        for path, (asset, kind) in self.engine.description["catalog"].items():
            if not isinstance(asset, str) or not asset or kind not in ("cable_bag", "carton"):
                raise IsaacError(f"Inventory item has no known catalog label: {path}")
            eid = "w:" + path.removeprefix(ITEM_PREFIX)
            category = asset.replace("_", "-")
            if kind == "cable_bag":
                category += "-cable-bag"
            self.template.entity(eid).category = exact(category)
            self._inventory_appearance[eid] = ("brown" if kind == "carton" else "clear", 1.0)
        return slots

    def _appearance(self, ent, links):
        # Cable bags have transparent film but their contents are still visible to the ideal detector.
        if ent.id in self._inventory_appearance:
            return self._inventory_appearance[ent.id]
        return super()._appearance(ent, links)

    def _load(self, scene):
        super()._load(scene)
        description = self.engine.description
        self._item_paths = {entity.id: self.build.names[entity.id].root_joints[0].removesuffix("::free")
                            for entity in self.template.entities if entity.rigid.root.value == "free"}
        items = description["items"]
        if set(self._item_paths.values()) != set(items):
            raise IsaacError("Inventory USD and Steward must describe the same item identifiers")
        self._items = []
        for path in items:
            eid = "w:" + path.removeprefix(ITEM_PREFIX)
            joint = self.model.joint(path + "::free")
            self._items.append((eid, int(joint.qposadr[0]), int(joint.dofadr[0])))
        self._bounds = {eid: description["bounds"][path] for eid, path in self._item_paths.items()}
        names = self.build.names[ROBOT_ID]
        usd_joints = {key: key.replace("L_joint", "fl_joint").replace("R_joint", "fr_joint")
                      for key in names.joints}
        usd_joints["lift"] = "lifting_joint"
        mappings = [(key, name, usd_joints[key], 0.0) for key, name in names.joints.items()]
        for key, name, (native, offset) in zip(("root_x", "root_y", "root_yaw"), names.root_joints,
                                               _ROOT_AXES, strict=True):
            mappings.append((key, name, native, offset))
        indices = {name: index for index, name in enumerate(description["joints"])}
        self._joints = []
        self._actuators = {}
        initial = {}
        for key, joint_name, native, offset in mappings:
            joint = self.model.joint(joint_name)
            qp, qv = int(joint.qposadr[0]), int(joint.dofadr[0])
            index = indices[native]
            self._joints.append((index, qp, qv, offset))
            initial[index] = float(self.data.qpos[qp]) - offset
            if key in names.actuators:
                self._actuators[names.actuators[key]] = index, offset
        self._item_ids = {path: eid for eid, path in self._item_paths.items()}
        self._native_indices = indices
        self._pending = {}
        self._sync(self._call("reset", initial))
        self._odometry_tracks.clear()
        self._advance_odometry()

    def _call(self, method, *args):
        if self.failure is not None:
            raise self.failure
        try:
            return self.engine.call(method, *args)
        except IsaacError as error:
            self.failure = error
            self._pinches = {}
            self.paused = True
            self._running = False
            with self._clock:
                self._clock.notify_all()
            _LOG.error("%s", error)
            raise

    def _sync(self, state):
        q, qd, positions, orientations, velocities, links, contacts = state
        self._pinches = contacts
        self._link_poses = {name: {"p": p, "q": quat} for name, (p, quat) in links.items()}
        for index, qp, qv, offset in self._joints:
            self.data.qpos[qp], self.data.qvel[qv] = q[index] + offset, qd[index]
        for (_, qp, qv), pos, quat, velocity in zip(self._items, positions, orientations, velocities, strict=True):
            self.data.qpos[qp:qp + 3], self.data.qpos[qp + 3:qp + 7] = pos, quat
            self.data.qvel[qv:qv + 3] = velocity[:3]
            self.data.qvel[qv + 3:qv + 6] = matrix_from_quat(quat).T @ velocity[3:]
        mujoco.mj_kinematics(self.model, self.data)

    def _loop(self):
        try:
            super()._loop()
        except IsaacError:
            # The failed worker was disposed by _call. Status retains its error for the operator.
            return

    def stop(self):
        super().stop()
        with self.lock:
            self.engine.close()

    def status(self):
        with self.lock:
            result = super().status() | {"simulator": "isaac-sim"}
            for robot in result["robots"].values():
                self._contact_feedback(robot, entity_ids=True)
            if self.failure is not None:
                result["error"] = str(self.failure)
            return result

    def _wait_due(self, step, hold, epoch, end):
        super()._wait_due(step, hold, epoch, end)
        if self.failure is not None:
            raise self.failure

    def _set_ctrl(self, actuator, value):
        super()._set_ctrl(actuator, value)
        aid = self.model.actuator(actuator).id
        index, offset = self._actuators[actuator]
        self._pending[index] = float(self.data.ctrl[aid]) - offset

    def command(self, robot_id, cmd):
        with self.lock:
            if self.failure is not None:
                raise self.failure
            return super().command(robot_id, cmd)

    def _try_attach(self, rs, g, gripper_link):
        """Isaac infers a grasp from finger contacts after closing."""

    def _set_fingers(self, rs, gripper_link, closed):
        for name, shut, opened in _finger_joints(self.template.entity(rs.entity_id), gripper_link):
            native = name.replace("L_joint", "fl_joint").replace("R_joint", "fr_joint")
            self._pending[self._native_indices[native]] = shut if closed else opened

    def _contact_feedback(self, frame, *, entity_ids=False):
        for link, grip in frame["grippers"].items():
            pinch = self._pinches.get(link)
            # Report a load during opening until the measured bilateral contact ends.
            grip["fingerSettleS"] = FINGER_SETTLE_S
            grip["holding"] = (self._item_ids[pinch["path"]] if pinch else None) if entity_ids else bool(pinch)
            grip["contactForcesN"] = pinch["contactForcesN"] if pinch else [0.0, 0.0]
            grip["otherContactN"] = pinch["otherContactN"] if pinch else 0.0
        held = next((grip["holding"] for grip in frame["grippers"].values() if grip["holding"]), None)
        if entity_ids:
            frame["holding"] = held
        elif "gripper" in frame:
            frame["gripper"]["holding"] = bool(held)
        return frame

    def sensors(self, robot_id):
        with self.lock:
            return self._contact_feedback(super().sensors(robot_id))

    def proprioception(self, robot_id):
        with self.lock:
            return self._contact_feedback(super().proprioception(robot_id))

    def step(self, n=1):
        with self.lock:
            while n:
                count = 1 if self._step_listeners or self.perception.odom_scale_error or self.perception.odom_yaw_drift_per_m else n
                state = self._call("step", count, self._pending)
                self._pending.clear()
                self._sync(state)
                self.step_count += count
                self.data.time = self.step_count * self.timestep
                self._advance_odometry()
                for listener in tuple(self._step_listeners):
                    listener()
                n -= count

    def _start_goal(self, goal):
        # Inventory has neither a cleaning task nor a world goal.
        self._goal = self._episode_goal = None

    def gripper_pose(self, robot_id, gripper_link=None):
        robot = self._robot(robot_id)
        return self._link_poses[gripper_link or self._sole_gripper(robot)]

    def camera_pose(self, robot_id, sensor_id=None):
        cameras = self.robot_cameras(robot_id)
        sensor = cameras[0] if sensor_id is None else next((s for s in cameras if s["id"] == sensor_id), None)
        if sensor is None:
            raise KeyError(f"robot {robot_id} has no sensor {sensor_id!r}")
        return pose_compose(self._link_poses["camera"], sensor["mount"]), sensor

    @staticmethod
    def _item_obb(value, bounds):
        center, size = bounds
        shift = matrix_from_quat(value["q"]) @ center
        return Obb((shift + value["p"]).tolist(), value["q"], size)

    def entity_obb(self, entity_id, links=None):
        if entity_id in self._fixture_bounds:
            return self._fixture_bounds[entity_id]
        if entity_id not in self._bounds:
            return super().entity_obb(entity_id, links)
        with self.lock:
            return self._item_obb(self._entity_pose(entity_id), self._bounds[entity_id])

    def console_snapshot(self):
        """Copy one physics tick without waiting behind a render for every item."""
        with self.lock:
            status = self.status()
            goal = self.goal_progress()
            # _entity_pose returns detached lists. Keep the matching local bounds
            # even if a reset replaces the model while the boxes are being built.
            items = {eid: (self._entity_pose(eid), bounds) for eid, bounds in self._bounds.items()}
            boxes = {ent.id: self.entity_obb(ent.id) for ent in self.template.entities if ent.id not in items}
        boxes.update((eid, self._item_obb(value, bounds)) for eid, (value, bounds) in items.items())
        return status, goal, boxes

    @property
    def free_camera_fovy(self):
        # Match the reference overview's 32 mm lens and 24 mm vertical aperture.
        return math.degrees(2 * math.atan(24 / 64))

    @property
    def overview_view(self):
        eye_to_target = np.subtract(OVERVIEW_TARGET, OVERVIEW_EYE)
        dx, dy, dz = eye_to_target
        return {"lookat": list(OVERVIEW_TARGET), "distance": float(np.linalg.norm(eye_to_target)),
                "azimuth": math.degrees(math.atan2(dy, dx)),
                "elevation": math.degrees(math.atan2(dz, math.hypot(dx, dy)))}

    def _render_rgb(self, camera, width, height):
        fovy = self.free_camera_fovy
        up = [0., 0., 1.]
        if isinstance(camera, dict):
            az, el = (math.radians(float(camera[k])) for k in ("azimuth", "elevation"))
            target = np.array(camera["lookat"], dtype=float)
            direction = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
            eye = (target - direction * float(camera["distance"])).tolist()
            target = target.tolist()
            up = [-math.sin(el) * math.cos(az), -math.sin(el) * math.sin(az), math.cos(el)]
        elif camera == "overview":
            eye, target = OVERVIEW_EYE, OVERVIEW_TARGET
        else:
            sensor_id = next((key for key, name in self.build.names[ROBOT_ID].cameras.items() if name == camera), None)
            if sensor_id is None:
                raise KeyError(f"Unknown inventory camera: {camera}")
            return self.sensor_rgb(ROBOT_ID, sensor_id, width, height)
        return self._pixels(eye, target, up, fovy, width, height)

    def _pixels(self, eye, target, up, fovy, width, height, rgbd=False):
        if not (0 < width <= 2048 and 0 < height <= 2048):
            raise ValueError("Isaac Sim image dimensions must be within 2048 × 2048")
        if not all(math.isfinite(v) for v in (*eye, *target, *up, fovy)):
            raise ValueError("Isaac Sim camera coordinates must be finite")
        return self._call("render", eye, target, up, fovy, width, height, rgbd)

    def _sensor_pixels(self, robot_id, sensor_id, width, height, rgbd=False):
        camera, sensor = self.camera_pose(robot_id, sensor_id)
        eye = np.asarray(camera["p"])
        rot = matrix_from_quat(camera["q"])
        return self._pixels(eye.tolist(), (eye + rot[:, 0]).tolist(), rot[:, 2].tolist(),
                            sensor["intrinsics"]["fovy"], width, height, rgbd)

    def sensor_rgb(self, robot_id, sensor_id, width, height):
        """Render a frame at the current PhysX state through the calibrated sensor mount."""
        with self.lock:
            return self._sensor_pixels(robot_id, sensor_id, width, height)

    def render(self, camera, width=640, height=480, timeout=10.0, fmt="png"):
        with self.lock:
            return encode_image(self._render_rgb(camera, width, height), fmt)

    def _rgbd_render(self, robot_id, sensor_id=None, timeout=10.0):
        with self.lock:
            header = self.sensors(robot_id)
            header.pop("imaging", None)
            header.pop("detections", None)
            _, sensor = self.camera_pose(robot_id, sensor_id)
            intrinsics = sensor["intrinsics"]
            rgb, depth, ids, labels = self._sensor_pixels(robot_id, sensor["id"], intrinsics["width"],
                                                          intrinsics["height"], True)
            rng = self._sensor_rng(robot_id, f"rgbd/{sensor['id']}")
            parts = np.full(ids.shape, -1, dtype=np.int32)
            transparent = np.zeros(ids.shape, dtype=bool)
            index = {path: i for i, path in enumerate(self._item_paths.values())}
            for raw, path in labels.items():
                if not isinstance(path, str) or not path.startswith(ITEM_PREFIX):
                    continue
                item = "/".join(path.split("/")[:5])
                if item in index:
                    hit = ids == int(raw)
                    parts[hit] = index[item]
                    if path.rsplit("/", 1)[-1].startswith(("Film", "RenderFilm", "OpenFilm")):
                        transparent |= hit
            masks = {"mask": self._anonymous_masks(parts, rng)} if self.perception.masks else {}
            depth = np.where(np.isfinite(depth), depth, 0)
            return _npz({"camera": np.array(sensor["id"]), "rgb": rgb,
                         "depth": self._noisy_depth(depth, transparent, rng),
                         "fovy": np.float32(intrinsics["fovy"]), "header": np.array(json.dumps(header)), **masks})
