"""Coordinate a retryable reset of the factory case and archive its databases."""

import json
import re
from contextlib import contextmanager
from secrets import token_urlsafe

from steward.factory.http import database
from steward.factory.scene import build, validate_config
from steward.net import HttpError, call


def reset_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise HttpError(400, "无效的案例重置编号")
    return value


def case_config(config):
    slots = config["slots"]
    if len({slot["material_code"] for slot in slots}) != len(slots):
        raise HttpError(400, "案例重置要求每种物料对应一个库位")
    try:
        return validate_config({**config, "slots": slots})
    except ValueError as exc:
        raise HttpError(400, str(exc)) from exc


@contextmanager
def reset_database(path, key):
    """Archive and replace one database once per reset identifier."""
    with database(path, write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS case_resets (id TEXT PRIMARY KEY)")
        if db.execute("SELECT 1 FROM case_resets WHERE id = ?", (key,)).fetchone():
            yield None
            return
        folder = path.parent / "case-reset-archives" / key
        folder.mkdir(parents=True, exist_ok=True)
        archive = folder / (path.stem + ".sql")
        temporary = archive.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            for line in db.iterdump():
                stream.write(line + "\n")
        temporary.replace(archive)
        yield db
        db.execute("INSERT INTO case_resets VALUES (?)", (key,))


def reload_case(host, episode, key, config):
    if not isinstance(config, dict):
        raise HttpError(400, "缺少工厂场景配置")
    config = case_config(config)
    archive = host.authoring.root / "case-reset-archives" / reset_id(key) / "scene.json"
    if host.sim is not None and not archive.exists():
        archive.parent.mkdir(parents=True, exist_ok=True)
        temp = archive.with_suffix(".tmp")
        temp.write_text(json.dumps(host.sim.world_state(), ensure_ascii=False), encoding="utf-8")
        temp.replace(archive)
    if config["name"] == "inventory":
        if not host.isaac_python:
            raise HttpError(409, "Inventory 拣料需要 Isaac Sim")
    else:
        build(config, host.authoring.root)
    # The rebuilt case starts at time zero. Retire the runtime and its waits for the old clock.
    result = episode({}, {"action": "load", "scenario": config["name"], "body": None}, restart_ego=True)
    host.clear_transcripts()
    return result


class CaseReset:
    def __init__(self, journal):
        self.journal = journal

    def read(self):
        try:
            return json.loads(self.journal.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def write(self, entry):
        temp = self.journal.with_suffix(".tmp")
        temp.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.journal)

    def result_path(self, key):
        return self.journal.with_name("case-reset-results") / (key + ".json")

    def pending(self):
        entry = self.read()
        return bool(entry and not entry["done"])

    def ensure_available(self):
        if self.pending():
            raise HttpError(409, "案例重置尚未完成，请在数据初始化页重试")

    def execute(self, console, key):
        current = self.read()
        if current and current["done"] and current["id"] == key:
            return current["result"]
        try:
            return json.loads(self.result_path(key).read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        if console.running is not None or any(
            order["status"] == "处理中" for order in call("GET", console.orders + "/orders", timeout=8)
        ):
            raise HttpError(409, "有订单正在执行，完成后才能重置")
        if current and current["done"]:
            archive = self.result_path(current["id"])
            archive.parent.mkdir(parents=True, exist_ok=True)
            temp = archive.with_suffix(".tmp")
            temp.write_text(json.dumps(current["result"], ensure_ascii=False), encoding="utf-8")
            temp.replace(archive)
        if not current or current["done"]:
            current = {"id": key, "token": token_urlsafe(24), "config": case_config(console.config), "done": False}
        key, token, config = (current[field] for field in ("id", "token", "config"))
        reservation = {"order_id": key, "token": token}
        console.control("reserve-reset", key, token)
        try:
            self.write(current)
            call("POST", console.world + "/console/factory/case-reset", reservation | {"config": config}, timeout=100)
            console.control("renew", key, token)
            call("PUT", console.orders + "/case-resets/" + key, {}, timeout=20)
            console.control("renew", key, token)
            slots = [{field: row[field] for field in ("material_code", "name", "location_code", "quantity")}
                     for row in config["slots"]]
            call("PUT", console.materials + "/case-resets/" + key, {"materials": slots}, timeout=20)
            state = call("GET", console.world + "/console/state", timeout=8)
            settings = state.get("viewSettings") or {"fps": 3, "width": 480, "height": 360}
            call("POST", console.world + "/console/view", {"camera": config["view"], **{
                field: settings[field] for field in ("fps", "width", "height")
            }}, timeout=10)
            result = {"reset_id": key, "scenario": config["name"], "materials": slots}
            self.write(current | {"done": True, "result": result})
            return result
        finally:
            console.release(key, token)
