"""Isaac Sim inventory stage, running on the Kit process's main thread."""

import math
import sys
from collections import OrderedDict
from multiprocessing.connection import Connection
from pathlib import Path

import numpy as np

ROBOT_PATH = "/World/Robot"
ITEM_PREFIX = "/World/Inventory/"
OVERVIEW_EYE = (-2.8, -3.2, 2.65)
OVERVIEW_TARGET = (0, 0.2, 1.12)


class Stage:
    """Own the USD stage, PhysX views and bounded RTX render products."""

    def __init__(self, source, timestep):
        import omni.replicator.core as rep
        import omni.usd
        from isaacsim.core.api import SimulationContext
        from isaacsim.core.prims import Articulation, RigidPrim
        from isaacsim.core.utils.stage import open_stage
        from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics

        self.rep, self.gf = rep, Gf
        if not open_stage(str(source)):
            raise RuntimeError(f"Cannot open inventory USD stage: {source}")
        self.stage = omni.usd.get_context().get_stage()
        self.stage.SetEditTarget(self.stage.GetSessionLayer())
        scene = self.stage.GetPrimAtPath("/World/PhysicsScene")
        PhysxSchema.PhysxSceneAPI.Apply(scene).CreateTimeStepsPerSecondAttr(round(1 / timestep)).Set(round(1 / timestep))
        from picking import BASKET, TABLES, add_usd
        add_usd(self.stage)
        self.camera = UsdGeom.Camera.Define(self.stage, "/World/StewardCamera")
        self.transform = UsdGeom.Xformable(self.camera.GetPrim()).MakeMatrixXform()
        self.products = OrderedDict()
        self.items = sorted(str(p.GetPath()) for p in self.stage.Traverse()
                            if str(p.GetPath()).startswith(ITEM_PREFIX) and p.HasAPI(UsdPhysics.RigidBodyAPI))
        if not self.items:
            raise RuntimeError("Inventory stage has no dynamic items")
        self.timestep = timestep
        self.basket = BASKET
        self.items.append(BASKET)
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        rack_path = "/World/Static/Rack"
        fixture_prims = [self.stage.GetPrimAtPath(rack_path), *self.stage.GetPrimAtPath("/World/Bins").GetChildren()]
        fixture_prims.extend(self.stage.GetPrimAtPath(path) for path in TABLES)
        self.fixtures = {}
        for prim in fixture_prims:
            path = str(prim.GetPath())
            box = cache.ComputeWorldBound(prim).ComputeAlignedRange()
            self.fixtures[path] = (list(box.GetMidpoint()), list(box.GetSize()))
        self.bounds = {}
        self.catalog = {}
        for path in self.items:
            prim = self.stage.GetPrimAtPath(path)
            if path != BASKET:
                self.catalog[path] = prim.GetCustomDataByKey("inventory:id"), prim.GetCustomDataByKey("inventory:kind")
            film = prim.GetChild("RenderFilm")
            if film:
                # Transform the vertices before bounding the folded film. Rotating its box inflates thin bags.
                points = np.asarray(UsdGeom.Mesh(film).GetPointsAttr().Get())
                transform = np.asarray(UsdGeom.Xformable(film).GetLocalTransformation())
                local = points @ transform[:3, :3] + transform[3, :3]
                low, high = local.min(axis=0), local.max(axis=0)
                self.bounds[path] = (((low + high) / 2).tolist(), (high - low).tolist())
                continue
            box = cache.ComputeUntransformedBound(prim).ComputeAlignedRange()
            self.bounds[path] = (list(box.GetMidpoint()), list(box.GetSize()))
        transforms = UsdGeom.XformCache(Usd.TimeCode.Default())
        initial = [transforms.GetLocalToWorldTransform(self.stage.GetPrimAtPath(path)) for path in self.items]
        self.initial_positions = np.array([list(matrix.ExtractTranslation()) for matrix in initial])
        self.initial_orientations = np.array([[q.GetReal(), *q.GetImaginary()] for matrix in initial
                                             for q in (matrix.ExtractRotationQuat(),)])
        self.sim = SimulationContext(physics_dt=timestep, rendering_dt=timestep, stage_units_in_meters=1,
                                     physics_prim_path=str(scene.GetPath()))
        self.sim.initialize_physics()
        self.robot = Articulation(ROBOT_PATH)
        self.robot.initialize()
        # The collection uses one tensor view for the dynamic inventory bodies. Resolve its order against the USD paths.
        self.rigids = RigidPrim(self.items)
        self.rigids.initialize()
        link_root = ROBOT_PATH + "/split_aloha_mid_360_with_piper/split_aloha_mid_360_with_piper"
        self.links = {key: RigidPrim(f"{link_root}/{path}") for key, path in {
            "base": "base_link", "camera": "top_camera_link", "L_link6": "fl/link6", "R_link6": "fr/link6"
        }.items()}
        for view in self.links.values():
            view.initialize()
        self.indices = np.array([self.rigids.prim_paths.index(path) for path in self.items])
        self.initial_joints = self.robot.get_joint_positions().copy()
        self.targets = self.initial_joints.copy()
        self.held = set()

    def describe(self):
        return {"items": self.items, "joints": self.robot.dof_names, "bounds": self.bounds,
                "fixtures": self.fixtures, "catalog": self.catalog}

    def state(self):
        positions, orientations = self.rigids.get_world_poses(indices=self.indices)
        values = (self.robot.get_joint_positions()[0], self.robot.get_joint_velocities()[0],
                  positions, orientations, self.rigids.get_velocities(indices=self.indices))
        links = {key: [p[0].tolist(), q[0].tolist()] for key, view in self.links.items()
                 for p, q in (view.get_world_poses(),)}
        if not all(np.isfinite(value).all() for value in (*values, *(v for pose in links.values() for v in pose))):
            raise RuntimeError("PhysX returned non-finite inventory state")
        return (*values, links)

    def reset(self, targets):
        self.set_held(set())
        self.rigids.set_world_poses(self.initial_positions, self.initial_orientations, indices=self.indices)
        self.rigids.set_velocities(np.zeros((len(self.items), 6), dtype=np.float32), indices=self.indices)
        self.targets = self.initial_joints.copy()
        for index, target in targets.items():
            self.targets[0, index] = target
        self.robot.set_joint_positions(self.targets)
        self.robot.set_joint_velocities(np.zeros_like(self.targets))
        self.robot.set_joint_position_targets(self.targets)
        return self.state()

    def set_held(self, held):
        for path in held - self.held:
            index = self.indices[self.items.index(path)]
            # A held basket must still collide with its contents.
            if path == self.basket:
                self.rigids.disable_gravities(indices=[index])
            else:
                self.rigids.disable_rigid_body_physics(indices=[index])
        for path in self.held - held:
            index = self.indices[self.items.index(path)]
            if path == self.basket:
                self.rigids.enable_gravities(indices=[index])
            else:
                self.rigids.enable_rigid_body_physics(indices=[index])
            self.rigids.set_velocities(np.zeros((1, 6), dtype=np.float32), indices=[index])
        self.held = held

    def step(self, count, targets, carried):
        for index, target in targets.items():
            self.targets[0, index] = target
        if targets:
            self.robot.set_joint_position_targets(self.targets)
        self.set_held(set(carried))
        for path, pose in carried.items():
            index = self.indices[self.items.index(path)]
            if path == self.basket:
                # Drive the active body through the solver so the floor transfers motion to cargo.
                from scipy.spatial.transform import Rotation

                pos, quat = self.rigids.get_world_poses(indices=[index])
                linear = np.subtract(pose["p"], pos[0])
                target = Rotation.from_quat(np.roll(pose["q"], -1))
                current = Rotation.from_quat(np.roll(quat[0], -1))
                angular = (target * current.inv()).as_rotvec()
                velocity = np.concatenate((linear, angular)) / (count * self.timestep)
                self.rigids.set_velocities(velocity.astype(np.float32)[None], indices=[index])
                continue
            self.rigids.set_world_poses(np.array([pose["p"]]), np.array([pose["q"]]), indices=[index])
        for _ in range(count):
            self.sim.step(render=False)
        return self.state()

    def render(self, eye, target, up, fovy, width, height, rgbd=False):
        g = self.gf
        matrix = g.Matrix4d().SetLookAt(g.Vec3d(*eye), g.Vec3d(*target), g.Vec3d(*up)).GetInverse()
        self.transform.Set(matrix)
        aperture = 20.955
        self.camera.CreateVerticalApertureAttr(aperture).Set(aperture)
        self.camera.CreateHorizontalApertureAttr(aperture * width / height).Set(aperture * width / height)
        focal = aperture / (2 * math.tan(math.radians(fovy) / 2))
        self.camera.CreateFocalLengthAttr(focal).Set(focal)
        self.camera.CreateClippingRangeAttr(g.Vec2f(0.02, 100)).Set(g.Vec2f(0.02, 100))
        key = (width, height)
        if key not in self.products:
            if len(self.products) == 4:
                _, (old, annotators) = self.products.popitem(last=False)
                for annotator in annotators:
                    annotator.detach(old)
                old.destroy()
            product = self.rep.create.render_product(str(self.camera.GetPath()), (width, height))
            rgb_annotator = self.rep.AnnotatorRegistry.get_annotator("rgb")
            rgb_annotator.attach(product)
            product.hydra_texture.set_updates_enabled(False)
            self.products[key] = product, [rgb_annotator]
        self.products.move_to_end(key)
        product, annotators = self.products[key]
        if rgbd and len(annotators) == 1:
            for name in ("distance_to_image_plane", "instance_id_segmentation"):
                annotator = self.rep.AnnotatorRegistry.get_annotator(name)
                annotator.attach(product)
                annotators.append(annotator)
        product.hydra_texture.set_updates_enabled(True)
        try:
            self.rep.orchestrator.step(rt_subframes=8, delta_time=0, pause_timeline=False)
            rgb = annotators[0].get_data()[..., :3].copy()
            if rgb.shape != (height, width, 3):
                raise RuntimeError("Isaac Sim did not produce a complete RGB frame")
            if not rgbd:
                return rgb
            depth = annotators[1].get_data().copy()
            instances = annotators[2].get_data()
            return rgb, depth, instances["data"].copy(), instances["info"]["idToLabels"]
        finally:
            product.hydra_texture.set_updates_enabled(False)


