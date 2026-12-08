"""Read-only MuJoCo Studio streams for local world and robot camera previews."""

from __future__ import annotations

import copy
import logging
import socket
import time
import zlib
from typing import TYPE_CHECKING

import mujoco
import numpy as np

from steward.glrender import free_camera
from steward.net import HttpError
from steward.world.sim import HIDDEN_GROUP

if TYPE_CHECKING:
    from mujoco.studio.web import web_server

    from steward.world.sim import WorldSim

_LOG = logging.getLogger(__name__)
_FRAME_INTERVAL = 1 / 20
_STATE_SPEC = int(mujoco.mjtState.mjSTATE_INTEGRATION)
_COLLISION_BOX_COLOR = np.array([0.1, 0.85, 1.0, 1.0], dtype=np.float32)


class StudioWorldView:
    """Publish snapshots from WorldSim on the host thread without advancing physics."""

    def __init__(self) -> None:
        self._server: web_server.WebServer | None = None
        self._source: mujoco.MjModel | None = None
        self._model: mujoco.MjModel | None = None
        self._body_poses: tuple[bytes, bytes] | None = None
        self._hidden: tuple[int, ...] = ()
        self.collision_box_entity: str | None = None
        self._robot_camera: tuple[str, str] | None = None
        self._camera_generation = 0
        self._crc = 0
        self._next_frame = 0.0

    def start(self, sim: WorldSim, camera: dict | None, *, robot_camera: tuple[str, str] | None = None) -> str:
        """Start the loopback renderer on demand and return its browser URL."""
        try:
            import mujoco_studio_wasm  # noqa: F401 - the viewer serves this wheel's assets
            from mujoco.studio.web import headless_ui, web_server
        except ImportError as exc:
            raise HttpError(503, "Studio 3D requires MuJoCo Studio and its Web Viewer for MuJoCo 4.0.1") from exc

        listener = None
        try:
            if robot_camera != self._robot_camera:
                self._robot_camera = robot_camera
                self._camera_generation += 1
            if self._server is None:
                listener = socket.socket()
                listener.bind(("127.0.0.1", 0))
                # A read-only camera needs the controller handshake. Studio's spectator
                # defaults to a free camera. The host draws no UI and consumes no input.
                ui = headless_ui.HeadlessUi("Steward robot camera") if robot_camera is not None else None
                self._server = web_server.WebServer(http_sock=listener, ui=ui)
                if not self._server.static_files_dir:
                    raise RuntimeError("MuJoCo Studio Web Viewer files are missing")
            self._publish(sim, camera, refresh_cutaway=True)
            if listener is not None:
                listener.listen()
                self._server.start()
        except Exception as exc:
            self.close()
            if listener is not None:
                listener.close()
            _LOG.exception("Could not start the World State Studio viewer")
            raise HttpError(503, "Could not start the local Studio 3D viewer") from exc
        return self._url()

    def _url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.http_sock.getsockname()[1]}/"

    def update(self, sim: WorldSim, camera: dict | None) -> None:
        """Keep connected viewers current with the latest model and integration state."""
        server = self._server
        if server is None or not server.viewer_count:
            return
        now = time.monotonic()
        if now < self._next_frame:
            return
        self._next_frame = now + _FRAME_INTERVAL
        try:
            self._publish(sim, camera)
        except Exception:
            _LOG.exception("Could not publish the World State Studio frame")
            self.close("Steward could not update the Studio view. Switch back to the image view and retry.")

    def show_collision_boxes(self, sim: WorldSim, camera: dict | None, entity: str | None) -> int:
        self.collision_box_entity = entity
        if self._server is not None:
            return self._publish(sim, camera)
        return len(sim.entity_collision_boxes(entity)) if entity is not None else 0

    def _publish(self, sim: WorldSim, camera: dict | None, *, refresh_cutaway: bool = False) -> int:
        from mujoco.studio.web import state_payload

        server = self._server
        assert server is not None
        with sim.lock:
            source = sim.model
            fixed_id = None
            if self._robot_camera is not None:
                fixed_id = source.camera(sim.robot_camera_name(*self._robot_camera)).id
            # WCA can move fixed bodies in place and replaces the model on other scene edits.
            poses = (source.body_pos.tobytes(), source.body_quat.tobytes())
            model_changed = self._source is not source or self._body_poses != poses
            hidden = self._hidden
            if model_changed or refresh_cutaway:
                hidden = tuple(sim.cutaway_walls(camera)) if camera is not None else ()
            model_changed |= self._hidden != hidden
            if model_changed:
                self._model = copy.deepcopy(source)
                self._model.geom_group[list(hidden)] = HIDDEN_GROUP
                self._source = source
                self._body_poses = poses
                self._hidden = hidden
                if fixed_id is not None:
                    self._camera_generation += 1
            if fixed_id is not None:
                self._model.vis.global_.cameraid = fixed_id
            state = np.empty(mujoco.mj_stateSize(source, _STATE_SPEC), dtype=np.float64)
            mujoco.mj_getState(source, sim.data, state, _STATE_SPEC)
            boxes = ()
            entity = self.collision_box_entity
            if entity is not None:
                if sim.template.find(entity) is None:
                    self.collision_box_entity = None
                else:
                    ids = [g for g in sim.entity_collision_boxes(entity)
                           if g not in hidden][:state_payload.MAX_EXTRA_GEOMS]
                    boxes = zip(source.geom_size[ids], sim.data.geom_xpos[ids], sim.data.geom_xmat[ids])
        model = self._model
        assert model is not None
        if model_changed:
            bundle = state_payload.serialize_model_bundle(model)
            self._crc = zlib.crc32(bundle)
            server.update_model(bundle, self._crc)
        viewer_input = state_payload.ViewerInputState(camera_generation=self._camera_generation)
        viewer_camera = free_camera(camera) if camera is not None else mujoco.MjvCamera()
        if fixed_id is not None:
            viewer_camera.type = mujoco.mjtCamera.mjCAMERA_FIXED
            viewer_camera.fixedcamid = fixed_id
        elif camera is None:
            mujoco.mjv_defaultFreeCamera(model, viewer_camera)
        extra_geoms = []
        for size, position, rotation in boxes:
            geom = mujoco.MjvGeom()
            mujoco.mjv_initGeom(geom, mujoco.mjtGeom.mjGEOM_LINEBOX, size, position, rotation, _COLLISION_BOX_COLOR)
            geom.category = mujoco.mjtCatBit.mjCAT_DECOR
            extra_geoms.append(geom)
        payload = state_payload.serialize_state_payload(
            self._crc, _STATE_SPEC, state.tobytes(), viewer_camera, mujoco.MjvPerturb(),
            mujoco.MjvOption(), model, list(mujoco.MjvScene().flags), extra_geoms, viewer_input,
        )
        server.update_state(payload)
        return len(extra_geoms)

    def close(self, reason: str = "") -> None:
        """Close browser connections and release the copied model with the host."""
        server, self._server = self._server, None
        if server is not None:
            server.stop(reason)
            server.http_sock.close()
        self._source = self._model = None
        self._body_poses = None
        self._hidden = ()
        self.collision_box_entity = None
        self._robot_camera = None
