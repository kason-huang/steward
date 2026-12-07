"""Inspect fixed PandaOmron episodes using the native RoboCasa365 simulator."""

import argparse
from collections import deque
import hashlib
import html
import json
from pathlib import Path
import shutil
from time import perf_counter

CASES = {"OpenCabinet": 257, "StoreLeftoversInBowl": 1607, "LoadDishwasher": 1058}
PREVIEW_SEEDS = {**CASES, "PrepareCoffee": 1208}


def camera_calibration(sim, name: str, height: int, width: int) -> dict:
    """Capture camera intrinsics and pose in MuJoCo world coordinates."""
    from robosuite.utils.camera_utils import get_camera_intrinsic_matrix

    camera_id = sim.model.camera_name2id(name)
    return {
        "intrinsics": get_camera_intrinsic_matrix(sim, name, height, width).tolist(),
        "position": sim.data.cam_xpos[camera_id].tolist(),
        "rotation": sim.data.cam_xmat[camera_id].reshape(3, 3).tolist(),
    }


def inspect_episode(
    task: str, output: Path, checkpoint: Path | None, port: int, native_run: Path | None,
) -> dict:
    """Capture two seeded resets and write camera and Observer evidence."""
    import gymnasium as gym
    import numpy as np
    import robocasa  # Registers the original Gym environments.
    from eval_robocasa365 import entry
    from PIL import Image

    def digest(array):
        return hashlib.sha256(np.ascontiguousarray(array).tobytes()).hexdigest()

    def reset_and_capture(first=None):
        episode = gym.make(f"robocasa/{task}", split="pretrain", seed=7)
        try:
            wrapper = episode.unwrapped
            observation, _ = entry.reset_env(episode, PREVIEW_SEEDS[task])
            native = wrapper.env
            robot = type(native.robots[0].robot_model).__name__
            if robot != "PandaOmron" or native.control_freq != 20:
                raise ValueError(f"Expected PandaOmron at 20 Hz, got {robot} at {native.control_freq} Hz")
            state = entry.observation_to_state(observation)
            if not np.isfinite(state).all():
                raise ValueError("Non-finite PandaOmron state")
            cameras = {}
            for key, name in zip(entry.CAMERA_KEYS, wrapper.camera_names, strict=True):
                frame = observation[key]
                if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
                    raise ValueError(f"Invalid RGB frame for {key}")
                cameras[key] = {
                    "shape": list(frame.shape),
                    "rgb_sha256": digest(frame),
                    **camera_calibration(native.sim, name, *frame.shape[:2]),
                }
                if first is None:
                    Image.fromarray(frame).save(output / f"{key}.png")
            meta = native.get_ep_meta()
            record = {
                "robot": robot,
                "control_hz": native.control_freq,
                "seed": PREVIEW_SEEDS[task],
                "layout_id": meta.get("layout_id"),
                "style_id": meta.get("style_id"),
                "instruction": observation["annotation.human.task_description"],
                "state_dimensions": int(state.size),
                "qpos_sha256": digest(native.sim.data.qpos),
                "qvel_sha256": digest(native.sim.data.qvel),
                "cameras": cameras,
            }
            images = {key: frame.copy() for key, frame in entry.collect_images(observation).items()}
            replay = None
            if first is not None and first == record and native_run is not None:
                try:
                    replay = replay_native(episode, record, native_run)
                except (OSError, ValueError, KeyError) as error:
                    replay = {"error": f"{type(error).__name__}: {error}"}
            return record, images, state, replay
        finally:
            episode.close()

    first, _, _, _ = reset_and_capture()
    second, images, state, replay = reset_and_capture(first)
    result = {"reset_match": first == second, "resets": [first, second]}
    if replay is not None:
        result["replay"] = replay
        videos = sorted(native_run.glob("episode_*.mp4"))
        if len(videos) == 1:
            shutil.copyfile(videos[0], output / "native-baseline.mp4")
            result["native_video"] = True
        observer = native_run / "leftovers-observer.json"
        if observer.is_file():
            shutil.copyfile(observer, output / observer.name)
            result["leftovers_observer"] = True
    if checkpoint is not None and result["reset_match"]:
        try:
            result["inference"] = inspect_policy(entry, images, state, second["instruction"], checkpoint, port)
        except (OSError, RuntimeError, ValueError) as error:
            result["inference"] = {"error": f"{type(error).__name__}: {error}"}
    return result


