"""World-side physical results for a guest visit."""

from __future__ import annotations

from typing import TYPE_CHECKING

from steward.authoring.host_guests import BOOK, DISTRACTOR, OREO, SHELF, SIDE_TABLE, SPRITE, TRAY
from steward.world.stock_wooden_tray import inside_tray

if TYPE_CHECKING:
    from steward.world.sim import WorldSim


def assess_host_guests(sim: WorldSim, *, termination_reason: str | None = None,
                       original: bool = False) -> dict:
    """Read all placement results from one physics state in the current episode."""
    with sim.lock:
        supports = {(relation.a["entity"], relation.b["entity"])
                    for relation in sim._relations() if relation.type == "supported-by"}
        held = {entity for robot in sim.robots.values() for grip in robot.grippers.values()
                for entity in (grip.held, grip.contact_entity) if entity is not None}
        tray_inner_xy = None
        if original:
            tray = sim.entity_obb(TRAY)
            tray_inner_xy = (tray.size[0] / 2 - 0.012, tray.size[1] / 2 - 0.012)
        items = {}
        for label, entity, destination in (("sprite", SPRITE, TRAY), ("oreo", OREO, TRAY),
                                            ("book", BOOK, SIDE_TABLE)):
            released = entity not in held
            supported = (entity, destination) in supports
            result = {"released": released, "supported": supported}
            if destination == TRAY:
                inside = (inside_tray(sim, entity, tray_inner_xy) if tray_inner_xy is not None
                          else inside_tray(sim, entity))
                result["insideTray"] = inside
                supported = supported and inside
            items[label] = {**result, "success": released and supported}
        distractors = [DISTRACTOR]
        if original:
            distractors.extend(entity.id for entity in sim.template.entities
                               if entity.id.startswith("w:shelf-tier"))
        distractor = all((entity, SHELF) in supports and entity not in held for entity in distractors)
        return {"episode": sim.episode, "items": items, "distractorOnShelf": distractor,
                "success": distractor and all(item["success"] for item in items.values()),
                "terminationReason": termination_reason}
