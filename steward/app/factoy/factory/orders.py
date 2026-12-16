"""Order acceptance, single-robot scheduling and durable order results."""

import json
from collections import Counter
from urllib.parse import urlencode
from uuid import uuid4

from steward.factory.case_reset import reset_database, reset_id
from steward.factory.http import database, now, quantity, required_text
from steward.factory.initialization import batch_id, order_lines, order_rows, validate_catalogue
from steward.net import HttpError, call

PENDING = "待处理"
ACTIVE = "处理中"
COMPLETE = "已完成"
SHORT = "缺货"
REVIEW = "待人工核对"
STAGES = ("查库存", "拣选", "交付")


class Orders:
    def __init__(self, path, delivery_point, material_url):
        self.path = path
        self.delivery_point = delivery_point
        self.material_url = material_url
        with database(path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY, delivery_point TEXT NOT NULL, status TEXT NOT NULL,
                session_id TEXT UNIQUE, stage TEXT, current_line_id TEXT, result_json TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS single_active_order ON orders(status) WHERE status = '处理中'")
            db.execute("""CREATE TABLE IF NOT EXISTS order_lines (
                order_id TEXT NOT NULL REFERENCES orders, line_id TEXT NOT NULL, line_no INTEGER NOT NULL,
                material_code TEXT NOT NULL, quantity INTEGER NOT NULL CHECK (quantity > 0),
                picked_quantity INTEGER CHECK (picked_quantity = quantity),
                PRIMARY KEY (order_id, line_id), UNIQUE (order_id, line_no)
            )""")

            db.execute("""CREATE TABLE IF NOT EXISTS order_initializations (
                batch_id TEXT PRIMARY KEY, orders_json TEXT NOT NULL, order_ids_json TEXT NOT NULL
            )""")

    def dispatch(self, method, path, query, body):
        match method, path:
            case "PUT", ("case-resets", key):
                return self.reset(reset_id(key))
            case "PUT", ("initializations", key):
                return self.initialize(batch_id(key), body)
            case "GET", ("initializations", key):
                with database(self.path) as db:
                    saved = db.execute("SELECT orders_json FROM order_initializations WHERE batch_id = ?",
                                       (batch_id(key),)).fetchone()
                    return {"orders": json.loads(saved["orders_json"]) if saved else None}
            case "POST", ("orders",):
                return self.create(body)
            case "GET", ("orders",):
                with database(self.path) as db:
                    return [self.view(row) for row in db.execute("SELECT * FROM orders ORDER BY created_at DESC")]
            case "GET", ("orders", order_id):
                with database(self.path) as db:
                    return self.detail(db, order_id)
            case "POST", ("orders", order_id, "claim"):
                return self.claim(order_id)
            case "PATCH", ("orders", order_id, "execution"):
                return self.execution(order_id, body)
            case "PUT", ("orders", order_id, "lines", line_id, "completion"):
                return self.complete_line(order_id, line_id, body)
            case "PUT", ("orders", order_id, "result"):
                return self.finish(order_id, body)
            case _:
                raise HttpError(404, "找不到订单接口")

    def reset(self, key):
        with reset_database(self.path, key) as db:
            if db is not None:
                if db.execute("SELECT 1 FROM orders WHERE status = ?", (ACTIVE,)).fetchone():
                    raise HttpError(409, "有订单正在执行，完成后才能重置")
                for table in ("order_lines", "orders", "order_initializations"):
                    db.execute(f"DELETE FROM {table}")
        return {"reset_id": key}

    def catalogue(self):
        return {row["material_code"] for row in call("GET", self.material_url + "/stock")}

    def create(self, body):
        entries = order_lines(body)
        validate_catalogue([{"lines": entries}], self.catalogue())
        with database(self.path, write=True) as db:
            return self.insert(db, entries)

    def insert(self, db, entries):
        order_id = f"O-{uuid4().hex[:16]}"
        t = now()
        db.execute("""INSERT INTO orders (order_id, delivery_point, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)""", (order_id, self.delivery_point, PENDING, t, t))
        db.executemany("INSERT INTO order_lines VALUES (?, ?, ?, ?, ?, NULL)",
                       [(order_id, f"L{i}", i, row["material_code"], row["quantity"])
                        for i, row in enumerate(entries, 1)])
        return self.detail(db, order_id)

    def initialize(self, key, body):
        orders = order_rows(body.get("orders"))
        encoded = json.dumps(orders, ensure_ascii=False)
        validate_catalogue(orders, self.catalogue())
        with database(self.path, write=True) as db:
            saved = db.execute("SELECT * FROM order_initializations WHERE batch_id = ?", (key,)).fetchone()
            if saved is not None:
                if saved["orders_json"] != encoded:
                    raise HttpError(409, "该批次编号已用于不同订单")
                return {"orders": [self.detail(db, order_id) for order_id in json.loads(saved["order_ids_json"])]}
            created = [self.insert(db, order["lines"]) for order in orders]
            ids = [order["order_id"] for order in created]
            db.execute("INSERT INTO order_initializations VALUES (?, ?, ?)", (key, encoded, json.dumps(ids)))
            return {"orders": created}

    @staticmethod
    def view(row):
        data = dict(row)
        result = data.pop("result_json")
        data["result"] = json.loads(result) if result else None
        return data

    def detail(self, db, order_id):
        row = db.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        if row is None:
            raise HttpError(404, "找不到订单")
        return self.view(row) | {"lines": [dict(line) for line in db.execute(
            "SELECT * FROM order_lines WHERE order_id = ? ORDER BY line_no", (order_id,),
        )]}

    def claim(self, order_id):
        with database(self.path, write=True) as db:
            order = self.detail(db, order_id)
            if order["status"] != PENDING:
                return {"claimed": False, "order": order}
            if db.execute("SELECT 1 FROM orders WHERE status = ?", (ACTIVE,)).fetchone():
                raise HttpError(409, "机器人正忙，请稍后启动本单")
            db.execute("UPDATE orders SET status = ?, updated_at = ? WHERE order_id = ?", (ACTIVE, now(), order_id))
            return {"claimed": True, "order": self.detail(db, order_id)}

    def stock_shortages(self, lines):
        needed = Counter()
        for line in lines:
            needed[line["material_code"]] += line["quantity"]
        try:
            stock = call("GET", self.material_url + "/stock", timeout=3)
        except (HttpError, OSError) as exc:
            raise HttpError(503, "无法核实全单库存，请稍后重试") from exc
        for row in stock:
            needed[row["material_code"]] -= row["available_quantity"]
        return +needed  # Keep only positive deficits.

    def check_stage(self, order, stage, line_id):
        previous = order["stage"]
        if (stage, line_id) == (previous, order["current_line_id"]):
            return
        pending = next((line for line in order["lines"] if line["picked_quantity"] is None), None)
        if stage == "查库存" and previous is None:
            return
        if stage == "拣选" and previous in ("查库存", "拣选"):
            if pending is None or line_id != pending["line_id"]:
                raise HttpError(409, "须按顺序拣选，当前项完成回写后才能进入下一项")
            if previous == "查库存" and self.stock_shortages(order["lines"]):
                raise HttpError(409, "全单库存不足，请核对短缺数量并回写缺货")
            return
        if stage == "交付" and previous == "拣选" and pending is None:
            return
        raise HttpError(409, "请依次查库存、逐项拣选，全部清单项完成后才能交付")

    def execution(self, order_id, body):
        with database(self.path, write=True) as db:
            order = self.detail(db, order_id)
            session = order["session_id"]
            if "session_id" in body:
                incoming = required_text(body, "session_id")
                if session and session != incoming:
                    raise HttpError(409, "订单已绑定一个 Ego 会话")
                if db.execute("SELECT 1 FROM orders WHERE session_id = ? AND order_id <> ?",
                              (incoming, order_id)).fetchone():
                    raise HttpError(409, "Ego 会话已被其他订单使用")
                session = incoming
            if order["status"] != ACTIVE:
                # A fast Harness turn can report its result before the observer sees the session ID.
                if order["status"] == PENDING or set(body) != {"session_id"}:
                    raise HttpError(409, "订单未在执行")
                db.execute("UPDATE orders SET session_id = ?, updated_at = ? WHERE order_id = ?", (session, now(), order_id))
                return self.detail(db, order_id)
            stage = body.get("stage", order["stage"])
            line_id = body.get("line_id", order["current_line_id"] if stage == "拣选" else None)
            if "stage" in body and stage not in STAGES:
                raise HttpError(400, "无效的执行阶段")
            if stage == "拣选" and not any(line["line_id"] == line_id for line in order["lines"]):
                raise HttpError(400, "拣选阶段须指定本单内的清单项")
            if stage != "拣选" and line_id is not None:
                raise HttpError(400, "仅在拣选阶段可指定当前清单项")
            self.check_stage(order, stage, line_id)
            db.execute("""UPDATE orders SET session_id = ?, stage = ?, current_line_id = ?, updated_at = ?
                WHERE order_id = ?""", (session, stage, line_id, now(), order_id))
            return self.detail(db, order_id)

    @staticmethod
    def line(db, order_id, line_id):
        row = db.execute("SELECT * FROM order_lines WHERE order_id = ? AND line_id = ?", (order_id, line_id)).fetchone()
        if row is None:
            raise HttpError(404, "找不到清单项")
        return dict(row)

    def complete_line(self, order_id, line_id, body):
        picked = quantity(body, "picked_quantity")
        with database(self.path) as db:
            line = self.line(db, order_id, line_id)
            if line["picked_quantity"] == picked:
                return line
        picks = call("GET", self.material_url + "/picks?" + urlencode({"order_id": order_id}))
        with database(self.path, write=True) as db:
            order = self.detail(db, order_id)
            line = self.line(db, order_id, line_id)
            if line["picked_quantity"] == picked:
                return line
            recorded = sum(pick["quantity"] for pick in picks if pick["line_id"] == line_id
                           and pick["material_code"] == line["material_code"])
            if order["status"] != ACTIVE or order["stage"] != "拣选" or order["current_line_id"] != line_id:
                raise HttpError(409, "只能回写当前拣选项")
            if picked != line["quantity"] or picked != recorded:
                raise HttpError(409, "清单项须拣足且确认扣减后才能完成")
            db.execute("UPDATE order_lines SET picked_quantity = ? WHERE order_id = ? AND line_id = ?",
                       (picked, order_id, line_id))
            db.execute("UPDATE orders SET updated_at = ? WHERE order_id = ?", (now(), order_id))
            return line | {"picked_quantity": picked}

    def check_shortages(self, order, shortages, by_line):
        if not isinstance(shortages, list) or not shortages:
            raise HttpError(400, "缺货结果须包含短缺列表")
        missing = {}
        for shortage in shortages:
            if not isinstance(shortage, dict):
                raise HttpError(400, "无效的短缺项")
            code = required_text(shortage, "material_code")
            if code in missing:
                raise HttpError(409, "同一物料的短缺量须合并上报")
            missing[code] = quantity(shortage, "missing_quantity")
        if order["stage"] == "查库存":
            if missing != self.stock_shortages(order["lines"]):
                raise HttpError(409, "短缺清单与全单库存差额不符")
        elif order["stage"] == "拣选":
            remaining = Counter()
            for line in order["lines"]:
                remaining[line["material_code"]] += line["quantity"] - by_line[line["line_id"]]
            if any(count > remaining[code] for code, count in missing.items()):
                raise HttpError(409, "短缺物料或数量超出本单剩余需求")
        else:
            raise HttpError(409, "仅在查库存或拣选阶段可回写缺货")

    def finish(self, order_id, body):
        status = required_text(body, "status")
        if status not in (COMPLETE, SHORT, REVIEW):
            raise HttpError(400, "无效的订单结果")
        result = {key: value for key, value in body.items() if key != "status"}
        if status == REVIEW:
            required_text(result, "reason")
        if status in (SHORT, REVIEW):
            try:
                picks = call("GET", self.material_url + "/picks?" + urlencode({"order_id": order_id}))
            except (HttpError, OSError) as exc:
                if status == SHORT:
                    raise HttpError(503, "无法核实已拣数量，请重试或转人工核对") from exc
                result["picked"] = None
            else:
                by_line = Counter()
                for pick in picks:
                    by_line[pick["line_id"]] += pick["quantity"]
                result["picked"] = [dict(line_id=key, quantity=value) for key, value in by_line.items()]
        with database(self.path, write=True) as db:
            order = self.detail(db, order_id)
            if status == REVIEW and "stage" not in result:
                result["stage"] = order["stage"] or "启动任务"
            if order["status"] == status and order["result"] == result:
                return order
            if order["status"] != ACTIVE:
                raise HttpError(409, "订单未在执行")
            if status == SHORT:
                self.check_shortages(order, result.get("shortages"), by_line)
            if status == COMPLETE and (
                order["stage"] != "交付" or any(line["picked_quantity"] is None for line in order["lines"])
                or result.get("delivery_point") != order["delivery_point"] or result.get("released") is not True
            ):
                raise HttpError(409, "确认齐套、指定位置放篮并释放后才能完成")
            db.execute("UPDATE orders SET status = ?, result_json = ?, current_line_id = NULL, updated_at = ? WHERE order_id = ?",
                       (status, json.dumps(result, ensure_ascii=False), now(), order_id))
            return self.detail(db, order_id)