def view(source):
    """Open the authored stage paused with the inventory overview camera."""
    from isaacsim import SimulationApp

    app = SimulationApp({"headless": False, "renderer": "PathTracing", "samples_per_pixel_per_frame": 4})
    try:
        from isaacsim.core.utils.stage import open_stage
        from isaacsim.core.utils.viewports import set_camera_view

        if not open_stage(source):
            raise RuntimeError(f"Cannot open inventory USD stage: {source}")
        import omni.usd
        from picking import add_usd
        stage = omni.usd.get_context().get_stage()
        stage.SetEditTarget(stage.GetSessionLayer())
        add_usd(stage)
        set_camera_view(eye=np.asarray(OVERVIEW_EYE), target=np.asarray(OVERVIEW_TARGET))
        while app.is_running():
            app.update()
    finally:
        app.close(wait_for_replicator=False)


def main():
    """Open Kit in the dedicated interpreter and serve requests over its inherited socket."""
    with Connection(int(sys.argv[1])) as connection:
        app = None
        try:
            from isaacsim import SimulationApp

            app = SimulationApp({"headless": True, "disable_viewport_updates": True,
                                 "renderer": "PathTracing", "samples_per_pixel_per_frame": 4})
            stage = Stage(Path(sys.argv[2]), float(sys.argv[3]))
            connection.send((True, stage.describe()))
            handlers = {"reset": stage.reset, "step": stage.step, "render": stage.render}
            while True:
                method, args = connection.recv()
                connection.send((True, handlers[method](*args)))
        except EOFError:
            pass  # The Steward host has closed its end of the worker connection.
        except Exception as error:
            try:
                connection.send((False, f"{type(error).__name__}: {error}"))
            except OSError:
                raise error
            raise
        finally:
            if app is not None:
                app.close(wait_for_replicator=False)


if __name__ == "__main__":
    if sys.argv[1] == "--view":
        view(sys.argv[2])
    else:
        main()
