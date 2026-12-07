"""Run Xiaomi policy online through Steward against a paired RoboCasa365 baseline."""

import argparse
from collections import deque
import json
from pathlib import Path


def validated_chunk(chunk, action_dim: int, frames: int):
    """Accept only a complete, finite action block before any native step."""
    import numpy as np

    if chunk.ndim != 2 or chunk.shape[1] != action_dim or chunk.shape[0] < frames:
        raise ValueError(f"Invalid Xiaomi action block {chunk.shape}")
    if not np.isfinite(chunk).all():
        raise ValueError("Non-finite Xiaomi action block")
    return chunk[:frames]


def policy_observation(entry, observation):
    """Copy the native policy inputs at the corresponding simulator step."""
    return entry.observation_to_state(observation), {
        key: frame.copy() for key, frame in entry.collect_images(observation).items()
    }


def policy_history(entry, observations, length: int, interval: int):
    """Sample only Xiaomi camera and proprioception inputs."""
    return (
        entry.sample_history(deque(state for state, _ in observations), length, interval),
        {
            key: entry.sample_history(deque(images[key] for _, images in observations), length, interval)
            for key in entry.CAMERA_KEYS
        },
    )


def segment_event(event: str, segment, step: int, **detail) -> dict:
    """Attach episode and control generation to an auditable phase transition."""
    return {"event": event, "episode": str(segment.episode), "generation": segment.generation,
            "segment": segment.segment_id, "owner": segment.owner, "step": step, **detail}


def release_policy(control, episode, segment, convert_action, gripper: float, events: list):
    """Revoke policy authority, brake under a new generation, and return stopped observations."""
    from steward.robocasa_handoff import settle

    braking_segment = control.brake(segment)
    episode.control_owner = braking_segment.owner
    observation, final_score, braking = settle(control, braking_segment, convert_action, gripper)
    control.release(braking_segment)
    events.append(segment_event(
        "policy_released", segment, episode.step_index, braking=braking,
        braking_generation=braking_segment.generation, final_native_success=final_score,
    ))
    return observation, final_score


def verify_initial(actual: dict, expected: dict) -> None:
    """Verify the policy's supported embodiment and the original reset fingerprint."""
    if actual["robot"] != "PandaOmron" or actual["control_hz"] != 20:
        raise ValueError("Xiaomi policy requires PandaOmron at 20 Hz")
    fields = ("seed", "layout_id", "style_id", "robot", "control_hz", "instruction",
              "action_keys", "qpos_sha256", "qvel_sha256", "cameras")
    if "camera_calibration" in expected:
        fields += ("camera_calibration",)
    differences = [key for key in fields if actual[key] != expected[key]]
    if differences:
        raise ValueError(f"Initial evidence differs in {', '.join(differences)}")


