"""Validation and service coordination for factory business data setup."""

import re

from steward.factory.http import quantity, required_text
from steward.net import HttpError, call


def batch_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value):
        raise HttpError(400, "需要有效的数据批次编号")
    return value


def material_rows(rows):
    if not isinstance(rows, list):
        raise HttpError(400, "物料须为列表")
    result = []
    names = {}
    locations = set()
    for row in rows:
        if not isinstance(row, dict):
            raise HttpError(400, "每行物料须为对象")
        code, name, location = (required_text(row, key) for key in ("material_code", "name", "location_code"))
        if location in locations:
            raise HttpError(400, f"库位 {location} 在本批次中重复")
        if names.setdefault(code, name) != name:
            raise HttpError(400, f"物料 {code} 在本批次中使用了不同名称")
        locations.add(location)
        result.append({"material_code": code, "name": name, "location_code": location,
                       "quantity": quantity(row, minimum=0)})
    return result


def order_lines(order):
    if not isinstance(order, dict) or set(order) != {"lines"} or not isinstance(order["lines"], list) or not order["lines"]:
        raise HttpError(400, "建单仅需提交含有物料和数量的清单")
    result = []
    for row in order["lines"]:
        if not isinstance(row, dict):
            raise HttpError(400, "每个清单项须为对象")
        result.append({"material_code": required_text(row, "material_code"), "quantity": quantity(row)})
    return result


def order_rows(rows):
    if not isinstance(rows, list):
        raise HttpError(400, "订单须为列表")
    return [{"lines": order_lines(order)} for order in rows]


def validate_catalogue(orders, catalogue):
    if unknown := sorted({row["material_code"] for order in orders for row in order["lines"]} - catalogue):
        raise HttpError(400, "订单包含不存在的物料：" + "、".join(unknown))


def initialize(orders_url, materials_url, body):
    key = batch_id(body.get("batch_id"))
    materials = material_rows(body.get("materials", []))
    orders = order_rows(body.get("orders", []))
    if not materials and not orders:
        raise HttpError(400, "至少填写一行物料或一张订单")
    current = call("GET", materials_url + "/stock")
    catalogue = {row["material_code"] for row in current + materials}
    validate_catalogue(orders, catalogue)
    batch_url = orders_url + "/initializations/" + key
    if orders:
        saved = call("GET", batch_url)["orders"]
        if saved is not None and saved != orders:
            raise HttpError(409, "该批次编号已用于不同订单")
    inventory = call("POST", materials_url + "/initialization", {"materials": materials}) if materials else {
        "added": [], "kept": [],
    }
    created = {"orders": []}
    if orders:
        try:
            created = call("PUT", batch_url, {"orders": orders})
        except OSError as exc:
            raise HttpError(503, "订单初始化结果暂未确认。请重试同一批数据，已有库存会保留。") from exc
    return {"materials": inventory, "orders": created["orders"]}
