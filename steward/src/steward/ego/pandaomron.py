"""Ego navigation for the native PandaOmron using only the generic Robot Port."""

import math

from steward.authoring.imported_kitchens import PANDAOMRON, pandaomron_robot
from steward.ego.planner import Box2D, Grid, astar, build_grid, floor_obstacles
from steward.ego.universal_runtime import UniversalEgoRuntime, _SkillAborted
from steward.math3d import wrap_angle

# The chassis center sits behind the native mobilebase0_center site, in metres.
HALF_LENGTH = 0.35
HALF_WIDTH = 0.25
CENTER_OFFSET = 0.20
CLEARANCE = 0.015


def _base_obstacle(box: Box2D, yaw: float) -> Box2D:
    c = abs(math.cos(yaw - box.yaw))
    s = abs(math.sin(yaw - box.yaw))
    return Box2D(box.id, box.cx + CENTER_OFFSET * math.cos(yaw), box.cy + CENTER_OFFSET * math.sin(yaw), box.yaw,
                 box.hx + HALF_LENGTH * c + HALF_WIDTH * s + CLEARANCE,
                 box.hy + HALF_LENGTH * s + HALF_WIDTH * c + CLEARANCE)


def _escape_start(blocked: list[Box2D], start: tuple[float, float], goal: tuple[float, float],
                  grid: Grid) -> list | None:
    """Handle a shallow estimated overlap by translating away at the planned fixed yaw."""
    initial = [box.distance(*start) for box in blocked]
    if min(initial, default=0) < -0.08:
        return None
    towards_goal = math.atan2(goal[1] - start[1], goal[0] - start[0])
    for i in range(8):
        direction = towards_goal + i * math.pi / 4
        c, s = math.cos(direction), math.sin(direction)
        previous = initial
        for j in range(1, 46):
            distance = j * 0.01
            xy = (start[0] + c * distance, start[1] + s * distance)
            gaps = [box.distance(*xy) for box in blocked]
            if any(new < min(old, 0) - 1e-8 for old, new in zip(previous, gaps)):
                break
            if min(gaps, default=math.inf) >= grid.res:
                path = astar(grid, xy, goal, start_clear=0)
                if path is not None:
                    return [start, xy, *path[1:]]
                break
            previous = gaps
    return None


class PandaOmronEgoRuntime(UniversalEgoRuntime):
    """Plan against Ego State and track waypoints through S0 position-setpoint commands."""

    supported_skills = ("navigate",)

    def __init__(self, link, *, identity, out_dir, segmenter):
        super().__init__(link, body=PANDAOMRON, identity=identity, robot_model=pandaomron_robot(),
                         out_dir=out_dir, segmenter=segmenter)

    def predict(self, skill: str, params: dict) -> dict:
        if skill not in self.supported_skills:
            raise ValueError(f"Unsupported native PandaOmron skill: {skill}")
        return super().predict(skill, params)

    def _navigation_plan(self, params: dict, proprio: dict) -> dict:
        odom = proprio["odometry"]
        start = (odom["x"], odom["y"])
        heading = odom["yaw"]
        goal = (params.get("x"), params.get("y"))
        goal_yaw = params.get("yaw", heading)
        if goal_yaw is None:
            goal_yaw = heading
        if not all(type(value) in (int, float) and math.isfinite(value) for value in (*goal, goal_yaw)):
            raise ValueError("navigate requires finite x, y and optional yaw in radians")
        goal_yaw = wrap_angle(goal_yaw)
        if math.dist(start, goal) > 5:
            raise ValueError("Goal is outside the local navigation area; use an intermediate goal")
        if not self._observation_ready.is_set():
            raise ValueError("Wait for the first Ego observation before planning a route")
        scene = self.ego_state()
        # Native kitchens expose floor slabs as sensed entities, including the underfloor backing.
        floor_ids = {entity.id for entity in scene.entities if entity.category.value.startswith("floor_")}
        obstacles = floor_obstacles(scene, floor_ids, ground_clearance=CLEARANCE)
        blocked = [_base_obstacle(box, heading) for box in obstacles]
        if any(box.contains(*goal) for box in blocked):
            raise ValueError("Goal overlaps an observed obstacle")
        if abs(wrap_angle(goal_yaw - heading)) > 0.04:
            turn_radius = math.hypot(HALF_LENGTH + CENTER_OFFSET, HALF_WIDTH) + CLEARANCE
            if any(box.distance(*goal) <= turn_radius for box in obstacles):
                raise ValueError("Insufficient clearance at the goal for the requested turn")
        grid = build_grid(blocked, 0, [start, goal], res=0.03)
        if any(box.contains(*start) for box in blocked):
            path = _escape_start(blocked, start, goal, grid)
        else:
            path = astar(grid, start, goal, start_clear=0)
        if path is None:
            raise ValueError("No collision-free path to the requested goal")
        return {"x": goal[0], "y": goal[1], "yaw": goal_yaw, "heading": heading,
                "path": path, "episode": proprio["episode"], "stamp": proprio["stamp"]}

    def _execute_navigation(self, job, plan: dict) -> None:
        feedback = self._read_proprio()
        if (feedback["episode"], feedback["stamp"]) != (plan["episode"], plan["stamp"]):
            raise ValueError("Navigation observation is stale; predict again")

        # Keep the planned orientation during translation, then turn at the checked goal.
        for x, y in plan["path"][1:]:
            feedback = self._track_base(feedback, [x, y, plan["heading"]])
        feedback = self._track_base(feedback, [plan["x"], plan["y"], plan["yaw"]])
        odom = feedback["odometry"]
        job.state = "succeeded"
        job.message = f"arrived at ({odom['x']:.3f}, {odom['y']:.3f}), yaw={odom['yaw']:.3f} rad"

    def _track_base(self, feedback: dict, target: list[float]) -> dict:
        best = math.inf
        last_progress = feedback["stamp"]
        deadline = last_progress + 15
        settled = 0
        while feedback["stamp"] <= deadline:
            if self._stop_event.is_set():
                raise _SkillAborted("stopped by operator")
            odom = feedback["odometry"]
            position_error = math.hypot(target[0] - odom["x"], target[1] - odom["y"])
            heading_error = abs(wrap_angle(target[2] - odom["yaw"]))
            settled = settled + 1 if position_error < 0.03 and heading_error < 0.04 else 0
            if settled >= 4:
                return feedback
            error = position_error + 0.3 * heading_error
            if error < best - 0.002:
                best, last_progress = error, feedback["stamp"]
            elif not settled and feedback["stamp"] - last_progress > 2:
                raise RuntimeError(f"base stalled near ({odom['x']:.3f}, {odom['y']:.3f})")
            response = self.link.command({"base": target, "episode": feedback["episode"], "stamp": feedback["stamp"]})
            feedback = {"episode": response["episode"], "stamp": response["t"], "odometry": response["odometry"]}
            self._ingest_header(feedback)
        raise RuntimeError(f"base timed out tracking ({target[0]:.3f}, {target[1]:.3f})")
