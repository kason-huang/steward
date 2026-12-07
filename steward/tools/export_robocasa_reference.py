"""Capture a verified source episode for offline Steward SceneState conversion.

Run with the pinned RoboCasa evaluation Python. The output is migration
input and retains original asset references. It is not a runtime scene.
"""

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import mujoco
import numpy as np
from PIL import Image

from steward.robocasa_baseline import CASES, RecordEpisode, entry, gym


def write_json(file: Path, data: dict) -> None:
    file.write_text(json.dumps(data, indent=2, default=lambda value: value.tolist()) + "\n")


def revisions() -> dict:
    import robocasa
    import robosuite

    roots = {
        "robocasa": Path(robocasa.__file__).parent,
        "robosuite": Path(robosuite.__file__).parent,
        "xiaomi": Path(entry.__file__).parent,
    }
    return {name: subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip() for name, root in roots.items()}


def task_parameters(task: str, env) -> dict:
    """Resolve fixture and object measurements while the source task is available."""
    if task == "StoreLeftoversInBowl":
        bowl = env.objects["bowl"]
        fridge = env.fridge
        regions = fridge.get_reset_regions(env, compartment="fridge", reg_type="shelf")
        sites = fridge.get_int_sites(relative=False)
        return {
            "bowl_radius": float(bowl.horizontal_radius),
            "bowl_bounds": np.asarray(bowl.get_bbox_points(trans=np.zeros(3),
                                                          rot=np.array([0, 0, 0, 1]))).tolist(),
            "fridge_shelves": [
                {"bounds": np.asarray(sites[name]).tolist(),
                 "min_z": fridge.pos[2] + fridge._regions[name]["p0"][2],
                 "max_z": fridge.pos[2] + 0.1 * fridge._regions[name]["p0"][2]
                 + 0.9 * fridge._regions[name]["pz"][2]}
                for name in regions
            ],
        }
    if task == "PrepareCoffee":
        machine = env.coffee_machine
        return {"buttons": [machine.naming_prefix + name for name in machine._start_button_names],
                "pour_site": machine.naming_prefix + "receptacle_place_site",
                "liquid_sites": list(machine._coffee_liquid_site_names)}
    return {}


def export(task: str, reference: Path, output: Path, *, capture_only: bool = False) -> None:
    if output.exists():
        raise FileExistsError(output)
    reference_initial = json.loads((reference / "initial.json").read_text())
    args = entry.parse_args([])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".robocasa-reference-") as scratch:
        staging = Path(scratch) / "record"
        staging.mkdir()
        env = gym.make(f"robocasa/{task}", split=args.split, seed=args.seed)
        episode = RecordEpisode(env, staging)
        try:
            observation, _ = entry.reset_env(episode, CASES[task][1])
            initial_path = staging / "initial.json"
            actual = json.loads(initial_path.read_text())
            differences = sorted(key for key, value in actual.items()
                                 if key in reference_initial and reference_initial[key] != value)
            if differences:
                raise ValueError(f"{task} initial state differs in {', '.join(differences)}")
            for key in entry.CAMERA_KEYS:
                Image.fromarray(observation[key]).save(staging / f"{key}.png")

            native = env.unwrapped.env
            model = native.sim.model._model
            data = native.sim.data._data
            # Keep full-precision source parameters. mj_saveLastXML rounds XML values.
            xml = native.model.get_xml()
            for processor in native._xml_processors:
                xml = processor(xml)
            (staging / "model.xml").write_text(xml)
            write_json(staging / "ep_meta.json", native.get_ep_meta())
            controller = native.robots[0].part_controllers["right"]
            write_json(staging / "simulation.json", {
                "task": task, "split": args.split, "seed": CASES[task][1],
                "sources": revisions(), "mujoco": version("mujoco"),
                "control_hz": native.control_freq, "timestep_s": model.opt.timestep,
                "actuator_initial": {model.actuator(i).name: float(data.ctrl[i]) for i in range(model.nu)},
                "joints": {
                    model.joint(i).name: {
                        "qpos": data.joint(i).qpos.tolist(), "qvel": data.joint(i).qvel.tolist(),
                        "warmstart": data.qacc_warmstart[
                            int(model.jnt_dofadr[i]):int(model.jnt_dofadr[i]) + data.joint(i).qvel.size
                        ].tolist(),
                        "type": mujoco.mjtJoint(model.jnt_type[i]).name,
                        "axis": model.jnt_axis[i].tolist(), "range": model.jnt_range[i].tolist(),
                    }
                    for i in range(model.njnt)
                },
                "controller_configs": native.robots[0].composite_controller_config,
                "arm_rest_qpos": controller.initial_joint.tolist(),
                "arm_initial_goal": {"position": controller.goal_pos.tolist(), "rotation": controller.goal_ori.tolist()},
                "site_rgba": {model.site(i).name: model.site_rgba[i].tolist() for i in range(model.nsite)
                              if model.site(i).name},
                "body_inertials": {
                    model.body(i).name: {
                        "mass": float(model.body_mass[i]),
                        "diaginertia": model.body_inertia[i].tolist(),
                        "pos": model.body_ipos[i].tolist(),
                        "quat": model.body_iquat[i].tolist(),
                    }
                    for i in range(1, model.nbody) if model.body_mass[i] > 0
                },
                "initial_policy_state": entry.observation_to_state(observation).tolist(),
                "task_parameters": task_parameters(task, native),
            })
            if not capture_only:
                steps = 0
                with (reference / "native-steps.jsonl").open() as expected:
                    for line in expected:
                        row = json.loads(line)
                        if episode.success or row["step"] != steps + 1 or row["controlOwner"] != "xiaomi-vla":
                            raise ValueError(f"{task}: invalid trace at control step {steps + 1}")
                        if row["action"].keys() != env.action_space.spaces.keys():
                            raise ValueError(f"{task}: unexpected action fields at control step {steps + 1}")
                        action = {key: np.asarray(value, dtype=np.float32) for key, value in row["action"].items()}
                        for key, value in action.items():
                            if value.shape != env.action_space[key].shape or not np.isfinite(value).all():
                                raise ValueError(f"{task}: invalid {key} at control step {steps + 1}")
                        episode.step(action)
                        steps += 1
                        if episode.success != row["success"]:
                            raise ValueError(f"{task}: source scorer disagrees at control step {steps}")
                if not episode.success:
                    raise ValueError(f"{task}: reference did not complete")
        finally:
            episode.close()
        shutil.copyfile(reference / "native-steps.jsonl", staging / "reference-steps.jsonl")
        staging.rename(output)
    if capture_only:
        print(f"{task}: verified source initial state and captured model", flush=True)
    else:
        print(f"{task}: verified source initial state and {steps} control steps", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=CASES)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--capture-only", action="store_true",
                        help="Verify the reset and export model data from an already verified trace")
    args = parser.parse_args()
    export(args.task, args.reference, args.output, capture_only=args.capture_only)


if __name__ == "__main__":
    main()
