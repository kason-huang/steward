"""Record and independently verify a factory picking order for offline playback."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlencode

from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.net import HttpError, call, fetch


def stock(console):
    return {row["material_code"]: row["available_quantity"] for row in call("GET", console + "/api/stock")}


def supports(scene):
    return {(row["a"]["entity"], row["b"]["entity"]) for row in scene["relations"] if row["type"] == "supported-by"}


def capture(console, world, ego, output, max_seconds):
    config = read_config(DEFAULT_SCENE)
    initial = stock(console)
    codes = [slot["material_code"] for slot in config["slots"]]
    assert all(initial[code] > 0 for code in codes), initial
    basket = config["basket"]["entity"]
    delivery = config["delivery"]["entity"]
    assert (basket, "w:basket-table") in supports(call("GET", world + "/wca/scene")), "需要准备一个空篮"
    assert not any(b == basket for _, b in supports(call("GET", world + "/wca/scene"))), "篮内已有物料"
    for directory in ("frames/world", "frames/ego", "observations"):
        (output / directory).mkdir(parents=True, exist_ok=False)

    order = call("POST", console + "/api/orders", {
        "lines": [{"material_code": code, "quantity": 1} for code in codes],
    })
    order_id = order["order_id"]
    url = console + "/api/orders/" + order_id
    print(order_id, flush=True)
    timeline = {"title": "Cobot Magic 工厂拣料", "order_id": order_id, "material_names": {
        slot["material_code"]: slot["name"] for slot in config["slots"]
    }, "opening_stock": initial, "frames": [], "stages": [], "observations": []}
    frames = timeline["frames"]
    last_indices = {}
    started = monotonic()
    origin = None

    def set_camera(camera):
        call("POST", world + "/console/view", {"camera": camera, "fps": 3, "width": 576, "height": 432}, timeout=12)

    def photo(name, label, camera):
        query = urlencode({"camera": "free", "lookat": ",".join(map(str, camera["lookat"])),
                           "azimuth": camera["azimuth"], "elevation": camera["elevation"],
                           "distance": camera["distance"], "width": 720, "height": 540, "format": "jpeg"})
        _, data, _ = fetch(world + "/wca/render?" + query, timeout=10)
        relative = "observations/" + name + ".jpg"
        (output / relative).write_bytes(data)
        timeline["observations"].append({"image": relative, "label": label,
                                         "time": frames[-1]["time"] if frames else 0})

    def take_frame(view):
        return fetch(world + "/console/frame?" + urlencode({"view": view, "robot": config["robot"]}), timeout=5)

    def try_frames(pool, force=False, camera=None):
        nonlocal origin
        packets = list(pool.map(take_frame, ("world", "ego")))
        if any(status != 200 for status, _, _ in packets):
            return False
        if camera is not None:
            for _, _, headers in packets:
                captured = json.loads(headers["X-Frame-Camera"])
                if any(captured.get(key) != value for key, value in camera.items()):
                    return False
        ids = [headers["X-Frame-Index"] for _, _, headers in packets]
        if ids == last_indices.get("pair"):
            return False
        _, _, headers = packets[0]
        sim = json.loads(headers["X-Frame-Meta"]).get("t")
        if sim is None:
            sim = call("GET", world + "/wca/status", timeout=3)["t"]
        if origin is None:
            origin = sim
        stamp = round(sim - origin, 3)
        if frames and stamp < frames[-1]["time"] + (0.02 if force else 0.8):
            return False
        frame = {"time": stamp}
        for name, (_, data, _) in zip(("world", "ego"), packets):
            relative = f"frames/{name}/{len(frames):05}.jpg"
            (output / relative).write_bytes(data)
            frame[name] = relative
        last_indices["pair"] = ids
        frames.append(frame)
        return True

    def wait_frame(pool, camera=None):
        end = monotonic() + 20
        while monotonic() < end:
            try:
                if try_frames(pool, force=True, camera=camera):
                    return
            except (HttpError, OSError):
                pass
            sleep(0.3)
        raise RuntimeError("无法取得双视图画面")

    last = None
    seen_basket = False
    def observe(order):
        nonlocal last, seen_basket
        quantities = {row["material_code"]: row["confirmed_quantity"] for row in order["lines"]}
        signature = (order["status"], order["stage"], tuple(quantities.items()))
        if signature == last:
            return
        last = signature
        entry = {"time": frames[-1]["time"], "status": order["status"], "stage": order["stage"],
                 "picked": quantities, "stock": stock(console)}
        timeline["stages"].append(entry)
        print(signature, flush=True)
        if not seen_basket and order["stage"] == "交付" and order["status"] == "处理中":
            actual = supports(call("GET", world + "/wca/scene", timeout=5))
            if (basket, "w:basket-table") in actual and sum(b == basket for _, b in actual) == len(codes):
                photo("basket-before-delivery", "提篮前 · 两种零件齐套", config["view_presets"]["basket"])
                seen_basket = True

    try:
        set_camera(config["view"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            wait_frame(pool, camera=config["view"])
            photo("rack-and-basket", "货架与拣料篮 · 蓝色零件近景", config["view_presets"]["basket"])
            observe(call("GET", url))
            assert call("POST", url + "/start")["claimed"]
            last_poll = 0
            while monotonic() - started < max_seconds:
                try:
                    try_frames(pool)
                    if monotonic() - last_poll >= 2:
                        last_poll = monotonic()
                        order = call("GET", url, timeout=6)
                        observe(order)
                        if order["status"] != "处理中":
                            break
                except (HttpError, OSError) as exc:
                    print(f"录制读请求重试: {exc}", flush=True)
                sleep(0.6)
            else:
                raise RuntimeError("订单在录制预算内未结束")

            assert order["status"] == "已完成", order["result"]
            assert order["result"] == {"delivery_point": config["delivery"]["code"], "released": True}, order["result"]
            assert all(row["quantity"] == row["picked_quantity"] == row["confirmed_quantity"] == 1
                       for row in order["lines"]), order["lines"]
            final = stock(console)
            assert all(final[code] == initial[code] - 1 for code in codes), final
            actual = supports(call("GET", world + "/wca/scene"))
            contents = sorted(a for a, b in actual if b == basket)
            assert len(contents) == len(codes) and all(any(item.startswith("w:" + slot["location_code"] + "-")
                       for item in contents) for slot in config["slots"]), contents
            assert (basket, delivery) in actual, actual
            robot = call("GET", ego + "/ego/summary")["self"]
            assert not robot.get("holding") and not any((robot.get("holdingByGripper") or {}).values()), robot
            calls = call("GET", url + "/diagnostics")["business_calls"]
            success = [call for call in calls if call["status"] == 200]
            assert any(call["service"] == "inventory" and call["path"].startswith("/stock") for call in success)
            assert sum(call["service"] == "inventory" and call["method"] == "PUT"
                       and call["path"].startswith("/picks/") for call in success) >= len(codes)
            assert sum(call["path"].endswith("/completion") for call in success) >= len(codes)
            assert any(call["path"].endswith("/result") for call in success)
            timeline["business_calls"] = [
                {**{key: entry[key] for key in ("service", "method", "path", "status", "purpose")},
                 "time": round(max(0, entry["sim_time"] - origin), 3) if entry["sim_time"] is not None else None}
                for entry in calls
            ]
            timeline["verdict"] = {"status": "PASS", "delivery": order["result"], "contents": contents,
                                   "closing_stock": final, "order_picks": order["picks"],
                                   "checks": ["两项各拣 1 件", "两种库存各扣 1 件", "篮内两种实物齐套",
                                              "篮子由 D01 交付台支撑", "夹爪已松开", "整单结果已回写"]}
            wait_frame(pool)
            camera = config["view_presets"]["delivery"]
            set_camera(camera)
            wait_frame(pool, camera=camera)
            photo("delivery-result", "D01 交付近景 · 蓝色、黄色零件均在篮内", camera)
            print("PASS", len(frames), contents, final, flush=True)
    finally:
        (output / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("console", "world", "ego"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-seconds", type=int, default=1900)
    args = parser.parse_args()
    capture(args.console, args.world, args.ego, args.output, args.max_seconds)


if __name__ == "__main__":
    main()
