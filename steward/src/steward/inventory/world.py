"""The packaged inventory MJCF running on the Steward world clock."""

from xml.etree import ElementTree

import numpy as np

from steward.inventory import OVERVIEW, ROBOT_ID, SCENE_PATH
from steward.scene.extent import Obb
from steward.scene.mjcf import EntityNames, build_mjcf
from steward.scene.schema import Entity, Link, RigidTree, SceneState, exact, pose
from steward.world.sim import EditError, WorldSim


class InventoryWorld(WorldSim):
    """Simulate the imported model and expose its bodies to the console and World State."""

    def _compile_scene(self, scene_dict: dict) -> dict:
        self.template = SceneState.from_dict(scene_dict)
        self.build = build_mjcf(self.template, timestep=self.timestep, appearance=self.appearance)
        robot_xml = ElementTree.fromstring(self.build.xml)
        room = ElementTree.parse(SCENE_PATH).getroot()
        room.remove(room.find("include[@file='robot.xml']"))
        for node in room.findall("asset/*[@file]"):
            node.set("file", str(SCENE_PATH.parent / node.attrib["file"]))
        for body in room.findall(".//body[joint]"):
            joint = body.find("joint[@type='free']")
            if joint is not None:
                joint.set("name", body.attrib["name"] + "::free")
        worldbody = room.find("worldbody")
        self._group_fixtures(worldbody)
        worldbody.extend(robot_xml.findall("worldbody/body"))
        room.find("asset").extend(robot_xml.findall("asset/*"))
        for tag in ("actuator", "contact", "equality"):
            section = robot_xml.find(tag)
            if section is not None:
                room.append(section)
        self.build.xml = ElementTree.tostring(room, encoding="unicode")
        self.model = self.build.compile()
        self.timestep = self.model.opt.timestep
        names = self.build.names[ROBOT_ID]
        bodies = [self.model.body(name).id for name in names.bodies.values()]
        self._geom_ids = {ROBOT_ID: np.flatnonzero(np.isin(self.model.geom_bodyid, bodies))}
        for i in range(1, self.model.nbody):
            body = self.model.body(i)
            if body.name.startswith("/World/Inventory/"):
                location = body.name.removeprefix("/World/Inventory/")
                eid = f"w:{location}"
                tree = RigidTree(exact("free"), [Link(body.name, location.rsplit("/", 1)[-1])])
                self.template.entities.append(Entity(eid, "object", exact("inventory-item"),
                                                     exact(pose(body.pos, body.quat)), tree))
                self.build.names[eid] = EntityNames(root_joints=[body.name + "::free"],
                                                    bodies={body.name: body.name})
                self._geom_ids[eid] = np.flatnonzero(self.model.geom_bodyid == i)
        return {}

    def _group_fixtures(self, worldbody):
        """Optionally assign fixed warehouse geoms to body names for visibility and contact ownership."""

    def entity_obb(self, entity_id: str, links: list[str] | None = None) -> Obb:
        """Bounds of the native mesh and primitive geoms in the entity root frame."""
        with self.lock:
            ids = self._geom_ids[entity_id]
            if links is not None:
                bodies = [self.model.body(self.build.names[entity_id].bodies[name]).id for name in links]
                ids = ids[np.isin(self.model.geom_bodyid[ids], bodies)]
            root = self._root_body(entity_id)
            rotation = self.data.xmat[root].reshape(3, 3)
            axes = self.data.geom_xmat[ids].reshape(-1, 3, 3)
            boxes = self.model.geom_aabb[ids]
            centers = (self.data.geom_xpos[ids] + (axes @ boxes[:, :3, None]).squeeze(-1)) @ rotation
            half = (np.abs(rotation.T @ axes) @ boxes[:, 3:, None]).squeeze(-1)
            low, high = (centers - half).min(axis=0), (centers + half).max(axis=0)
            return Obb((rotation @ ((low + high) / 2)).tolist(), self.data.xquat[root].tolist(), (high - low).tolist())

    def _render_now(self, camera, width, height, fmt="png"):
        return super()._render_now(OVERVIEW if camera == "overview" else camera, width, height, fmt)

    def _editable(self, entity_id):
        raise EditError("inventory uses a packaged MJCF with a fixed layout")

    def _rebuild(self, scene):
        raise EditError("inventory uses a packaged MJCF with a fixed layout")
