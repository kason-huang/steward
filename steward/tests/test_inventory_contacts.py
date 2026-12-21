"""Physical inventory grip feedback and working-posture deployment."""

import numpy as np
import pytest

from steward.ego.agilex import prepare_agilex
from steward.ego.runtime import RuntimeConfig
from steward.inventory.isaac_contacts import PinchContacts


def test_load_requires_persistent_contact_from_both_fingers_on_the_same_body():
    contacts = PinchContacts({"L_link6": ("left", "right")}, .02)

    def tick(*pairs):
        contacts.begin()
        for item, finger in pairs:
            contacts.record(item, finger, 2.0)
        contacts.finish()

    for _ in range(12):
        tick(("bag-1", "left"), ("bag-2", "right"))
    assert not contacts.holding
    for _ in range(4):
        tick(("bag-1", "left"), ("bag-1", "right"))
    assert not contacts.holding
    tick(("bag-1", "left"), ("bag-1", "right"))
    assert contacts.holding["L_link6"]["path"] == "bag-1"
    tick(("bag-1", "left"), ("bag-1", "right"), ("bag-2", "right"))
    assert not contacts.holding
    tick()
    assert not contacts.holding


def test_agilex_deployment_limits_joint_and_column_setpoint_changes():
    _, arm, _ = prepare_agilex(RuntimeConfig())
    raw = dict(arm.initial)
    state_time = 0.0
    tick_s = .025
    commands = []

    def tick():
        nonlocal state_time
        state_time += tick_s
        return arm.virtualize({"stamp": state_time, "joints": raw.copy()})

    def command(message):
        setpoint = message["joints"]
        commands.append([setpoint[k] for k in (*arm.names, "lift")])
        raw.update(setpoint)

    arm.deploy_working(command, tick)
    steps = np.abs(np.diff(commands, axis=0))
    assert np.max(steps[:, :6]) <= arm.config.home_speed_rad_s * tick_s + 1e-6
    assert np.max(steps[:, 6]) <= arm.config.deploy_lift_speed_m_s * tick_s + 1e-6
    assert arm.joints_of(raw)["reach"] == pytest.approx(arm.config.working_reach, abs=.03)
