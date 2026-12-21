"""Load inference endpoints and model requirements without importing a model server."""
import os
from pathlib import Path
import tomllib
from urllib.parse import urlsplit

from .runtime import Policy, Space


def default_path() -> Path:
    packaged = Path(__file__).with_name("policies.toml")
    if packaged.is_file():
        return packaged
    return Path(__file__).resolve().parents[3] / "config" / "policies.toml"


def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value.strip()


def _positive(value, field: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _policy(row: dict, default: str) -> Policy:
    name = _text(row.get("id"), "id")
    url = row.get("url")
    if name == default:
        url = os.environ.get("STEWARD_POLICY_URL", url)
    url = _text(url, "url")
    parsed = urlsplit(url)
    if (parsed.scheme not in {"ws", "wss"} or not parsed.hostname or parsed.port == 0
            or parsed.fragment or parsed.username is not None or any(c.isspace() for c in url)):
        raise ValueError(f"invalid WebSocket URL for {name}")
    cameras = row.get("cameras")
    if not isinstance(cameras, list):
        raise ValueError("cameras must be an ordered list")
    cameras = tuple(_text(c, "camera") for c in cameras)
    if len(set(cameras)) != len(cameras):
        raise ValueError("duplicate camera")
    space = Space(
        body=_text(row.get("embodiment"), "embodiment"),
        cameras=cameras,
        action=_text(row.get("action_space"), "action_space"),
        dimensions=_positive(row.get("action_dimensions"), "action_dimensions"),
        hz=_positive(row.get("control_hz"), "control_hz"),
        state=_text(row.get("state_space"), "state_space"),
    )
    return Policy(name, space, _text(row.get("description", name), "description"),
                  _positive(row.get("action_chunk_size"), "action_chunk_size"), url)


def load_policies() -> tuple[list[Policy], str]:
    """Read a registry once per Ego runtime. A URL override targets only the selected default."""
    path = Path(os.environ.get("STEWARD_POLICY_CONFIG") or default_path())
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
        rows = data.get("policies")
        if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
            raise ValueError("expected one or more [[policies]] tables")
        default = _text(os.environ.get("STEWARD_DEFAULT_POLICY", data.get("default", rows[0].get("id"))),
                        "default")
        specs = [_policy(row, default) for row in rows]
        names = {spec.name for spec in specs}
        if len(names) != len(specs):
            raise ValueError("duplicate policy id")
        if default not in names:
            raise ValueError(f"unknown default policy {default!r}")
        return specs, default
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot load policy registry {path}: {exc}") from exc