def replay_native(episode, initial: dict, native_run: Path) -> dict:
    """Check the native trace's initial state and replay its recorded Gym actions."""
    import numpy as np

    reference = json.loads((native_run / "initial.json").read_text())
    fields = ("seed", "robot", "control_hz", "instruction", "layout_id", "style_id",
              "qpos_sha256", "qvel_sha256")
    differences = [key for key in fields if reference[key] != initial[key]]
    if reference["cameras"] != {
        key: {"shape": camera["shape"], "sha256": camera["rgb_sha256"]}
        for key, camera in initial["cameras"].items()
    }:
        differences.append("cameras")
    if "camera_calibration" in reference and reference["camera_calibration"] != {
        key: {field: camera[field] for field in ("intrinsics", "position", "rotation")}
        for key, camera in initial["cameras"].items()
    }:
        differences.append("camera_calibration")
    if differences:
        return {"error": "Initial evidence differs", "fields": differences, "executed_steps": 0}

    spaces = episode.action_space.spaces
    executed = 0
    success = False
    terminal = False
    with (native_run / "native-steps.jsonl").open() as trace:
        for line in trace:
            row = json.loads(line)
            if terminal or row["step"] != executed + 1 or row["controlOwner"] != "xiaomi-vla":
                raise ValueError(f"Unexpected native trace row after step {executed}")
            if row["action"].keys() != spaces.keys():
                raise ValueError(f"Unexpected native action fields at step {executed + 1}")
            action = {key: np.asarray(value, dtype=np.float32) for key, value in row["action"].items()}
            for key, value in action.items():
                if value.shape != spaces[key].shape or not np.isfinite(value).all():
                    raise ValueError(f"Invalid native action {key} at step {executed + 1}")
            _, _, terminated, truncated, info = episode.step(action)
            executed += 1
            success = bool(info["success"])
            terminal = terminated or truncated or success
            if success != row["success"]:
                return {"error": "Native score differs", "executed_steps": executed, "success": success}
    if not executed:
        raise ValueError("Native trace has no actions")
    return {"executed_steps": executed, "success": success}


def inspect_policy(entry, images, state, instruction: str, checkpoint: Path, port: int) -> dict:
    """Decode one action chunk from the original loopback server without stepping."""
    import numpy as np
    from robocasa.utils.env_utils import convert_action

    client = entry.EvalClient(str(checkpoint), "127.0.0.1", port, entry.ROBOT_TYPE, 0.95)
    try:
        started = perf_counter()
        chunk = client.infer(
            entry.sample_history(deque([state]), 4, 2),
            {key: entry.sample_history(deque([frame]), 4, 2)
             for key, frame in images.items()},
            instruction,
        )
        if chunk.ndim != 2 or chunk.shape[0] < 16 or chunk.shape[1] != 12:
            raise ValueError(f"Unexpected decoded Xiaomi action shape {chunk.shape}")
        if not np.isfinite(chunk).all():
            raise ValueError("Non-finite Xiaomi action")
        return {
            "seconds": perf_counter() - started,
            "shape": list(chunk.shape),
            "native_action_fields": sorted(convert_action(chunk[0])),
            "executed_steps": 0,
        }
    finally:
        client.close()


def write_preview(output: Path, report: dict) -> None:
    """Render a local static preview of the captured Observer evidence."""
    cards = []
    for task, result in report.items():
        if "error" in result:
            details = f"<p>{html.escape(result['error'])}</p>"
        else:
            initial = result["resets"][0]
            details = f"<p>{html.escape(initial['instruction'])}</p>"
            details += f"<p>Seed {initial['seed']} · Reset match {result['reset_match']}</p>"
            details += "".join(
                f'<figure><img src="{task}/{key}.png" alt="{key}"><figcaption>{key}</figcaption></figure>'
                for key in initial["cameras"]
            )
        if "inference" in result:
            inference = result["inference"]
            if "error" in inference:
                details += f"<p>Xiaomi VLA · {html.escape(inference['error'])}</p>"
            else:
                details += f"<p>Xiaomi VLA · Decoded {inference['shape']} · 0 steps executed</p>"
        if "replay" in result:
            replay = result["replay"]
            if "error" in replay:
                details += f"<p>Recorded action replay · {html.escape(replay['error'])}</p>"
            else:
                details += f"<p>Recorded action replay · {replay['executed_steps']} steps · Success {replay['success']}</p>"
        if result.get("native_video"):
            details += f'<p>Native baseline video</p><video controls width="100%" src="{task}/native-baseline.mp4"></video>'
        if result.get("leftovers_observer"):
            details += f'<p><a href="{task}/leftovers-observer.json">Leftovers Observer evidence</a></p>'
        for mode, run in result.get("online_runs", {}).items():
            outcome = "Passed" if run["success"] and "error" not in run else "Failed"
            status = html.escape(run.get("error", outcome))
            details += (
                f'<h3>{mode.replace("_", " ").title()}</h3>'
                f'<p>{status} · {run["executed_steps"]} policy steps · '
                f'<a href="{task}/{mode}.json">Run evidence</a></p>'
            )
            for event in run.get("control_events", []):
                if event["event"] == "navigation_settled":
                    details += (
                        f'<p>S2 navigation · {event["distance_m"]:.3f} m · '
                        f'stopped {event["goal_error_m"]:.3f} m from goal</p>'
                    )
                elif event["event"] == "policy_released":
                    details += f'<p>S1 returned control after braking at step {event["step"]}</p>'
                elif event["event"] == "policy_reacquired":
                    details += f'<p>S1 resumed with fresh observations at step {event["step"]}</p>'
            if run.get("fallback", {}).get("dispatched"):
                details += '<p>Recovery navigation reached the approved station.</p>'
            if run.get("video"):
                details += f'<video controls preload="metadata" width="100%" src="{task}/{mode}.mp4"></video>'
            for name in run.get("observer_files", []):
                details += f'<p><a href="{task}/{mode}-{name}">{name.replace("-", " ").removesuffix(".json").title()}</a></p>'
        cards.append(f"<section><h2>{task}</h2>{details}</section>")
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Steward RoboCasa365 validation</title>'
        '<style>body{max-width:1100px;margin:2rem auto;padding:0 1rem;font:16px system-ui}'
        'figure{display:inline-block;margin:0 1rem 1rem 0} img{max-width:100%;height:auto}'
        'section{border-top:1px solid #bbb}</style>'
        '<h1>Steward RoboCasa365 validation</h1>'
        '<p>PandaOmron · Xiaomi VLA checkpoint target · Native reset preview</p>'
        '<p><a href="reset-report.json">Reset evidence</a></p>'
        + "".join(cards) + "</html>\n",
        encoding="utf-8",
    )


