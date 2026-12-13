"""自機歩行環境 BipedWalk-v0 の検証（Issue #40、基本設計 §2）。

ここで確認するのは環境の仕様（次元・終了・乱数化・行動の写像）であり、歩行できる
ことではない。歩行は学習と独立評価（T03）で判定する。
"""

import gymnasium as gym
import numpy as np
import pytest
from stable_baselines3.common.env_checker import check_env

import biped.envs
from biped.envs.biped_walk import OBS_DIM, BipedEnvConfig, BipedWalkEnv
from biped.model import UPSTREAM_SCENE

pytestmark = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(),
    reason="third_party/open_duck_mini が未取得。skip 中は環境を確認していない",
)


def _env(**kwargs) -> BipedWalkEnv:
    return BipedWalkEnv(BipedEnvConfig(**kwargs))


def test_registered_and_spaces():
    env = gym.make(biped.envs.ENV_ID)
    obs, info = env.reset(seed=0)
    assert obs.shape == (OBS_DIM,) == env.observation_space.shape
    assert env.action_space.shape == (10,)
    assert np.all(np.isfinite(obs))
    assert 0.05 <= info["command_vx"] <= 0.2


def test_sb3_check_env():
    check_env(_env(), warn=True, skip_render_check=True)


def test_same_seed_is_reproducible():
    rolls = []
    for _ in range(2):
        env = _env()
        obs, _ = env.reset(seed=3)
        out = [obs]
        rng = np.random.default_rng(0)
        for _ in range(30):
            obs, r, *_ = env.step(rng.uniform(-1, 1, 10))
            out.append(np.append(obs, r))
        rolls.append(np.concatenate(out))
    assert np.array_equal(rolls[0], rolls[1])


def test_zero_action_stands_without_termination():
    env = _env(randomize=False)
    env.reset(seed=0)
    for _ in range(250):
        _, _, terminated, truncated, info = env.step(np.zeros(10))
        assert not terminated and not truncated
    assert info["upright"] > 0.98
    assert info["base_height"] > 0.15


def test_standing_does_not_collect_most_of_the_reward():
    # 立ち止まるだけで追従報酬を稼げないこと（報酬設計の最低限の確認）。
    env = _env(randomize=False, command_vx_range=(0.2, 0.2))
    env.reset(seed=0)
    track = [env.step(np.zeros(10))[4]["track"] for _ in range(100)]
    assert max(track) < 0.05


def test_oscillating_velocity_does_not_collect_tracking_reward():
    # 前後に揺れて瞬間的に指令速度を横切るだけでは追従報酬を得られないこと（再設計 2）。
    env = _env(randomize=False, command_vx_range=(0.2, 0.2))
    env.reset(seed=0)
    track = []
    for i in range(100):
        env.data.qvel[:6] = 0.0
        env.data.qvel[0] = 0.2 if i % 2 == 0 else -0.2
        _, info = env._reward(np.zeros(10), np.zeros(10), np.ones(2, bool), 1.0)
        track.append(info["track"])
    assert max(track) < 0.05


def test_steady_velocity_at_command_collects_tracking_reward():
    env = _env(randomize=False, command_vx_range=(0.2, 0.2))
    env.reset(seed=0)
    for _ in range(200):
        env.data.qvel[:6] = 0.0
        env.data.qvel[0] = 0.2
        _, info = env._reward(np.zeros(10), np.zeros(10), np.ones(2, bool), 1.0)
    assert info["track"] > 0.95


def _set_yaw(env, yaw):
    env.data.qpos[3:7] = [np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)]


def test_walking_sideways_in_world_does_not_collect_tracking_reward():
    # 胴体の向きには指令どおり進んでも、向きが 90° ずれていれば追従報酬は得られない。
    env = _env(randomize=False, command_vx_range=(0.2, 0.2))
    env.reset(seed=0)
    _set_yaw(env, np.pi / 2)
    for _ in range(200):
        env.data.qvel[:6] = 0.0
        env.data.qvel[1] = 0.2  # 世界の +y、胴体の前方
        _, info = env._reward(np.zeros(10), np.zeros(10), np.ones(2, bool), 1.0)
    assert info["vx"] > 0.19
    assert info["track"] < 0.05
    assert info["heading"] < 0.01