def run(task: str, directory: Path, reference: Path, checkpoint: Path, port: int, dsh: Path | None = None,
        navigation_map: dict | None = None, step_limit: int | None = None,
        recovery_map: dict | None = None, warmup_requests: int = 0, restart_step: int | None = None) -> dict:
    """Reset a paired native episode and run a fresh closed-loop rollout."""
    import gymnasium as gym
    import imageio
    import numpy as np
    from steward.robocasa_baseline import CASES, RecordEpisode, convert_action, entry, get_task_horizon
    from steward.robocasa_control import EpisodeControl
    from steward.robocasa_handoff import choose_plan, localize, navigate

    seed = CASES[task][1]
    defaults = entry.parse_args([])
    raw = gym.make(f"robocasa/{task}", split=defaults.split, seed=defaults.seed)
    episode = RecordEpisode(raw, directory)
    result = {"mode": "online_passthrough", "seed": seed, "executed_steps": 0, "success": False}
    if dsh is not None:
        result.update(mode="recovery_trial" if recovery_map is not None or restart_step is not None else "hybrid",
                      control_events=[])
    control = EpisodeControl(episode, task)
    try:
        observation, _ = control.reset(seed)
        expected = json.loads((reference / "initial.json").read_text())
        actual = json.loads((directory / "initial.json").read_text())
        verify_initial(actual, expected)
        for approved_map in (navigation_map, recovery_map):
            if approved_map is not None and any(
                approved_map.get(key) != actual[key] for key in ("layout_id", "style_id")
            ):
                raise ValueError("Approved navigation map does not match the reset layout and style")

        navigation_frames = []
        policy_instruction = actual["instruction"]
        if dsh is not None:
            decision = choose_plan(dsh, directory, policy_instruction, localize(observation), navigation_map)
            result["control_events"].append({"event": "s2_plan", "decision": decision,
                                             "instruction": policy_instruction, "step": episode.step_index})
            if decision == "navigate_then_policy":
                navigation = control.begin("s2-navigation", "approach")
                episode.control_owner = navigation.owner
                navigation_frames.append(entry.make_video_frame(observation))
                observation, receipt = navigate(
                    control, navigation, convert_action, navigation_map,
                    lambda frame: navigation_frames.append(entry.make_video_frame(frame))
                    if episode.step_index % defaults.video_stride == 0 else None,
                )
                control.release(navigation)
                result["control_events"].append(segment_event("navigation_settled", navigation,
                                                               episode.step_index, **receipt))
        segment = control.begin("xiaomi-vla", "online-policy")
        episode.control_owner = segment.owner
        if dsh is not None:
            result["control_events"].append(segment_event("policy_acquired", segment, episode.step_index))
        horizon = get_task_horizon(task)
        if step_limit is not None:
            horizon = min(horizon, step_limit)
        if restart_step is not None and restart_step >= horizon:
            raise ValueError("Policy restart must leave a positive execution budget")
        history_size = (defaults.obs_history - 1) * defaults.obs_interval + 1
        observations = deque([policy_observation(entry, observation)], maxlen=history_size)
        pending = deque()
        client = entry.EvalClient(str(checkpoint), "127.0.0.1", port, entry.ROBOT_TYPE, defaults.crop_ratio)
        try:
            client.client.client_socket.settimeout(60)
            if warmup_requests:
                states, images = policy_history(entry, observations, defaults.obs_history, defaults.obs_interval)
                for _ in range(warmup_requests):
                    validated_chunk(client.infer(states, images, policy_instruction),
                                    entry.ACTION_DIM, defaults.replan_steps)
                result["rng_warmup_requests"] = warmup_requests
            with imageio.get_writer(directory / "online.mp4", fps=defaults.video_fps) as video:
                for frame in navigation_frames:
                    video.append_data(frame)
                navigation_frames.clear()
                video.append_data(entry.make_video_frame(observation))
                gripper = 0.0
                while result["executed_steps"] < horizon:
                    ticket, observation = control.read(segment)
                    if not pending:
                        try:
                            states, images = policy_history(
                                entry, observations, defaults.obs_history, defaults.obs_interval,
                            )
                            if not np.isfinite(states).all():
                                raise ValueError("Non-finite PandaOmron policy state")
                            chunk = client.infer(states, images, policy_instruction)
                            control.verify(ticket)
                            pending.extend(validated_chunk(chunk, entry.ACTION_DIM, defaults.replan_steps))
                        except (OSError, ValueError, RuntimeError) as error:
                            if dsh is None:
                                raise
                            result["policy_failure"] = {
                                "step": episode.step_index, "error": f"{type(error).__name__}: {error}",
                            }
                            break
                    action = pending.popleft()
                    gripper = float(action[6])
                    observation, _, terminated, truncated, info = control.step(ticket, convert_action(action))
                    result["executed_steps"] += 1
                    result["success"] = bool(info["success"])
                    observations.append(policy_observation(entry, observation))
                    finished = terminated or truncated or result["success"]
                    if finished or result["executed_steps"] % defaults.video_stride == 0:
                        video.append_data(entry.make_video_frame(observation))
                    if finished:
                        break
                    if result["executed_steps"] == restart_step:
                        pending.clear()
                        events = result["control_events"]
                        events.append(segment_event("policy_interrupted", segment, episode.step_index))
                        observation, _ = release_policy(control, episode, segment, convert_action, gripper, events)
                        retry = directory / "retry-s2"
                        retry.mkdir()
                        decision = choose_plan(dsh, retry, policy_instruction, localize(observation), None)
                        segment = control.begin("xiaomi-vla", "policy-retry")
                        episode.control_owner = segment.owner
                        observations.clear()
                        observations.append(policy_observation(entry, observation))
                        events.append(segment_event("policy_reacquired", segment, episode.step_index,
                                                    decision=decision))
                if dsh is not None:
                    if not result["success"] and "policy_failure" not in result:
                        result["policy_failure"] = {
                            "step": episode.step_index, "reason": "Native task criteria unmet at policy stop",
                        }
                    pending.clear()
                    observation, final_score = release_policy(
                        control, episode, segment, convert_action, gripper, result["control_events"],
                    )
                    result["success"] = result["success"] and final_score
                    video.append_data(entry.make_video_frame(observation))
                    if recovery_map is not None and not result["success"]:
                        result["fallback"], latest = recover(
                            control, episode, observation, gripper, dsh, directory,
                            convert_action, actual["instruction"], recovery_map,
                        )
                        if latest is not None:
                            video.append_data(entry.make_video_frame(latest))
        finally:
            pending.clear()
            client.close()
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    finally:
        if restart_step is not None and not any(
            event["event"] == "policy_reacquired" for event in result["control_events"]
        ):
            result.setdefault("error", "Policy restart was not completed")
        try:
            episode.close()
        finally:
            (directory / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def recover(control, episode, observation, gripper: float, dsh: Path, directory: Path,
            convert_action, instruction: str, recovery_map: dict):
    """Offer a separately approved empty-gripper recovery after policy braking."""
    import numpy as np
    from steward.robocasa_handoff import choose_plan, localize, navigate

    finger_opening = float(np.abs(observation["state.gripper_qpos"]).sum())
    if gripper >= 0.5 or finger_opening < recovery_map["minimum_opening"]:
        return {"dispatched": False, "reason": "Open gripper could not be confirmed"}, None
    evidence = directory / "recovery-s2"
    evidence.mkdir()
    pose = localize(observation)
    decision = choose_plan(dsh, evidence, f"Recover by staging for {instruction}", pose, recovery_map)
    if decision != "navigate_then_policy":
        return {"dispatched": False, "reason": "S2 declined the approved staging skill"}, None
    segment = control.begin("fallback-navigation", "recovery")
    episode.control_owner = segment.owner
    latest, receipt = navigate(control, segment, convert_action, recovery_map)
    control.release(segment)
    return {"dispatched": True, "skill": "navigate", "receipt": receipt, "native_success": episode.success}, latest


def main(argv: list[str] | None = None) -> int:
    """Run one task in the pinned RoboCasa365 environment."""
    from steward.robocasa_baseline import CASES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=CASES)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True, help="Task directory with original initial evidence")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--server-port", type=int, default=19186)
    parser.add_argument("--s2-dsh", type=Path, help="Use a dedicated Harness S2 session before policy execution")
    parser.add_argument("--navigation-map", type=Path, help="Approved map and empty-gripper staging goal")
    parser.add_argument("--policy-step-limit", type=int, help="Stop the policy early for a recovery trial")
    parser.add_argument("--recovery-map", type=Path, help="Separately approved recovery staging area")
    parser.add_argument("--rng-warmup-requests", type=int, default=0,
                        help="Advance a fresh model server to a recorded RNG stream position")
    parser.add_argument("--restart-policy-at", type=int, help="Interrupt and replan after this many policy steps")
    args = parser.parse_args(argv)
    if args.policy_step_limit is not None and (args.policy_step_limit < 1 or args.s2_dsh is None):
        parser.error("--policy-step-limit requires a positive limit and --s2-dsh")
    if (args.navigation_map or args.recovery_map) and args.s2_dsh is None:
        parser.error("Navigation maps require --s2-dsh")
    if not 0 <= args.rng_warmup_requests <= 500:
        parser.error("--rng-warmup-requests must be between 0 and 500")
    if args.restart_policy_at is not None and (
        args.restart_policy_at < 1 or args.s2_dsh is None or args.recovery_map is not None
    ):
        parser.error("--restart-policy-at requires a positive step, --s2-dsh and no recovery map")
    args.output.mkdir(parents=True, exist_ok=False)
    nav_map = json.loads(args.navigation_map.read_text()) if args.navigation_map else None
    recovery_map = json.loads(args.recovery_map.read_text()) if args.recovery_map else None
    result = run(args.task, args.output, args.reference, args.checkpoint, args.server_port, args.s2_dsh, nav_map,
                 args.policy_step_limit, recovery_map, args.rng_warmup_requests, args.restart_policy_at)
    print(json.dumps(result), flush=True)
    return 0 if result["success"] and "error" not in result else 1


if __name__ == "__main__":
    raise SystemExit(main())