def publish_runs(source: Path, output: Path, included: list[list[str]]) -> int:
    """Add identified online rollout evidence to an existing preview."""
    report = json.loads((source / "reset-report.json").read_text())
    shutil.copytree(source, output, ignore=shutil.ignore_patterns("screenshot.png"))
    for task, directory in included:
        if task not in PREVIEW_SEEDS or task not in report:
            raise ValueError(f"Task has no preview evidence: {task}")
        run_dir = Path(directory)
        run = json.loads((run_dir / "result.json").read_text())
        mode = run["mode"]
        if mode not in {"online_passthrough", "hybrid", "recovery_trial"} or run["seed"] != PREVIEW_SEEDS[task]:
            raise ValueError(f"Run does not match {task}")
        if (run_dir / "online.mp4").is_file() and run["executed_steps"]:
            shutil.copyfile(run_dir / "online.mp4", output / task / f"{mode}.mp4")
            run["video"] = True
        shutil.copyfile(run_dir / "result.json", output / task / f"{mode}.json")
        run["observer_files"] = []
        for name in ("phases-observer.json", "leftovers-observer.json"):
            if (run_dir / name).is_file():
                shutil.copyfile(run_dir / name, output / task / f"{mode}-{name}")
                run["observer_files"].append(name)
        report[task].setdefault("online_runs", {})[mode] = run
    (output / "reset-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_preview(output, report)
    print(output / "index.html")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the preview in the pinned RoboCasa365 Python environment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New evidence directory")
    parser.add_argument("--task", action="append", choices=PREVIEW_SEEDS, help="Inspect one or more candidate tasks")
    parser.add_argument("--checkpoint", type=Path, help="Use the native Xiaomi server for one smoke request")
    parser.add_argument("--server-port", type=int, default=19186, help="Loopback Xiaomi inference port")
    parser.add_argument("--native-run", type=Path, help="Baseline evidence directory containing each selected task")
    parser.add_argument("--existing-preview", type=Path, help="Publish fresh rollout evidence with an existing preview")
    parser.add_argument("--include-run", nargs=2, metavar=("TASK", "DIRECTORY"), action="append", default=[])
    args = parser.parse_args(argv)
    if args.existing_preview is not None:
        return publish_runs(args.existing_preview, args.output, args.include_run)
    if args.include_run:
        parser.error("--include-run requires --existing-preview")
    args.output.mkdir(parents=True, exist_ok=False)
    report = {}
    for task in dict.fromkeys(args.task or CASES):
        directory = args.output / task
        directory.mkdir()
        try:
            native_run = args.native_run / task if args.native_run is not None else None
            report[task] = inspect_episode(task, directory, args.checkpoint, args.server_port, native_run)
        except (ImportError, OSError, RuntimeError, TypeError, ValueError) as error:
            report[task] = {"error": f"{type(error).__name__}: {error}"}
    (args.output / "reset-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_preview(args.output, report)
    print(args.output / "index.html")
    passed = all(
        result.get("reset_match")
        and "error" not in result.get("inference", {})
        and "error" not in result.get("replay", {})
        for result in report.values()
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
