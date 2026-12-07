"""File-backed skill definitions, session selections and independent S2 rules."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


def _directory() -> Path:
    override = os.environ.get("STEWARD_SESSION_SKILLS_DIR")
    if override:
        return Path(override)
    installed = Path(__file__).parent / "config" / "session-skills"
    return installed if installed.is_dir() else Path(__file__).resolve().parents[2] / "config" / "session-skills"


def _text(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or invalid {key}: {row!r}")
    return value


def _unique(index, key, value):
    if key in index:
        raise ValueError(f"duplicate skill configuration entry: {key}")
    index[key] = value


class SkillCatalog:
    def __init__(self, directory: Path | None = None):
        directory = directory or _directory()
        self.implementations = {}
        self.presets = {}
        self.rules = {}
        skill_ids = {}
        implementation_ids = {}
        native_targets = {}
        for path in sorted((directory / "catalog").glob("*.json")):
            for skill in json.loads(path.read_text()):
                sid = _text(skill, "skillId")
                _unique(skill_ids, sid, path)
                metadata = {key: _text(skill, key) for key in ("name", "category", "description")}
                for impl in skill["implementations"]:
                    kind = impl["type"]
                    if kind not in ("CaP", "Policy"):
                        raise ValueError(f"unknown implementation type {kind}")
                    _text(impl, "native" if kind == "CaP" else "deploymentId")
                    if kind == "CaP":
                        _text(impl, "version")
                    iid = _text(impl, "id")
                    _unique(implementation_ids, iid, sid)
                    if kind == "CaP":
                        _unique(native_targets, impl["native"], iid)
                    _unique(self.implementations, (sid, iid), {**metadata, **impl, "skillId": sid, "implementationId": iid})
        for path in sorted((directory / "presets").glob("*.json")):
            preset = json.loads(path.read_text())
            unknown = set(preset) - {"id", "name", "body", "default", "items"}
            if unknown:
                raise ValueError(f"unknown preset fields {sorted(unknown)} in {path}")
            entries = {}
            for item in preset["items"]:
                key = (_text(item, "skillId"), _text(item, "implementationId"))
                if key not in self.implementations or type(item["visible"]) is not bool:
                    raise ValueError(f"invalid skill selection {key} in {path}")
                _text(item, "version")
                _unique(entries, key, item)
            _text(preset, "name")
            _unique(self.presets, _text(preset, "id"), preset)
        for path in sorted((directory / "rules").glob("*.json")):
            rule = json.loads(path.read_text())
            _text(rule, "name")
            _text(rule, "instruction")
            _unique(self.rules, _text(rule, "id"), rule)

    def default(self, body):
        return next((p["id"] for p in self.presets.values() if p.get("default") and p.get("body") == body), "body-native")

    def choices(self, caps):
        return [self.resolve(p["id"], caps) for p in self.presets.values()
                if not p.get("body") or p["body"] == caps.get("body")]

    def resolve(self, preset_id, caps):
        preset = self.presets.get(preset_id)
        if preset is None:
            raise ValueError(f"unknown skillConfigId {preset_id}")
        if preset.get("body") and preset["body"] != caps.get("body"):
            raise ValueError(f"配置 {preset_id} 不适用本体 {caps.get('body')}")
        native = set(caps.get("skills", ()))
        deployments = {d["id"]: d["checkpoint"] for d in caps.get("policyConfigurations", ())}
        rows = []
        for selection in preset["items"]:
            impl = self.implementations[selection["skillId"], selection["implementationId"]]
            version = selection["version"]
            if not selection["visible"]:
                reason = "预设隐藏"
            elif impl.get("body", caps.get("body")) != caps.get("body"):
                reason = "本体不兼容"
            elif impl["type"] == "CaP" and impl["native"] not in native:
                reason = "本体未提供"
            elif impl["type"] == "Policy" and impl["deploymentId"] not in deployments:
                reason = "模型未部署"
            elif version != (impl.get("version") if impl["type"] == "CaP" else deployments[impl["deploymentId"]]):
                reason = "版本不符"
            else:
                reason = None
            rows.append({**impl, **selection, "available": reason is None, "reason": reason})
        snapshot = {"id": preset_id, "name": preset["name"], "body": caps.get("body"), "items": rows}
        snapshot["revision"] = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
        return snapshot


def available_items(config, kind=None):
    return [i for i in config["items"] if i["available"] and (kind is None or i["type"] == kind)] if config else []
