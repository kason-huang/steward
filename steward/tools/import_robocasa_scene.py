"""Build a portable Steward MJCF scene bundle from an offline source capture."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import mujoco

from steward.math3d import quat_conj, quat_mul
from steward.scene.imported_mjcf import ImportedMjcf
from steward.scene.mjcf import _MOUNT_TO_CAMERA
from steward.scene.schema import Entity, Joint, Link, RigidTree, SceneState, exact, pose


CAMERAS = ("robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand")


def portable_xml(source: Path, destination: Path) -> ET.Element:
    root = ET.parse(source).getroot()
    if any(element.tag == "include" for element in root.iter()):
        raise ValueError("Reference MJCF must be expanded before conversion")
    for element in root.iter():
        filename = element.get("file")
        if filename is None:
            continue
        asset = Path(filename)
        if not asset.is_absolute() or not asset.is_file():
            raise ValueError(f"Expected an existing resolved asset: {filename}")
        data = asset.read_bytes()
        name = hashlib.sha256(data).hexdigest() + asset.suffix.lower()
        path = destination / name
        if not path.exists():
            path.write_bytes(data)
        element.set("file", name)
    # The reference cameras hide collision group 0. Steward hides group 4 by
    # default. The visualization group does not participate in contact filtering.
    for geom in root.find("worldbody").iter("geom"):
        if geom.get("group", "0") == "0":
            geom.set("group", "4")
    compiler = root.find("compiler")
    if compiler is not None:
        for attr in ("assetdir", "meshdir", "texturedir", "strippath"):
            compiler.attrib.pop(attr, None)
    return root


def write_json(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, indent=2) + "\n")


def entity_records(model, data, camera_shape: dict) -> tuple[list[Entity], dict]:
    entities = []
    bindings = {}
    for root_id in range(1, model.nbody):
        if model.body_parentid[root_id] != 0:
            continue
        root = model.body(root_id)
        robot = root.name == "robot0_base"
        if model.body_mocapid[root_id] >= 0:
            continue
        free = root.jntnum[0] == 1 and model.jnt_type[root.jntadr[0]] == mujoco.mjtJoint.mjJNT_FREE
        entity_id = "w:robot-1" if robot else "w:" + root.name
        links = []
        bodies = {}
        cameras = {}
        joints = []
        for body_id in range(root_id, model.nbody):
            if model.body_rootid[body_id] != root_id:
                break
            body = model.body(body_id)
            sensors = []
            if robot:
                for camera_name in CAMERAS:
                    camera = model.camera(camera_name)
                    if camera.bodyid[0] != body_id:
                        continue
                    key = "video." + camera_name
                    shape = camera_shape.get(key, {"shape": [256, 256, 3]})["shape"]
                    sensors.append({
                        "id": camera_name, "kind": "rgb",
                        "mount": pose(camera.pos.tolist(),
                                      quat_mul(camera.quat.tolist(), quat_conj(_MOUNT_TO_CAMERA))),
                        "intrinsics": {"height": shape[0], "width": shape[1], "fovy": float(camera.fovy[0])},
                    })
                    cameras[camera_name] = camera_name
            if body_id != root_id:
                for jid in range(int(body.jntadr[0]), int(body.jntadr[0] + body.jntnum[0])):
                    joint = model.joint(jid)
                    kind = {mujoco.mjtJoint.mjJNT_HINGE: "revolute",
                            mujoco.mjtJoint.mjJNT_SLIDE: "prismatic"}.get(int(joint.type[0]))
                    if kind is None:
                        continue
                    joints.append(Joint(
                        id=joint.name, parent=model.body(int(body.parentid[0])).name, child=body.name,
                        type=exact(kind), origin=exact(pose(body.pos.tolist(), body.quat.tolist())),
                        axis=exact(joint.axis.tolist()), anchor=exact(joint.pos.tolist()),
                        limits=exact(joint.range.tolist()) if joint.limited[0] else None,
                        q=exact(float(data.joint(jid).qpos[0])), qd=exact(float(data.joint(jid).qvel[0])),
                    ))
            bodies[body.name] = body.name
            links.append(Link(id=body.name, name=body.name, sensors=sensors))
        physical_root = model.body("mobilebase0_base") if robot else root
        if robot:
            bodies = {physical_root.name: physical_root.name, **bodies}
        physical_id = physical_root.id
        category = "robocasa-panda-omron" if robot else root.name.removesuffix("_main")
        entities.append(Entity(
            id=entity_id, role="robot" if robot else "object" if free else "fixture",
            category=exact(category), pose=exact(pose(data.xpos[physical_id].tolist(), data.xquat[physical_id].tolist())),
            body=RigidTree(root=exact("free" if free else "fixed"), links=links, joints=joints),
        ))
        bindings[entity_id] = {"root_body": physical_root.name, "bodies": bodies, "cameras": cameras,
                               "root_joints": [model.joint(int(root.jntadr[0])).name] if free else [],
                               "joints": {joint.id: joint.id for joint in joints}}
    return entities, bindings


def convert(source: Path, output: Path) -> None:
    simulation = json.loads((source / "simulation.json").read_text())
    reference = json.loads((source / "initial.json").read_text())
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".scene-import-") as temporary:
        staging = Path(temporary) / "scene"
        staging.mkdir()
        root = portable_xml(source / "model.xml", staging)
        for body in root.iter("body"):
            inertial = simulation.get("body_inertials", {}).get(body.get("name"))
            if inertial is None:
                continue
            previous = body.find("inertial")
            if previous is not None:
                body.remove(previous)
            body.insert(0, ET.Element("inertial", {
                key: " ".join(map(str, value)) if isinstance(value, list) else str(value)
                for key, value in inertial.items()
            }))
        initial_rgba = simulation.get("site_rgba", {})
        for site in root.iter("site"):
            if site.get("name") in initial_rgba:
                site.set("rgba", " ".join(map(str, initial_rgba[site.get("name")])))
        option = root.find("option")
        if option is None:
            option = ET.SubElement(root, "option")
        option.set("timestep", str(simulation["timestep_s"]))
        ET.indent(root, space="  ")
        (staging / "model.xml").write_text(ET.tostring(root, encoding="unicode").rstrip() + "\n", encoding="utf-8")
        model = mujoco.MjModel.from_xml_path(str(staging / "model.xml"))
        data = mujoco.MjData(model)
        joints = simulation["joints"]
        ctrl = simulation["actuator_initial"]
        for name, values in joints.items():
            data.joint(name).qpos[:] = values["qpos"]
            data.joint(name).qvel[:] = values["qvel"]
        for name, value in ctrl.items():
            data.actuator(name).ctrl[0] = value
        mujoco.mj_forward(model, data)
        entities, bindings = entity_records(model, data, reference["cameras"])
        if "w:robot-1" not in bindings or set(bindings["w:robot-1"]["cameras"]) != set(CAMERAS):
            raise ValueError("The source model is missing PandaOmron or its policy cameras")
        write_json(staging / "bindings.json", bindings)
        write_json(staging / "scene.json", SceneState(mode="world", entities=entities).to_dict())
        write_json(staging / "initial.json", {
            "qpos": {name: j["qpos"] for name, j in joints.items()},
            "qvel": {name: j["qvel"] for name, j in joints.items()}, "ctrl": ctrl,
            "arm_rest_qpos": simulation.get("arm_rest_qpos"),
            "arm_initial_goal": simulation.get("arm_initial_goal"),
            "warmstart": {name: j["warmstart"] for name, j in joints.items() if "warmstart" in j},
        })
        metadata = json.loads((source / "ep_meta.json").read_text())
        write_json(staging / "reference.json", {
            "initial": reference, "simulation": simulation, "fixtureRefs": metadata["fixture_refs"],
        })
        write_json(staging / "manifest.json", {
            "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(staging.iterdir())}
        })
        try:
            staging.rename(output)
        except OSError:
            current = output / "manifest.json"
            if not current.is_file():
                raise
            if current.read_bytes() != (staging / "manifest.json").read_bytes():
                raise FileExistsError(f"Installed scene differs from this bundle: {output}") from None
            ImportedMjcf.load(output)  # Confirm that the existing bundle's files still match.


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    convert(args.source, args.output)


if __name__ == "__main__":
    main()
