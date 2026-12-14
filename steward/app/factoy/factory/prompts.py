"""Read order-scoped request bodies, with a labelled fallback for older sessions."""

import gzip
import json
import re
from pathlib import Path

import zstandard

from steward.net import Binary, HttpError

DEFAULT_HOME = Path(__file__).resolve().parents[3] / "var/dsh/robot-1"


def prompts(home, order, number=None):
    session = order.get("session_id") or ""
    oid = order["order_id"]
    if not re.fullmatch(r"O-[0-9a-f]{16}", oid) or not re.fullmatch(r"session-[0-9a-f-]{36}", session):
        if number is None:
            return {"source": "empty", "times": []}
        raise HttpError(404, "本单没有对应请求")
    folder = home / "factory-prompts" / oid / session
    files = sorted((tuple(map(int, p.name.split(".")[0].split("-"))), p)
                   for p in folder.glob("*.json.gz") if re.fullmatch(r"\d+-\d+-\d+\.json\.gz", p.name))
    if files:
        if number is None:
            return {"source": "request", "times": [key[0] for key, _ in files]}
        index = request_index(number, len(files))
        return Binary(gzip.decompress(files[index][1].read_bytes()), "application/json; charset=utf-8")
    path = next((home / "sessions").glob(f"*/{session}/session.v4.jsonl.zstd"), None)
    if path:
        with path.open("rb") as fh, zstandard.ZstdDecompressor().stream_reader(fh) as reader:
            rows = [json.loads(line) for line in reader.read().splitlines() if line.endswith(b"}")]
        if rows and rows[0].get("id") == session and any(
            row["type"] == "user/message" and f"执行工厂订单 {oid}。" in str(row["data"]["content"]) for row in rows
        ):
            return history(rows, number)
    if number is None:
        return {"source": "empty", "times": []}
    raise HttpError(404, "本单没有对应请求")


def request_index(number, size):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", number) or int(number) > size:
        raise HttpError(404, "找不到该次请求")
    return int(number) - 1


def history(rows, number):
    # Session events describe logical steps, not transport retries or exact wire encoding.
    steps = [row for row in rows if row["type"] == "step/start"]
    if number is None:
        return {"source": "history", "times": [row["time"] for row in steps]}
    target = steps[request_index(number, len(steps))]["seq"]
    result = {"messages": []}
    for row in rows[1:]:
        kind, data = row["type"], row["data"]
        if row["seq"] > target and kind in ("assistant/message", "step/end", "step/start"):
            break
        if kind == "request/header":
            header = data["header"]
            result.update(config=header["config"], tools=header["tools"])
        elif kind == "request/context":
            result["model"] = data["model"]
        elif kind in ("user/message", "system/message", "assistant/message", "tool/result"):
            message = data if kind == "user/message" else data["message"]
            result["messages"].append({k: message[k] for k in ("role", "content", "toolCallId", "isError") if k in message})
    return result
