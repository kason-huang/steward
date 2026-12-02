"""Convert a local G1 Omnipicker USD into Steward's attachable native MJCF archive."""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import mujoco
import numpy as np

from steward.assets.agibot_g1 import (
    GRIPPER, GRIPPER_CLOSED, GRIPPER_OPEN, HOME, NATIVE_ROOT, ROOT_CONTROLS, ROOT_JOINTS, native_joint_name,
)

if TYPE_CHECKING:
    from pxr import Usd


def _surface_material(spec: mujoco.MjSpec, prim: Usd.Prim) -> str:
    from pxr import UsdShade

    source, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
    if not source:
        return ""
    shader, _, _ = source.ComputeSurfaceSource("mdl")
    color = shader.GetInput("diffuse_color_constant") if shader else None
    if not color or color.Get() is None:
        return ""
    name = str(source.GetPath())
    if spec.material(name) is None:
        appearance = {"name": name, "rgba": [*color.Get(), 1.0]}
        roughness = shader.GetInput("reflection_roughness_constant")
        metallic = shader.GetInput("metallic_constant")
        if roughness and roughness.Get() is not None:
            appearance["roughness"] = roughness.Get()
            appearance["shininess"] = 1.0 - roughness.Get()
            # An OmniPBR surface with no metallic input is a dielectric.
            appearance["metallic"] = 0.0
        if metallic and metallic.Get() is not None:
            appearance["metallic"] = metallic.Get()
        spec.add_material(**appearance)
    return name


def _restore_appearance(stage: Usd.Stage, spec: mujoco.MjSpec) -> None:
    """Transfer G1's opaque OmniPBR colours and material subsets into visual MJCF geoms."""
    from pxr import UsdGeom, UsdShade

    replaced_meshes: set[str] = set()
    for geom in list(spec.geoms):
        if geom.contype or geom.conaffinity:
            # Groups 0 through 2 render by default. Group 3 leaves the collider active.
            geom.group = 3
            continue
        prim = stage.GetPrimAtPath(geom.name)
        if not prim or not prim.IsA(UsdGeom.Mesh):
            continue
        geom.group = 1
        material = _surface_material(spec, prim) or geom.material
        subsets = UsdShade.MaterialBindingAPI(prim).GetMaterialBindSubsets()
        if not subsets:
            geom.material = material
            continue
        mesh = spec.mesh(geom.meshname)
        faces = np.asarray(mesh.userface).reshape(-1, 3)
        usd_mesh = UsdGeom.Mesh(prim)
        if (not all(count == 3 for count in usd_mesh.GetFaceVertexCountsAttr().Get())
                or not np.array_equal(faces.ravel(), usd_mesh.GetFaceVertexIndicesAttr().Get())):
            raise ValueError(f"G1 material subsets require the original triangle ordering: {geom.name}")
        vertices = np.asarray(mesh.uservert).reshape(-1, 3)
        assigned = np.zeros(len(faces), dtype=bool)
        parts = []
        for subset in subsets:
            indices = np.asarray(subset.GetIndicesAttr().Get(), dtype=int)
            if (np.any((indices < 0) | (indices >= len(faces))) or len(np.unique(indices)) != len(indices)
                    or assigned[indices].any()):
                raise ValueError(f"Invalid G1 material face indices: {subset.GetPath()}")
            assigned[indices] = True
            parts.append((subset.GetPrim().GetName(), indices, _surface_material(spec, subset.GetPrim())))
        if not assigned.all():
            parts.append(("base-material", np.flatnonzero(~assigned), material))
        for part, indices, bound in parts:
            if not len(indices):
                continue
            name = f"{geom.name}:{part}"
            used, faces_in_part = np.unique(faces[indices].ravel(), return_inverse=True)
            spec.add_mesh(name=name, uservert=vertices[used].ravel(), userface=faces_in_part,
                          scale=mesh.scale, refpos=mesh.refpos, refquat=mesh.refquat,
                          smoothnormal=mesh.smoothnormal)
            draw = geom.parent.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_MESH, meshname=name,
                                        pos=geom.pos, quat=geom.quat, group=1, material=bound or material,
                                        contype=0, conaffinity=0, mass=0.0)
            if geom.frame is not None:
                draw.set_frame(geom.frame)
        replaced_meshes.add(geom.meshname)
        spec.delete(geom)
    remaining = {geom.meshname for geom in spec.geoms}
    for name in sorted(replaced_meshes - remaining):
        spec.delete(spec.mesh(name))


