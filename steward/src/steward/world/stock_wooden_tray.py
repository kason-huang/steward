"""World-side evidence for the single-can tray task."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from steward.assets.agibot_g1 import GRIPPER
from steward.authoring.stock_wooden_tray import CAN, ROBOT, SHELF, TRAY, TRAY_INNER_XY
from steward.math3d import matrix_from_quat

if TYPE_CHECKING:
    from steward.world.sim import WorldSim

HOLD_S = 3.0


def inside_tray(sim: WorldSim, entity: str,
                inner_xy: tuple[float, float] = TRAY_INNER_XY) -> bool:
    """Test whether an object's oriented bounds fit inside the small tray's rim."""
    tray = sim.entity_obb(TRAY)
    item = sim.entity_obb(entity)
    world_to_tray = matrix_from_quat(tray.quat).T
    local_center = world_to_tray @ (np.asarray(item.center) - np.asarray(tray.center))
    local_half = abs(world_to_tray @ matrix_from_quat(item.quat)) @ (np.asarray(item.size) / 2)
    return bool(np.all(abs(local_center[:2]) + local_half[:2] <= inner_xy))


@dataclass
class TrayProgress:
    """Track a continuous hold on one physical target within an episode."""

    started: float | None = None
    longest_s: float = 0.0
    grasped: bool = False
    wrong_object: bool = False
    held: str | None = None
    released_in_tray: bool = False

    def observe(self, time: float, held: str | None, on_shelf: bool, *, release_in_tray: bool = False) -> None:
        """Accumulate the contiguous time that the correct object is held away from the shelf."""
        if held != CAN or on_shelf:
            self.started = None
        else:
            if self.started is None:
                self.started = time
            self.longest_s = max(self.longest_s, time - self.started)
        self.grasped |= held == CAN
        self.wrong_object |= held is not None and held != CAN
        if held == CAN:
            self.released_in_tray = False
        elif self.held == CAN:
            self.released_in_tray = release_in_tray and self.longest_s + 1e-9 >= HOLD_S
        self.held = held

    def report(self, *, released: bool, supported: bool, inside: bool) -> dict:
        """Combine the observed process with current physical placement evidence."""
        hold_complete = self.longest_s + 1e-9 >= HOLD_S
        return {
            "grasped": self.grasped, "wrongObject": self.wrong_object,
            "heldOffShelfS": round(self.longest_s, 4), "holdComplete": hold_complete,
            "released": released, "releasedInTray": self.released_in_tray, "supportedByTray": supported,
            "insideTray": inside,
            "success": self.released_in_tray and not self.wrong_object and released and supported and inside,
        }


class StockTrayAssessment:
    """Sample MuJoCo substeps and report current placement from the same simulated world."""

    def __init__(self, sim: WorldSim):
        self.sim = sim
        self.episode = sim.episode
        self.time = sim.time
        self.progress = TrayProgress()
        self.close = sim.subscribe_steps(self._sample)

    def _reset_if_needed(self) -> None:
        if self.sim.episode != self.episode or self.sim.time < self.time:
            self.episode = self.sim.episode
            self.progress = TrayProgress()
        self.time = self.sim.time

    def _supported_by(self, support: str) -> bool:
        return any(relation.type == "supported-by" and relation.a["entity"] == CAN
                   and relation.b["entity"] == support for relation in self.sim._relations())

    def _sample(self) -> None:
        self._reset_if_needed()
        grip = self.sim.robots[ROBOT].grippers[GRIPPER]
        held = grip.contact_entity
        if held is not None or self.progress.held is not None:
            on_shelf = held == CAN and self._supported_by(SHELF)
            released = self.progress.held == CAN and held is None and not grip.closed and inside_tray(self.sim, CAN)
            self.progress.observe(self.time, held, on_shelf, release_in_tray=released)

    def report(self) -> dict:
        """Read a consistent result while the simulation may be advancing."""
        with self.sim.lock:
            self._reset_if_needed()
            grip = self.sim.robots[ROBOT].grippers[GRIPPER]
            return self.progress.report(released=not grip.closed and grip.contact_entity is None,
                                        supported=self._supported_by(TRAY), inside=inside_tray(self.sim, CAN))
