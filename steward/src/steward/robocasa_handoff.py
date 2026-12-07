"""Steward S2 planning and PandaOmron navigation for native validation episodes."""

import json
import math
import os
from pathlib import Path
import subprocess

import numpy as np

from steward.ego.planner import Box2D, astar, build_grid, path_length
from steward.math3d import yaw_from_quat


def localize(observation):
    """Derive planar localization from the robot's native proprioception."""
    x, y = map(float, observation["state.base_position"][:2])
    qx, qy, qz, qw = map(float, observation["state.base_rotation"])
    pose = x, y, yaw_from_quat((qw, qx, qy, qz))
    if not all(math.isfinite(component) for component in pose):
        raise ValueError("Invalid PandaOmron localization")
    return pose


def choose_plan(dsh: Path, output: Path, instruction: str, pose, navigation_map) -> str:
    """Run an isolated Harness S2 turn with task text and approved navigation inputs."""
    workspace = output / "s2-workspace"
    workspace.mkdir()
    available = ["policy"]
    visible_map = None
    if navigation_map is not None:
        available.append("navigate_then_policy")
        visible_map = {key: navigation_map[key] for key in ("station", "goal_xy", "bounds_xyxy")}
        visible_map["obstacles"] = [
            {key: item[key] for key in ("id", "cx", "cy", "hx", "hy")}
            for item in navigation_map["obstacles"]
        ]
    inputs = {
        "instruction": instruction,
        "robot": "PandaOmron",
        "base_pose": pose,
        "available": available,
        "map": visible_map,
    }
    (output / "s2-input.json").write_text(json.dumps(inputs, indent=2) + "\n")
    prompt = (
        "You are Steward's S2 planner in a simulated kitchen. Xiaomi VLA performs manipulation "
        "and coupled mobile manipulation. If an approved staging map is provided, the task requires "
        "a stationary receipt at its goal before manipulation. When the localized base is away from "
        "that goal, choose navigate_then_policy to stage with the empty gripper. Choose policy when "
        "already at the goal or when no staging map was provided. Do not use tools. "
        'Respond with one JSON object of the form {"mode":"policy"} using an available mode.'
    )
    prompt += "\n" + json.dumps(inputs)
    try:
        with (output / "s2.log").open("w") as diagnostics:
            response = subprocess.run(
                [str(dsh.resolve()), "--profile", "headless", prompt],
                cwd=workspace,
                env={**os.environ, "DSH_HOME": str((output / "s2-home").resolve())},
                stdout=subprocess.PIPE,
                stderr=diagnostics,
                text=True,
                timeout=120,
                check=False,
            )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("S2 Harness did not finish within 120 seconds") from error
    (output / "s2-output.txt").write_text(response.stdout)
    if response.returncode:
        raise RuntimeError(f"S2 Harness exited {response.returncode}, see s2.log")
    answer = response.stdout.strip()
    if answer.startswith("```json\n") and answer.endswith("\n```"):
        answer = answer[len("```json\n"):-len("\n```")]
    reply = json.loads(answer)
    if not isinstance(reply, dict) or reply.get("mode") not in available:
        raise ValueError("S2 did not return an available plan")
    return reply["mode"]


def navigation_action(gripper: float, vx: float = 0.0, vy: float = 0.0, turn: float = 0.0):
    """Use PandaOmron base mode while preserving the commanded gripper state."""
    frame = np.zeros(12, dtype=np.float32)
    frame[6:10] = gripper, vx, vy, turn
    frame[11] = 1
    return frame


def settle(control, segment, convert_action, gripper: float, capture=None):
    """Brake and require several observations of stopped native robot motion."""
    quiet = 0
    max_base_speed = 0.0
    for step in range(1, 41):
        ticket, before = control.read(segment)
        after, _, terminated, truncated, info = control.step(ticket, convert_action(navigation_action(gripper)))
        if capture is not None:
            capture(after)
        x0, y0, yaw0 = localize(before)
        x1, y1, yaw1 = localize(after)
        base_speed = math.hypot(x1 - x0, y1 - y0) * 20
        yaw_speed = abs(math.remainder(yaw1 - yaw0, math.tau)) * 20
        arm_speed = np.linalg.norm(
            after["state.end_effector_position_relative"] - before["state.end_effector_position_relative"]
        ) * 20
        max_base_speed = max(max_base_speed, base_speed)
        quiet = quiet + 1 if base_speed < 0.02 and yaw_speed < 0.03 and arm_speed < 0.02 else 0
        if quiet >= 4:
            return after, bool(info["success"]), {
                "steps": step, "base_speed_mps": base_speed, "peak_braking_speed_mps": max_base_speed,
                "yaw_rate_radps": yaw_speed, "arm_speed_mps": float(arm_speed),
            }
        if terminated or truncated:
            raise RuntimeError("Episode ended before native motion settled")
    raise RuntimeError("Native motion did not settle within 40 steps")


