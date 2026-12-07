import numpy as np
import pytest

from steward.robocasa_control import EpisodeControl
from steward.robocasa_online import policy_observation, validated_chunk, verify_initial


class Simulator:
    def __init__(self):
        self.steps = 0

    def reset(self, seed):
        return {"seed": seed}, {}

    def step(self, action):
        self.steps += 1
        return {"action": action}, 0, False, False, {}


def test_repeat_competing_owner_and_late_response():
    simulator = Simulator()
    control = EpisodeControl(simulator, "OpenCabinet")
    control.reset(257)
    policy = control.begin("xiaomi-vla", "policy")
    assert control.begin("xiaomi-vla", "policy") is policy
    ticket, _ = control.read(policy)
    with pytest.raises(RuntimeError, match="Another segment"):
        control.begin("s2-navigation", "navigation")
    control.release(policy)
    navigation = control.begin("s2-navigation", "navigation")
    with pytest.raises(RuntimeError, match="Stale.*segment"):
        control.step(ticket, "late")
    current, _ = control.read(navigation)
    control.step(current, "valid")
    assert simulator.steps == 1


def test_step_and_reset_revoke_old_observations():
    simulator = Simulator()
    control = EpisodeControl(simulator, "OpenCabinet")
    control.reset(257)
    segment = control.begin("xiaomi-vla", "policy")
    ticket, _ = control.read(segment)
    control.step(ticket, "valid")
    with pytest.raises(RuntimeError, match="Stale.*step"):
        control.verify(ticket)
    current, _ = control.read(segment)
    control.reset(257)
    with pytest.raises(RuntimeError, match="Stale.*segment"):
        control.step(current, "late")
    assert simulator.steps == 1


def test_two_simulators_cannot_use_each_others_tickets():
    left = EpisodeControl(Simulator(), "OpenCabinet")
    right = EpisodeControl(Simulator(), "OpenCabinet")
    left.reset(257)
    right.reset(257)
    ticket, _ = left.read(left.begin("xiaomi-vla", "policy"))
    right.begin("xiaomi-vla", "policy")
    with pytest.raises(RuntimeError, match="Stale.*segment"):
        right.step(ticket, "wrong episode")


def test_cancellation_revokes_inflight_policy_and_reserves_braking():
    simulator = Simulator()
    control = EpisodeControl(simulator, "OpenCabinet")
    control.reset(257)
    policy = control.begin("xiaomi-vla", "policy")
    ticket, _ = control.read(policy)
    braking = control.brake(policy)
    with pytest.raises(RuntimeError, match="Stale.*segment"):
        control.verify(ticket)
    with pytest.raises(RuntimeError, match="Another segment"):
        control.begin("s2-navigation", "navigation")
    fresh, _ = control.read(braking)
    control.step(fresh, "brake")
    control.release(braking)
    control.begin("s2-navigation", "navigation")
    assert simulator.steps == 1


def test_policy_projection_excludes_observer_fields_and_copies_camera():
    class Entry:
        @staticmethod
        def observation_to_state(obs):
            return obs["state"].copy()

        @staticmethod
        def collect_images(obs):
            return {"camera": obs["camera"]}

    observation = {"state": np.zeros(14), "camera": np.zeros((2, 2, 3)), "observer_score": True}
    state, images = policy_observation(Entry, observation)
    observation["camera"].fill(1)
    assert state.shape == (14,)
    assert set(images) == {"camera"}
    assert not images["camera"].any()


def test_xiaomi_rejects_an_unsupported_embodiment_even_if_the_pair_agrees():
    initial = {"robot": "AgiBotG1", "control_hz": 20}
    with pytest.raises(ValueError, match="requires PandaOmron"):
        verify_initial(initial, initial)


@pytest.mark.parametrize("chunk, message", [
    (np.zeros((16, 11)), "Invalid Xiaomi action block"),
    (np.full((16, 12), np.nan), "Non-finite Xiaomi action block"),
])
def test_rejects_invalid_action_chunks(chunk, message):
    with pytest.raises(ValueError, match=message):
        validated_chunk(chunk, 12, 16)