def test_heading_reward_is_highest_facing_plus_x():
    env = _env(randomize=False)
    env.reset(seed=0)
    values = []
    for yaw in (0.0, 0.3, 1.0):
        _set_yaw(env, yaw)
        values.append(
            env._reward(np.zeros(10), np.zeros(10), np.ones(2, bool), 1.0)[1]["heading"]
        )
    assert values[0] == pytest.approx(1.0)
    assert values[0] > values[1] > values[2]


def _straight_after(env, yaw_rates):
    for w in yaw_rates:
        env.data.qvel[:6] = 0.0
        env.data.qvel[5] = w
        _, info = env._reward(np.zeros(10), np.zeros(10), np.ones(2, bool), 1.0)
    return info["straight"]


def test_steady_turning_loses_straight_reward():
    env = _env(randomize=False)
    env.reset(seed=0)
    assert _straight_after(env, [0.15] * 200) < 0.05


def test_yaw_oscillation_keeps_straight_reward():
    # 歩行中のヨーの揺れ（平均 0）は減点しない。
    env = _env(randomize=False)
    env.reset(seed=0)
    assert _straight_after(env, [0.3, -0.3] * 100) > 0.9


def test_standing_still_gets_no_heading_or_straight_reward():
    # 向きと直進の加点は前進の追従に掛けるので、立ち止まると得られない（再設計 2d）。
    cfg = BipedEnvConfig(randomize=False, command_vx_range=(0.2, 0.2))
    base = BipedWalkEnv(cfg)
    no_bonus = BipedWalkEnv(
        BipedEnvConfig(
            randomize=False, command_vx_range=(0.2, 0.2), w_heading=0.0, w_yaw_rate=0.0
        )
    )
    rewards = []
    for env in (base, no_bonus):
        env.reset(seed=0)
        env.data.qvel[:6] = 0.0
        rewards.append(
            env._reward(np.zeros(10), np.zeros(10), np.ones(2, bool), 1.0)[0]
        )
    assert rewards[0] == pytest.approx(rewards[1], abs=1e-3)


def test_standing_on_both_feet_gets_no_gait_reward():
    env = _env(randomize=False)
    env.reset(seed=0)
    gait = [env.step(np.zeros(10))[4]["gait"] for _ in range(100)]
    assert max(gait) == 0.0


def test_both_feet_touch_floor_when_standing():
    env = _env(randomize=False)
    env.reset(seed=0)
    for _ in range(100):
        env.step(np.zeros(10))
    assert env._foot_contacts().all()


def test_random_actions_terminate_by_fall_not_truncation():
    env = _env()
    env.reset(seed=0)
    rng = np.random.default_rng(1)
    for _ in range(2000):
        _, _, terminated, truncated, _ = env.step(rng.uniform(-1, 1, 10))
        if terminated or truncated:
            break
    assert terminated and not truncated


def test_time_limit_is_truncated_not_terminated():
    env = _env(randomize=False, episode_seconds=0.2)
    env.reset(seed=0)
    steps = 0
    while True:
        _, _, terminated, truncated, _ = env.step(np.zeros(10))
        steps += 1
        if terminated or truncated:
            break
    assert truncated and not terminated
    assert steps == round(0.2 / env.control_dt)


def test_action_maps_zero_to_zero_and_one_to_range_edges():
    env = _env()
    assert np.allclose(env._scale_action(np.zeros(10)), 0.0)
    assert np.allclose(env._scale_action(np.ones(10)), env._hi)
    assert np.allclose(env._scale_action(-np.ones(10)), env._lo)


def test_target_change_is_rate_limited():
    env = _env(randomize=False)
    env.reset(seed=0)
    before = env._target.copy()
    env.step(np.ones(10))
    assert np.all(np.abs(env._target - before) <= env._max_step + 1e-12)
    assert np.any(env._target != before)


@pytest.mark.parametrize(
    "bad",
    [np.full(10, np.nan), np.full(10, np.inf), np.zeros(9), np.zeros((2, 5))],
)
def test_step_rejects_invalid_action(bad):
    env = _env()
    env.reset(seed=0)
    with pytest.raises(ValueError):
        env.step(bad)


def test_randomization_changes_model_and_is_restored_when_disabled():
    env = _env()
    nominal_mass = env.model.body_mass.copy()
    masses = set()
    for seed in range(5):
        env.reset(seed=seed)
        masses.add(round(float(env.model.body_mass.sum()), 6))
    assert len(masses) > 1
    env.config.randomize = False
    env.reset(seed=0)
    assert np.array_equal(env.model.body_mass, nominal_mass)


