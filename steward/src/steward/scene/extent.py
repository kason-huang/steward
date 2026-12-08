"""Oriented bounding boxes of simulated entities, expressed in each entity's root frame.

Phase 0 perception reports an object as its oriented bounding box (OBB); the Observer measures
Ego-State error against the same OBB computed from the World State, so both sides use this
module.
"""

from __future__ import annotations

import weakref
from dataclasses import dataclass

import mujoco
import numpy as np
from scipy.spatial import ConvexHull, QhullError

from steward.math3d import quat_from_matrix
from steward.scene.mjcf import EntityNames


@dataclass
class Obb:
    center: list[float]          # world position of the box center
    quat: list[float]            # world orientation of the box (the entity root orientation)
    size: list[float]            # full extents along the box axes

    def pose(self) -> dict:
        return {"p": list(self.center), "q": list(self.quat)}


_BOX = int(mujoco.mjtGeom.mjGEOM_BOX)
_ELLIPSOID = int(mujoco.mjtGeom.mjGEOM_ELLIPSOID)
_SPHERE = int(mujoco.mjtGeom.mjGEOM_SPHERE)
_CYLINDER = int(mujoco.mjtGeom.mjGEOM_CYLINDER)
_CAPSULE = int(mujoco.mjtGeom.mjGEOM_CAPSULE)
_PLANE = int(mujoco.mjtGeom.mjGEOM_PLANE)
_MESH = int(mujoco.mjtGeom.mjGEOM_MESH)


# Mesh convex-hull vertices in the geom frame, per compiled model and mesh id. MuJoCo's geom_aabb
# is aligned with the mesh's principal inertia axes, so its rotated corners overstate the extent.
_MESH_HULLS: weakref.WeakKeyDictionary[mujoco.MjModel, dict[int, np.ndarray]] = weakref.WeakKeyDictionary()


def _mesh_hull(model: mujoco.MjModel, mesh_id: int) -> np.ndarray:
    hulls = _MESH_HULLS.setdefault(model, {})
    if mesh_id not in hulls:
        start = model.mesh_vertadr[mesh_id]
        verts = np.array(model.mesh_vert[start:start + model.mesh_vertnum[mesh_id]], dtype=float)
        try:
            hulls[mesh_id] = verts[ConvexHull(verts).vertices]
        except QhullError:
            hulls[mesh_id] = verts  # A flat or degenerate mesh has no 3D hull; all vertices bound it.
    return hulls[mesh_id]


def _geom_half_extents(model: mujoco.MjModel, gid: int) -> np.ndarray:
    gtype = int(model.geom_type[gid])
    s = model.geom_size[gid]
    if gtype in (_BOX, _ELLIPSOID):
        return np.array([s[0], s[1], s[2]])
    if gtype == _SPHERE:
        return np.array([s[0], s[0], s[0]])
    if gtype in (_CYLINDER, _CAPSULE):
        extra = s[0] if gtype == _CAPSULE else 0.0
        return np.array([s[0], s[0], s[1] + extra])
    if gtype == _PLANE:
        return np.array([s[0], s[1], 0.0])
    if gtype == _MESH:
        return model.geom_aabb[gid, 3:]
    raise ValueError(f"unsupported geom type {gtype} for bounding boxes")


def entity_body_ids(model: mujoco.MjModel, names: EntityNames, links: list[str] | None = None) -> list[int]:
    selected = names.bodies if links is None else {k: v for k, v in names.bodies.items() if k in links}
    return [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, b) for b in selected.values()]


def entity_obb(model: mujoco.MjModel, data: mujoco.MjData, names: EntityNames,
               links: list[str] | None = None, *, visible_only: bool = False) -> Obb | None:
    """Root-aligned bounds, using contact geometry for imported surfaces that have colliders."""
    body_ids = entity_body_ids(model, names, links)
    ignored = {model.geom(name).id for name in names.ignored_extent_geoms}
    contact_bounds = {mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, name)
                      for name in names.collision_extent_bodies}
    root_bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, next(iter(names.bodies.values())))
    r_root = data.xmat[root_bid].reshape(3, 3)
    p_root = data.xpos[root_bid]
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    for bid in body_ids:
        first = model.body_geomadr[bid]
        for gid in range(first, first + model.body_geomnum[bid]):
            if gid in ignored:
                continue
            if visible_only and (model.geom_group[gid] > 2 or model.geom_rgba[gid, 3] == 0):
                continue
            if bid in contact_bounds and model.geom_group[gid] == 1:
                continue
            r_g = data.geom_xmat[gid].reshape(3, 3)
            p_g = data.geom_xpos[gid]
            if bid in contact_bounds and model.geom_type[gid] == _MESH:
                mesh = model.geom_dataid[gid]
                first_vert = model.mesh_vertadr[mesh]
                verts = model.mesh_vert[first_vert:first_vert + model.mesh_vertnum[mesh]]
                # Re-project the collider vertices since MuJoCo aligns each mesh's local AABB
                # to its own axes, which need not match the entity root.
                points = verts @ (r_g.T @ r_root) + (p_g - p_root) @ r_root
                lo = np.minimum(lo, points.min(axis=0))
                hi = np.maximum(hi, points.max(axis=0))
                continue
            if model.geom_type[gid] == _MESH:
                points = (_mesh_hull(model, int(model.geom_dataid[gid])) @ r_g.T + p_g - p_root) @ r_root
                lo = np.minimum(lo, points.min(axis=0))
                hi = np.maximum(hi, points.max(axis=0))
                continue
            half = _geom_half_extents(model, gid)
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for sz in (-1, 1):
                        corner_w = p_g + r_g @ (half * np.array([sx, sy, sz]))
                        corner_r = r_root.T @ (corner_w - p_root)
                        lo = np.minimum(lo, corner_r)
                        hi = np.maximum(hi, corner_r)
    if visible_only and not np.isfinite(lo).all():
        return None
    center_r = (lo + hi) / 2.0
    center_w = p_root + r_root @ center_r
    return Obb(center=center_w.tolist(), quat=quat_from_matrix(r_root), size=(hi - lo).tolist())
