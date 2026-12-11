"""Serve the factory workspace and relay its Steward inspection requests."""

from html import escape
from pathlib import Path
from urllib.parse import urlencode

from steward.net import Binary, NO_CONTENT, call, fetch


WORKSPACE_HTML = Path(__file__).with_name("workspace.html")

READ_JSON = {
    ("console", "state"),
    ("console", "thinking"),
    ("console", "localization"),
    ("console", "view"),
}
READ_IMAGES = {("console", "frame"), ("console", "segmentation"), ("wca", "render")}
VIEW = ("console", "view")


def workspace_page(order_id):
    page = WORKSPACE_HTML.read_text(encoding="utf-8")
    page = page.replace("__FACTORY_ORDER_ID__", escape(order_id, quote=True), 1)
    return Binary(page.encode(), "text/html; charset=utf-8")


def world_resource(world, method, path, query, body):
    url = f"{world}/{'/'.join(path)}"
    if query:
        url += "?" + urlencode(query)
    if (method == "GET" and path in READ_JSON) or (method == "POST" and path == VIEW):
        return call(method, url, body if method == "POST" else None, timeout=8)
    if method == "GET" and path in READ_IMAGES:
        status, content, headers = fetch(url, timeout=5)
        if status == 204:
            return NO_CONTENT
        extra = {name: value for name, value in headers.items()
                 if name.lower() in {"x-frame-index", "x-frame-camera", "x-render-fps"}}
        return Binary(content, headers.get("Content-Type", "image/jpeg"), extra)
    return None