def test_randomization_stays_within_configured_range():
    env = _env(mass_scale=0.1)
    nominal = env._nominal["mass"].sum()
    for seed in range(20):
        env.reset(seed=seed)
        ratio = env.model.body_mass.sum() / nominal
        assert 0.9 - 1e-9 <= ratio <= 1.1 + 1e-9


def test_action_delay_applies_previous_action():
    moved = {}
    for delay in (0, 1):
        env = _env(randomize=False)
        env.reset(seed=0)
        env._delay = delay
        env.step(np.ones(10))
        moved[delay] = float(np.max(np.abs(env._target)))
    # 遅延 1：最初の周期は直前の行動（0）が適用され、目標は初期のずれ（0.02 以内）に残る。
    assert moved[1] <= 0.02 + 1e-9
    assert moved[0] > 0.02
    env = _env(randomize=False)
    env.reset(seed=0)
    env._delay = 1
    env.step(np.ones(10))
    env.step(np.ones(10))  # 2 周期目に 1 周期前の行動が届く
    assert np.max(np.abs(env._target)) > 0.02


@pytest.mark.parametrize(
    "kwargs",
    [
        {"command_vx_range": (0.3, 0.1)},
        {"command_vx_range": (float("nan"), 0.1)},
        {"episode_seconds": 0.0},
        {"min_upright": 1.0},
        {"max_delay_steps": -1},
        {"mass_scale": 1.0},
    ],
)
def test_config_validation(kwargs):
    with pytest.raises(ValueError):
        BipedEnvConfig(**kwargs).validate()


def test_render_mode_validation():
    gym.make(biped.envs.ENV_ID, render_mode=None)
    gym.make(
        biped.envs.ENV_ID, render_mode="rgb_array"
    )  # SB3 の既定。描画は呼ぶまで行わない
    with pytest.raises(ValueError, match="render_mode"):
        BipedWalkEnv(render_mode="ansi")


def test_render_fps_matches_control_period():
    assert BipedWalkEnv.metadata["render_fps"] == pytest.approx(1.0 / _env().control_dt)


class _FakeViewer:
    """mujoco.viewer の passive viewer の代わり（CI ではウィンドウを開けない）。"""

    def __init__(self):
        self.syncs = 0
        self.running = True
        self.closed = False

    def is_running(self):
        return self.running

    def sync(self):
        self.syncs += 1

    def close(self):
        self.closed = True


@pytest.fixture
def fake_viewer(monkeypatch):
    import mujoco.viewer

    viewers = []

    def launch_passive(model, data):
        viewers.append(_FakeViewer())
        return viewers[-1]

    monkeypatch.setattr(mujoco.viewer, "launch_passive", launch_passive)
    monkeypatch.setattr("biped.envs.biped_walk.time.sleep", lambda _sec: None)
    return viewers


def test_human_render_syncs_viewer_on_reset_and_step(fake_viewer):
    # gym.make が HumanRendering で包まず、環境自身が表示する（#76）。
    env = gym.make(biped.envs.ENV_ID, render_mode="human")
    env.reset(seed=0)
    for _ in range(3):
        env.step(env.action_space.sample())
    assert len(fake_viewer) == 1
    assert fake_viewer[0].syncs == 4
    env.close()
    assert fake_viewer[0].closed


def test_human_render_keeps_stepping_after_window_closed(fake_viewer):
    env = BipedWalkEnv(render_mode="human")
    env.reset(seed=0)
    fake_viewer[0].running = False
    _, _, terminated, truncated, _ = env.step(np.zeros(10))
    assert fake_viewer[0].syncs == 1
    assert not (terminated or truncated)
    env.close()


def test_human_render_does_not_change_dynamics(fake_viewer):
    def roll(render_mode):
        env = BipedWalkEnv(render_mode=render_mode)
        obs, _ = env.reset(seed=3)
        out = [obs]
        for _ in range(20):
            obs, *_ = env.step(np.full(10, 0.3))
            out.append(obs)
        env.close()
        return np.array(out)

    np.testing.assert_array_equal(roll(None), roll("human"))


def test_info_has_fields_read_by_evaluate():
    env = _env(randomize=False)
    _, info = env.reset(seed=0)
    assert info["x_position"] == pytest.approx(0.0)
    _, _, _, _, info = env.step(np.zeros(10))
    for key in ("x_position", "y_position", "reward_ctrl", "base_height"):
        assert np.isfinite(info[key])
    assert info["reward_ctrl"] <= 0.0
    assert env.dt == pytest.approx(0.02)