def base_obstacle(box: Box2D, yaw: float) -> Box2D:
    """Inflate an obstacle for translation at fixed yaw about Omron's offset base."""
    c = abs(math.cos(yaw - box.yaw))
    s = abs(math.sin(yaw - box.yaw))
    return Box2D(box.id, box.cx + 0.2 * math.cos(yaw), box.cy + 0.2 * math.sin(yaw), box.yaw,
                 box.hx + 0.35 * c + 0.25 * s + 0.015, box.hy + 0.35 * s + 0.25 * c + 0.015)


def plan_approach(observation, approved_map: dict):
    """Plan a surveyed empty-gripper approach with Steward A*."""
    sx, sy, yaw = localize(observation)
    start = sx, sy
    goal = tuple(map(float, approved_map["goal_xy"]))
    if len(goal) != 2 or not all(math.isfinite(item) for item in goal):
        raise ValueError("Navigation map requires a finite planar goal")
    x0, y0, x1, y1 = map(float, approved_map["bounds_xyxy"])
    if not (0 < x1 - x0 <= 10 and 0 < y1 - y0 <= 10):
        raise ValueError("Navigation map must bound a surveyed local area")
    if not all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in (start, goal)):
        raise ValueError("Start or goal lies outside the surveyed map")
    obstacles = []
    for item in approved_map["obstacles"]:
        name, cx, cy, ox, oy = (item[key] for key in ("id", "cx", "cy", "hx", "hy"))
        if not all(math.isfinite(component) for component in (cx, cy, ox, oy)) or not (0 < ox <= 5 and 0 < oy <= 5):
            raise ValueError("Invalid surveyed obstacle")
        obstacles.append(base_obstacle(Box2D(name, cx, cy, 0, ox, oy), yaw))
    grid = build_grid(obstacles, 0, [(x0, y0), (x1, y1)], res=0.02, margin=0)
    for i in range(grid.occ.shape[0]):
        for j in range(grid.occ.shape[1]):
            x, y = grid.point(i, j)
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                grid.occ[i, j] = True
    path = astar(grid, start, goal, start_clear=0)
    if not path or math.dist(start, goal) < 0.08:
        raise ValueError("No distinct approach path from the current localization")
    return start, goal, path


def navigate(control, segment, convert_action, approved_map: dict, capture=None, *, planned=None, gripper=0):
    """Follow a planned path with native local base control and verify the stopped pose."""
    _, observation = control.read(segment)
    start, goal, path = planned if planned is not None else plan_approach(observation, approved_map)
    x0, y0, x1, y1 = approved_map["bounds_xyxy"]
    executed = 0
    goal_yaw = approved_map.get("goal_yaw")
    # Longer paths and terminal turns need more control time than a staging move.
    heading_change = abs(math.remainder(goal_yaw - localize(observation)[2], math.tau)) if goal_yaw is not None else 0
    max_steps = max(240, math.ceil(200 * path_length(path) + 160 * heading_change) + 40)
    waypoints = path[1:] or [goal]
    for index, waypoint in enumerate(waypoints):
        while True:
            ticket, observation = control.read(segment)
            x, y, yaw = localize(observation)
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                raise RuntimeError(f"Base left the navigation area at ({x:.3f}, {y:.3f})")
            dx, dy = waypoint[0] - x, waypoint[1] - y
            remaining = math.hypot(dx, dy)
            turn_error = (math.remainder(goal_yaw - yaw, math.tau)
                          if goal_yaw is not None and index == len(waypoints) - 1 and remaining < 0.05 else 0.0)
            if remaining < 0.025 and abs(turn_error) < 0.03:
                break
            if executed >= max_steps:
                raise RuntimeError(
                    f"Navigation did not reach {waypoint} within {max_steps} steps, base at ({x:.3f}, {y:.3f})"
                )
            speed = min(0.55, max(0.32, 2.0 * remaining))
            gain = speed / remaining if remaining >= 0.025 else 0.0
            vx = gain * (math.cos(yaw) * dx + math.sin(yaw) * dy)
            vy = gain * (-math.sin(yaw) * dx + math.cos(yaw) * dy)
            next_observation, _, terminated, truncated, _ = control.step(
                ticket, convert_action(navigation_action(gripper, vx, vy, np.clip(2 * turn_error, -0.6, 0.6))),
            )
            if capture is not None:
                capture(next_observation)
            executed += 1
            if terminated or truncated:
                raise RuntimeError("Episode ended during navigation")
    observation, _, braking = settle(control, segment, convert_action, gripper, capture)
    ex, ey, final_yaw = localize(observation)
    end = (ex, ey)
    if math.dist(end, goal) > 0.05:
        raise RuntimeError("Native base drifted outside its goal tolerance after braking")
    if goal_yaw is not None and abs(math.remainder(goal_yaw - final_yaw, math.tau)) > 0.05:
        raise RuntimeError("Native base drifted outside its requested heading after braking")
    result = {
        "path": path, "goal_xy": goal, "distance_m": math.dist(start, end),
        "goal_error_m": math.dist(end, goal), "drive_steps": executed, "braking": braking,
    }
    if goal_yaw is not None:
        result.update(goal_yaw=goal_yaw, heading_error_rad=abs(math.remainder(goal_yaw - final_yaw, math.tau)))
    return observation, result
