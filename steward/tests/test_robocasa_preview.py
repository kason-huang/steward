import json
from types import SimpleNamespace

import pytest

from steward.robocasa_preview import replay_native


def test_replay_rejects_different_initial_state_before_stepping(tmp_path):
    initial = {
        "seed": 257, "robot": "PandaOmron", "control_hz": 20,
        "instruction": "Open the cabinet doors.", "layout_id": 38, "style_id": 30,
        "qpos_sha256": "preview", "qvel_sha256": "same", "cameras": {},
    }
    (tmp_path / "initial.json").write_text(json.dumps({**initial, "qpos_sha256": "native"}))

    result = replay_native(None, initial, tmp_path)

    assert result == {"error": "Initial evidence differs", "fields": ["qpos_sha256"], "executed_steps": 0}


def test_replay_rejects_nonfinite_action_before_stepping(tmp_path):
    initial = {
        "seed": 257, "robot": "PandaOmron", "control_hz": 20,
        "instruction": "Open the cabinet doors.", "layout_id": 38, "style_id": 30,
        "qpos_sha256": "same", "qvel_sha256": "same", "cameras": {},
    }
    (tmp_path / "initial.json").write_text(json.dumps(initial))
    (tmp_path / "native-steps.jsonl").write_text(json.dumps({
        "step": 1, "controlOwner": "xiaomi-vla", "action": {"action.control_mode": [float("inf")]},
    }))
    episode = SimpleNamespace(action_space=SimpleNamespace(
        spaces={"action.control_mode": SimpleNamespace(shape=(1,))},
    ))

    with pytest.raises(ValueError, match="Invalid native action action.control_mode at step 1"):
        replay_native(episode, initial, tmp_path)
