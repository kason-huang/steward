"""Single-threaded OpenGL ownership for native PandaOmron observations."""

from concurrent.futures import ThreadPoolExecutor

import mujoco
import numpy as np

from steward.glrender import close_renderer
from steward.world.pandaomron_observation import policy_state


class PolicyCamera:
    """One renderer per sensor size, reused by the robot's HTTP request threads.

    WorldSim holds its lock for the read and for teardown. Only the GL worker uses
    the renderer, and it never tries to reacquire the simulation lock.
    """

    def __init__(self):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="policy-camera")
        self.renderers = {}
        self.options = mujoco.MjvOption()
        self.options.geomgroup[0] = 0  # RoboSuite excludes collision geometry from RGB.

    def read(self, sim, robot_id, cameras, state):
        sensors = {c["id"]: c["intrinsics"] for c in sim.robot_cameras(robot_id)}
        if (not isinstance(cameras, list) or any(not isinstance(c, str) or c not in sensors for c in cameras)
                or len(cameras) != len(set(cameras))):
            raise ValueError("Expected distinct camera IDs belonging to this robot")
        if type(state) is not bool or not (state or cameras):
            raise ValueError("Request cameras or a state vector")
        frame = {"episode": sim.episode, "stamp": sim.time, "images": {}}
        if state:
            frame["state"] = np.asarray(policy_state(sim.data), dtype=np.float32)
        if cameras:
            frame["images"] = self.worker.submit(self._render, sim, robot_id, cameras, sensors).result()
        return frame

    def _render(self, sim, robot_id, cameras, sensors):
        images = {}
        for camera in cameras:
            sensor = sensors[camera]
            size = (sensor["height"], sensor["width"])
            if size not in self.renderers:
                self.renderers[size] = mujoco.Renderer(sim.model, *size, max_geom=max(10000, sim.model.ngeom + 100))
            renderer = self.renderers[size]
            renderer.update_scene(sim.data, camera=sim.robot_camera_name(robot_id, camera), scene_option=self.options)
            images[camera] = renderer.render()
        return images

    def close(self):
        try:
            for renderer in self.renderers.values():
                self.worker.submit(close_renderer, renderer).result()
        finally:
            self.worker.shutdown()
            self.renderers.clear()
