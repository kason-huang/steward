"""Policy registrations are data, independent of the robot's actual capabilities."""
import threading

import pytest

from steward.policy.registry import default_path, load_policies
from steward.policy.runtime import PolicyRuntime


@pytest.fixture
def registry(tmp_path, monkeypatch):
    for key in ("STEWARD_DEFAULT_POLICY", "STEWARD_POLICY_URL", "STEWARD_POLICY_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / "policies.toml"
    path.write_text(default_path().read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("STEWARD_POLICY_CONFIG", str(path))
    return path


def test_shipped_policy(registry, monkeypatch):
    monkeypatch.delenv("STEWARD_POLICY_CONFIG")
    (spec,), default = load_policies()
    assert default == spec.name == "xiaomi-robotics-1-robocasa365"
    assert spec.steps == 16 and spec.url == "ws://127.0.0.1:18086"
    assert spec.space.body == "robocasa-panda-omron"
    assert (spec.space.dimensions, spec.space.hz) == (12, 20)


def test_adding_a_model_and_selecting_it(registry, monkeypatch):
    text = registry.read_text()
    extra = "[[policies]]" + text.split("[[policies]]")[1]
    extra = extra.replace("xiaomi-robotics-1-robocasa365", "second").replace("18086", "18087")
    registry.write_text(text + extra.replace("action_chunk_size = 16", "action_chunk_size = 8"))
    specs, default = load_policies()
    assert default == specs[0].name and specs[1].steps == 8
    assert specs[1].url == "ws://127.0.0.1:18087"
    monkeypatch.setenv("STEWARD_DEFAULT_POLICY", "second")
    monkeypatch.setenv("STEWARD_POLICY_URL", "ws://localhost:9999")
    (first, second), default = load_policies()
    assert default == second.name == "second"
    assert first == specs[0] and second.url == "ws://localhost:9999"


def test_incompatible_model_cannot_actuate(registry):
    (robot,), _ = load_policies()
    registry.write_text(registry.read_text().replace("control_hz = 20", "control_hz = 10"))
    specs, default = load_policies()
    runtime = PolicyRuntime(None, robot.space, specs, threading.Lock(), default=default)
    assert not runtime.list()["policies"][0]["available"]
    with pytest.raises(ValueError, match="incompatible robot space"):
        runtime.start("open", None, 1)


@pytest.mark.parametrize("before,after", [
    ("action_chunk_size = 16", "action_chunk_size = 0"),
    ("action_dimensions = 12", "action_dimensions = true"),
    ("ws://", "http://"),
    ("robot0_eye_in_hand", "robot0_agentview_left"),
    ("default = ", 'default = "unknown" # '),
])
def test_invalid_registration(registry, before, after):
    registry.write_text(registry.read_text().replace(before, after))
    with pytest.raises(ValueError, match="policies.toml"):
        load_policies()


def test_duplicate_id(registry):
    text = registry.read_text()
    registry.write_text(text + text[text.index("[[policies]]"):])
    with pytest.raises(ValueError, match="duplicate policy id"):
        load_policies()