def prepare(source: Path, destination: Path) -> None:
    """Preserve the native four-bar constraints and configure MuJoCo position drives."""
    from pxr import Usd, UsdPhysics, UsdUtils

    stage = Usd.Stage.Open(str(source))
    _, _, unresolved = UsdUtils.ComputeAllDependencies(str(source))
    missing = [item for item in unresolved if not item.lower().endswith(".mdl")]
    if missing:
        raise ValueError(f"Unresolved G1 USD dependencies: {missing}")
    with TemporaryDirectory() as scratch:
        flat = str(Path(scratch) / "g1.usdc")
        stage.Flatten().Export(flat)
        spec = mujoco.MjSpec.from_file(flat)
    spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    for body in list(spec.worldbody.bodies):
        prim = stage.GetPrimAtPath(body.name)
        if prim and not prim.HasAPI(UsdPhysics.RigidBodyAPI) and not list(body.bodies) and not list(body.geoms):
            spec.delete(body)
    closures = list(spec.equalities)
    if len(closures) != 4 or any(item.type != mujoco.mjtEq.mjEQ_CONNECT for item in closures):
        raise ValueError("Expected the four G1 gripper closure constraints")
    for item in closures:
        spec.add_exclude(bodyname1=item.name1, bodyname2=item.name2)
    for prim in stage.Traverse():
        relation = prim.GetRelationship("physxMimicJoint:rotX:referenceJoint")
        if relation and relation.GetTargets():
            target, = relation.GetTargets()
            gearing = prim.GetAttribute("physxMimicJoint:rotX:gearing")
            offset = prim.GetAttribute("physxMimicJoint:rotX:offset")
            data = [-math.radians((offset.Get() if offset else None) or 0.0),
                    -float(gearing.Get() if gearing and gearing.HasAuthoredValueOpinion() else 1.0), *([0] * 9), 1]
            spec.add_equality(name=f"{prim.GetName()}_mimic", type=mujoco.mjtEq.mjEQ_JOINT,
                              objtype=mujoco.mjtObj.mjOBJ_JOINT, name1=str(prim.GetPath()), name2=str(target), data=data)
    for mesh in spec.meshes:
        mesh.usertexcoord = []
        mesh.userfacetexcoord = []
    _restore_appearance(stage, spec)
    root = spec.body(NATIVE_ROOT)
    slide = mujoco.mjtJoint.mjJNT_SLIDE
    hinge = mujoco.mjtJoint.mjJNT_HINGE
    for name, kind, axis in zip(ROOT_JOINTS, (slide, slide, hinge), ([1, 0, 0], [0, 1, 0], [0, 0, 1]), strict=True):
        root.add_joint(name=name, type=kind, axis=axis, damping=10.0)
    center = spec.body("/G01/gripper_l_center_link")
    center.add_body(name=GRIPPER)
    # Inner and outer linkage pad meshes are the physical fingers sampled by Steward.
    for geom in spec.geoms:
        if any(f"/{part}_link4/" in geom.name for part in
               ("gripper_l_inner", "gripper_l_outer", "gripper_r_inner", "gripper_r_outer")):
            geom.condim = 6
            geom.friction = [3.0, 0.2, 0.1]
    model = spec.compile()
    drives = dict(zip(ROOT_CONTROLS, ROOT_JOINTS, strict=True))
    drives.update({name: native_joint_name(name) for name in HOME if "inner_joint" not in name})
    for name, joint in drives.items():
        jid = model.joint(joint).id
        mass = max(float(model.dof_M0[model.jnt_dofadr[jid]]), 0.04)
        omega = 2 * math.pi * 8
        actuator = spec.add_actuator(name=name, target=joint, trntype=mujoco.mjtTrn.mjTRN_JOINT)
        if "gripper" in name:
            actuator.set_to_position(kp=3.0, kv=0.08)
            actuator.ctrllimited = True
            actuator.ctrlrange = [GRIPPER_CLOSED, GRIPPER_OPEN]
            actuator.forcelimited = True
            actuator.forcerange = [-0.85, 0.85]
        else:
            actuator.set_to_position(kp=mass * omega**2, kv=2 * mass * omega, inheritrange=name not in ROOT_CONTROLS)
    spec.compile()
    with TemporaryDirectory(prefix=".g1-mjcf-", dir=destination.parent) as scratch:
        archive = Path(scratch) / "g1.zip"
        spec.to_zip(str(archive))
        os.link(archive, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.destination.resolve())
