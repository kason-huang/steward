"""Verify one interchangeable bag leaves its source and reaches the order basket in Inventory."""

from dataclasses import dataclass
from math import cos, sin

from steward.inventory.isaac_contacts import CONTACT_FORCE_N
from steward.net import HttpError, call

# The stock uses one interchangeable SKU per listed bin.
BAG_SLOTS = {"M01": "top_0", "M04": "middle_0"}


@dataclass
class Transfer:
    line_id: str
    slot: str
    source: frozenset[str]
    basket: frozenset[str]
    stamp: float
    basket_center: tuple[float, ...]
    lifted: str | None = None


def _inside(item, container, *, rim, wall=0):
    x, y, z = item["center"]
    cx, cy, cz = container["center"]
    width, depth, height = container["size"]
    c, s = cos(container["yaw"]), sin(container["yaw"])
    dx, dy = x - cx, y - cy
    return (abs(c * dx + s * dy) <= width / 2 - wall
            and abs(-s * dx + c * dy) <= depth / 2 - wall
            and cz - height / 2 <= z <= rim)


class SingleBagPicking:
    """Use one world snapshot per check and keep verification private to the order relay."""

    def __init__(self, world, config):
        self.world = world
        self.robot = config["robot"]
        self.basket = config["basket"]["entity"]
        self.pending = None
        self.approved = {}
        self.unconfirmed = None

    def _snapshot(self, slot):
        state = call("GET", self.world + "/console/state", timeout=8)
        objects = {item["id"]: item for item in state.get("groundTruth", [])}
        heights = state.get("inventoryBinHeights", {}).get(slot)
        source = objects.get("w:bin/" + slot)
        basket = objects.get(self.basket)
        robot = state.get("holding", {}).get(self.robot)
        if state.get("scenario") != "inventory" or not all((heights, source, basket, robot)):
            raise HttpError(409, "无法读取料框、篮子或夹爪状态")
        if not basket["upright"]:
            raise HttpError(409, "拣料篮未直立")
        held = [gripper for gripper in robot["grippers"].values() if gripper["holding"]]
        released = all(gripper["state"] == "open" and not gripper["holding"]
                       for gripper in robot["grippers"].values())
        items = {key: item for key, item in objects.items()
                 if item["category"].endswith("-cable-bag") or item["category"].startswith("carton-")}
        from_source = frozenset(key for key, item in items.items()
                                if _inside(item, source, rim=heights["rim"]))
        in_basket = frozenset(key for key, item in items.items()
                              if _inside(item, basket, rim=basket["center"][2] + basket["size"][2] / 2,
                                         wall=0.008))
        return state["t"], heights, items, from_source, in_basket, held, released, tuple(basket["center"])

    def prepare(self, slot, line_id):
        if self.unconfirmed is not None:
            raise HttpError(409, "请先使用原记录 ID 确认上次扣减")
        stamp, heights, items, source, basket, held, _, center = self._snapshot(slot)
        if held:
            raise HttpError(409, "请先核对夹爪内已有的物品")
        if self.pending:
            previous = self.pending
            if ((previous.line_id, previous.slot, previous.source, previous.basket) != (line_id, slot, source, basket)
                    or self._basket_moved(previous, center)):
                raise HttpError(409, "上次取料改变了源框或篮内物料，请先核对现场")
        if not any(key.startswith("w:" + slot + "/") and items[key]["category"] == "fiber-cable-bag"
                   for key in source):
            raise HttpError(409, "源框内没有可核对的同类线缆袋")
        self.pending = Transfer(line_id, slot, source, basket, stamp, center)
        return {"floor_min_z_m": heights["floor_min"], "floor_z_m": heights["floor"],
                "rim_z_m": heights["rim"]}

    def lifted(self, line_id):
        transfer = self.pending
        if not transfer or line_id != transfer.line_id:
            raise HttpError(409, "请先为当前清单项准备单件验件")
        stamp, heights, items, source, basket, held, _, center = self._snapshot(transfer.slot)
        removed = transfer.source - source
        if (stamp <= transfer.stamp or len(held) != 1 or removed != {grip["holding"] for grip in held}
                or basket != transfer.basket or source - transfer.source or self._basket_moved(transfer, center)):
            raise HttpError(409, "无法确认只从源框带起一件，请检查多件、掉落或空夹")
        grip = held[0]
        forces = grip.get("contactForcesN", [])
        if len(forces) != 2 or min(forces) <= CONTACT_FORCE_N or grip.get("otherContactN", float("inf")) > CONTACT_FORCE_N:
            raise HttpError(409, "未确认两侧夹指独立承重，请保持现场并核对")
        bag = grip["holding"]
        if (not bag.startswith("w:" + transfer.slot + "/") or items[bag]["category"] != "fiber-cable-bag"
                or items[bag]["center"][2] <= heights["rim"]):
            raise HttpError(409, "未确认同类线缆袋已抬过源框箱沿")
        transfer.lifted = bag
        transfer.stamp = stamp
        return {"verified_quantity": 1}

    def authorize(self, pick_id, body):
        # The same request can be replayed after a lost response. A new ID needs a new transfer.
        approved = self.approved.get(pick_id)
        if approved is not None:
            if approved != body:
                raise HttpError(409, "同一取料记录 ID 的内容不一致")
            return
        if self.unconfirmed is not None:
            raise HttpError(409, "请先使用原记录 ID 确认上次扣减")
        transfer = self.pending
        if (not transfer or not transfer.lifted or type(body.get("quantity")) is not int or body["quantity"] != 1
                or body.get("line_id") != transfer.line_id or body.get("location_code") != transfer.slot):
            raise HttpError(409, "扣减前须完成当前清单项的单件抬升核对")
        stamp, _, _, source, basket, _, released, center = self._snapshot(transfer.slot)
        if (stamp <= transfer.stamp or not released or source != transfer.source - {transfer.lifted}
                or basket != transfer.basket | {transfer.lifted} or self._basket_moved(transfer, center)):
            raise HttpError(409, "无法确认恰好一件已入篮并松手，库存未扣减")
        self.approved[pick_id] = dict(body)
        self.unconfirmed = pick_id
        self.pending = None

    def confirm(self, pick_id):
        if self.unconfirmed == pick_id:
            self.unconfirmed = None

    @staticmethod
    def _basket_moved(transfer, center):
        return any(abs(a - b) > 0.025 for a, b in zip(transfer.basket_center, center, strict=True))
