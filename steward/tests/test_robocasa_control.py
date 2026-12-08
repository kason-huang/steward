from types import SimpleNamespace

import mujoco
import numpy as np
import pytest

from steward.authoring.imported_kitchens import kitchen_directory, kitchen_navigation, kitchen_scenario
from steward.ego.pandaomron import plan_navigation
from steward.robocasa_control import EpisodeControl
from steward.robocasa_handoff import plan_approach
from steward.robocasa_online import policy_observation, validated_chunk, verify_initial

from steward.scene.extent import entity_obb
from steward.scene.imported_mjcf import ImportedMjcf
from steward.scene.schema import SceneState


def test_dishwasher_fixture_bounds_exclude_retired_geometry():
    scenario = "robocasa365-load-dishwasher"
    scene = SceneState.from_dict(kitchen_scenario(scenario)["sceneState"])
    build = ImportedMjcf.load(kitchen_directory(scenario)).build(scene, [], "textured")
    model = build.compile()
    data = mujoco.MjData(model)
    build.apply_initial(model, data)
    mujoco.mj_forward(model, data)

    for name, placeholder, height in (
        ("counter_1_left_group_1_main", "counter_1_left_group_1_base_right", 0.920),
        ("stack_2_left_group_1_1_main", "stack_2_left_group_1_1_top", 0.588),
    ):
        bounds = entity_obb(model, data, build.names[f"w:{name}"])
        assert bounds.size[2] == pytest.approx(height)
        assert model.geom(placeholder).pos[2] == 10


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


def test_navigation_without_station_uses_perceived_floor_obstacles():
    pose = {"state.base_position": (0, 0, 0), "state.base_rotation": (0, 0, 0, 1)}
    counter = SimpleNamespace(id="e:counter", existence=1, pose=SimpleNamespace(
        value={"p": [1.4, 0, 0.4], "q": [1, 0, 0, 0]}), rigid=SimpleNamespace(
            links=[SimpleNamespace(geometry={"collision": [{"size": [0.4, 0.8, 0.8]}]})]))
    scene = SimpleNamespace(self_id="e:self", entities=[counter])
    _, (_, goal, path) = plan_navigation(pose, (2.8, 0), None, None, scene)
    assert path[0] == (0, 0) and path[-1] == goal and len(path) > 2
    with pytest.raises(ValueError, match="overlaps"):
        plan_navigation(pose, (1.4, 0), None, None, scene)
    with pytest.raises(ValueError, match="clearance"):
        plan_navigation(pose, (0.85, 0), np.pi / 2, None, scene)
    with pytest.raises(ValueError, match="outside"):
        plan_navigation(pose, (1000, 4000), None, None, scene)


def test_navigation_station_is_optional_even_in_surveyed_scene():
    survey = kitchen_navigation("robocasa365-store-leftovers-in-bowl")
    pose = {"state.base_position": (-1.25, -2.5, 0), "state.base_rotation": (0, 0, 0, 1)}
    scene = SimpleNamespace(self_id="e:self", entities=[])
    station = tuple(survey["goal_xy"])
    _, approach = plan_navigation(pose, station, None, survey, scene)
    assert approach == plan_approach(pose, survey)
    _, (_, goal, path) = plan_navigation(pose, (-2.1, -2.5), None, survey, scene)
    assert path[-1] == goal == (-2.1, -2.5)
