"""Skill configuration files, exact deployed versions, and immutable selections."""
import json
import shutil
from pathlib import Path

import pytest

from steward.session_skills import SkillCatalog, available_items


def test_native_default_and_kitchen_availability():
    catalog = SkillCatalog()
    body = "steward-bot"
    default = catalog.default(body)
    assert default == "steward-bot-default"
    native = [entry["skillId"] for entry in catalog.presets[default]["items"]]
    assert len(native) == 15
    assert {i["native"] for i in available_items(catalog.resolve(default, {"body": body, "skills": native}))} == set(native)
    caps = {"body": "robocasa-panda-omron", "skills": ["navigate"]}
    missing = catalog.resolve("kitchen-hybrid", caps)
    assert [i["native"] for i in available_items(missing)] == ["navigate"]
    assert missing["items"][1]["reason"] == "模型未部署"
    caps["policyConfigurations"] = [{"id": "xiaomi-kitchens", "checkpoint": "another version"}]
    assert catalog.resolve("kitchen-hybrid", caps)["items"][1]["reason"] == "版本不符"
    caps["policyConfigurations"][0]["checkpoint"] = missing["items"][1]["version"]
    matched = catalog.resolve("kitchen-hybrid", caps)
    assert matched["revision"] != missing["revision"]
    assert [i["skillId"] for i in available_items(matched, "Policy")] == ["kitchen_manipulation"]
    assert set(catalog.rules) >= {"verify-goal", "policy-first"}
    assert not available_items(catalog.resolve("body-native", {"body": "other", "skills": []}))
    with pytest.raises(ValueError, match="不适用本体"):
        catalog.resolve(default, caps)


def test_several_implementations_and_file_errors(tmp_path):
    source = Path(__file__).resolve().parents[1] / "config/session-skills"
    shutil.copytree(source, tmp_path, dirs_exist_ok=True)
    path = tmp_path / "presets/test.json"
    first = {"skillId": "g1_manipulation", "implementationId": "g1_fixed", "version": "v1", "visible": True}
    second = {**first, "implementationId": "g1_internvla", "version": "v2"}
    config = {"id": "test", "name": "two implementations", "items": [first, second]}
    caps = {"body": "agibot-g1", "policyConfigurations": [
        {"id": "fixed-hold", "checkpoint": "v1"}, {"id": "internvla-rab", "checkpoint": "v2"}]}
    def save():
        path.write_text(json.dumps(config))
        return SkillCatalog(tmp_path)
    config["items"] = []
    assert save().resolve("test", {**caps, "skills": ["pick", "navigate"]})["items"] == []
    config["items"] = [first, second]
    snapshot = save().resolve("test", caps)
    assert [i["implementationId"] for i in available_items(snapshot)] == ["g1_fixed", "g1_internvla"]
    second["visible"] = False
    catalog = save()
    assert len(available_items(snapshot)) == 2
    assert [i["reason"] for i in catalog.resolve("test", {"body": "other"})["items"]] == ["本体不兼容", "预设隐藏"]
    assert len(available_items(catalog.resolve("test", caps))) == 1
    config["items"].append(first)
    with pytest.raises(ValueError, match="duplicate"):
        save()
    config["items"] = [{**first, "implementationId": "unknown"}]
    with pytest.raises(ValueError, match="invalid skill selection"):
        save()
