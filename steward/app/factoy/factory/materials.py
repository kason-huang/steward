"""Warehouse catalogue, inventory balances and idempotent confirmed picks."""

from steward.factory.case_reset import reset_database, reset_id
from steward.factory.http import database, now, quantity, required_text
from steward.factory.initialization import material_rows
from urllib.parse import quote

from steward.net import HttpError, call


class Materials:
    def __init__(self, path, slots, orders_url):
        self.path = path
        self.orders_url = orders_url.rstrip("/")
        with database(path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS materials (
                material_code TEXT PRIMARY KEY, name TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS stock (
                location_code TEXT PRIMARY KEY, material_code TEXT NOT NULL REFERENCES materials,
                available_quantity INTEGER NOT NULL CHECK (available_quantity >= 0)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS picks (
                pick_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, line_id TEXT NOT NULL,
                material_code TEXT NOT NULL REFERENCES materials, location_code TEXT NOT NULL REFERENCES stock,
                quantity INTEGER NOT NULL CHECK (quantity > 0), recorded_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS picks_by_order ON picks(order_id, line_id)")
            for slot in slots:
                code, name, location = (required_text(slot, key) for key in ("material_code", "name", "location_code"))
                db.execute("INSERT OR IGNORE INTO materials VALUES (?, ?)", (code, name))
                db.execute("INSERT OR IGNORE INTO stock VALUES (?, ?, ?)", (location, code, quantity(slot, minimum=0)))
                saved = db.execute("SELECT material_code FROM stock WHERE location_code = ?", (location,)).fetchone()
                if saved["material_code"] != code:
                    raise ValueError(f"库位 {location} 已有库存账目，请为新场景准备独立库存库")

    def dispatch(self, method, path, query, body):
        if method == "PUT" and len(path) == 2 and path[0] == "case-resets":
            return self.reset(reset_id(path[1]), body)
        if method == "POST" and path == ("initialization",):
            return self.initialize(body)
        if method == "GET" and path == ("stock",):
            return self.stock(query)
        if method == "GET" and path == ("picks",):
            with database(self.path) as db:
                return [dict(row) for row in db.execute(
                    "SELECT * FROM picks WHERE order_id = ? ORDER BY recorded_at, pick_id",
                    (required_text(query, "order_id"),),
                )]
        if method == "PUT" and len(path) == 2 and path[0] == "picks":
            return self.pick(path[1], body)
        if method == "PATCH" and len(path) == 2 and path[0] == "stock":
            with database(self.path, write=True) as db:
                current = db.execute(
                    "UPDATE stock SET available_quantity = ? WHERE location_code = ? RETURNING *",
                    (quantity(body, "available_quantity", minimum=0), path[1]),
                ).fetchone()
                if current is None:
                    raise HttpError(404, "找不到库位")
                return dict(current)
        raise HttpError(404, "找不到物料接口")

    def reset(self, key, body):
        materials = material_rows(body.get("materials"))
        if not materials or len({row["material_code"] for row in materials}) != len(materials):
            raise HttpError(400, "案例库存不能为空且每种物料须对应一个库位")
        with reset_database(self.path, key) as db:
            if db is not None:
                for table in ("picks", "stock", "materials"):
                    db.execute(f"DELETE FROM {table}")
                for row in materials:
                    code = row["material_code"]
                    db.execute("INSERT INTO materials VALUES (?, ?)", (code, row["name"]))
                    db.execute("INSERT INTO stock VALUES (?, ?, ?)", (row["location_code"], code, row["quantity"]))
        return {"reset_id": key}

    def initialize(self, body):
        added = []
        kept = []
        with database(self.path, write=True) as db:
            for row in material_rows(body.get("materials")):
                code, name, location, count = (row[key] for key in ("material_code", "name", "location_code", "quantity"))
                db.execute("INSERT OR IGNORE INTO materials VALUES (?, ?)", (code, name))
                saved_name = db.execute("SELECT name FROM materials WHERE material_code = ?", (code,)).fetchone()["name"]
                if saved_name != name:
                    raise HttpError(409, f"物料 {code} 已登记为「{saved_name}」")
                inserted = db.execute("INSERT OR IGNORE INTO stock VALUES (?, ?, ?)", (location, code, count))
                saved = db.execute("SELECT * FROM stock WHERE location_code = ?", (location,)).fetchone()
                if saved["material_code"] != code:
                    raise HttpError(409, f"库位 {location} 已分配给物料 {saved['material_code']}")
                (added if inserted.rowcount else kept).append(dict(saved) | {"name": name})
        return {"added": added, "kept": kept}

    def stock(self, query):
        with database(self.path) as db:
            rows = db.execute("""SELECT stock.*, materials.name FROM stock JOIN materials USING (material_code)
                WHERE (? IS NULL OR material_code = ?) ORDER BY material_code, location_code""",
                (query.get("material_code"), query.get("material_code")))
            needle = query.get("q", "").casefold()
            return [dict(row) for row in rows if needle in row["name"].casefold() or needle in row["material_code"].casefold()]

    def pick(self, pick_id, body):
        record = {key: required_text(body, key) for key in ("order_id", "line_id", "material_code", "location_code")}
        record["quantity"] = quantity(body)
        with database(self.path, write=True) as db:
            existing = db.execute("SELECT * FROM picks WHERE pick_id = ?", (pick_id,)).fetchone()
            if existing:
                if any(existing[key] != value for key, value in record.items()):
                    raise HttpError(409, "同一取料记录 ID 的内容不一致")
                return dict(existing)
            order_id, line_id = record["order_id"], record["line_id"]
            order = call("GET", self.orders_url + "/orders/" + quote(order_id, safe=""))
            line = next((item for item in order["lines"] if item["line_id"] == line_id), None)
            if order["status"] != "处理中" or order["stage"] != "拣选" or order["current_line_id"] != line_id:
                raise HttpError(409, "只能为当前拣选项登记取料")
            if line is None or line["material_code"] != record["material_code"]:
                raise HttpError(409, "取料记录须对应正在处理订单的物料清单")
            confirmed = db.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM picks WHERE order_id = ? AND line_id = ?",
                (order_id, line_id),
            ).fetchone()[0]
            if confirmed + record["quantity"] > line["quantity"]:
                raise HttpError(409, "取料数量超过清单项需求")
            updated = db.execute(
                """UPDATE stock SET available_quantity = available_quantity - ?
                WHERE location_code = ? AND material_code = ? AND available_quantity >= ?""",
                (record["quantity"], record["location_code"], record["material_code"], record["quantity"]),
            )
            if not updated.rowcount:
                raise HttpError(409, "库位、物料或库存与取料记录不匹配")
            record.update(pick_id=pick_id, recorded_at=now())
            db.execute("""INSERT INTO picks VALUES (
                :pick_id, :order_id, :line_id, :material_code, :location_code, :quantity, :recorded_at
            )""", record)
            return record
