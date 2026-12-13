"""参照モーションの模倣と残差行動（Issue #82、ADR-0017）のテスト。"""

import json

import gymnasium as gym
import numpy as np
import pytest

import biped.envs
from biped.envs.biped_walk import (
    ENV_PRESETS,
    REFERENCE_GAIT,
    BipedEnvConfig,
    BipedWalkEnv,
    preset_config,
)
from biped.gait import SHIN_M, THIGH_M, reference_joints
from biped.model import UPSTREAM_SCENE
from biped.t03 import EPISODE_SECONDS, run_for_model, run_zero_policy
from biped.train import TrainConfig, train

needs_model = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(),
    reason="third_party/open_duck_mini が未取得。skip 中は環境を確認していない",
)

IMITATE = "BipedImitate-v0"
RESIDUAL = "BipedImitateResidual-v0"


# --- 設定 ---
def test_presets_are_registered_and_valid():
    assert set(biped.envs.ENV_IDS) == {"BipedWalk-v0", IMITATE, RESIDUAL}
    assert ENV_PRESETS["BipedWalk-v0"] == {}
    for env_id in biped.envs.ENV_IDS:
        assert env_id in gym.registry
        preset_config(env_id).validate()
    imitate, residual = preset_config(IMITATE), preset_config(RESIDUAL)
    assert imitate.reference == REFERENCE_GAIT and imitate.residual_scale is None
    assert residual.residual_scale == pytest.approx(0.25)
    assert imitate.gait_period_sec == pytest.approx(REFERENCE_GAIT.period_sec)
    assert imitate.w_imitate > 0
    # 速度追従は弱めて残す（ADR-0017 決定 2）。
    assert 0 < imitate.w_track < BipedEnvConfig().w_track


def test_preset_config_overrides_and_rejects_unknown():
    assert preset_config(RESIDUAL, episode_seconds=3.0).episode_seconds == 3.0
    with pytest.raises(ValueError):
        preset_config("Walker2d-v5")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"w_imitate": 1.0},
        {"residual_scale": 0.2},
        {"reference": REFERENCE_GAIT},  # 周期が既定の 0.8 秒のまま
        {"reference": REFERENCE_GAIT, "gait_period_sec": 1.0, "residual_scale": 0.0},
        {"reference": REFERENCE_GAIT, "gait_period_sec": 1.0, "w_imitate": -1.0},
        {"reference": REFERENCE_GAIT, "gait_period_sec": 1.0, "imitate_width": 0.0},
    ],
)
def test_config_rejects_inconsistent_imitation(kwargs):
    with pytest.raises(ValueError):
        BipedEnvConfig(**kwargs).validate()


# --- 環境 ---
def _nominal(env_id: str, **overrides) -> BipedWalkEnv:
    return BipedWalkEnv(preset_config(env_id, randomize=False, **overrides))


@needs_model
def test_reset_starts_from_reference_pose():
    env = _nominal(RESIDUAL, init_joint_noise=0.0)
    env.reset(seed=0)
    q_ref = np.clip(
        reference_joints(0.0, env._cmd_vx, REFERENCE_GAIT), env._lo, env._hi
    )
    assert env.data.qpos[env._qadr] == pytest.approx(q_ref)
    expected_z = env.config.init_base_height - (
        THIGH_M + SHIN_M - REFERENCE_GAIT.leg_height_m
    )
    assert env.data.qpos[2] == pytest.approx(expected_z)
    env.close()


@needs_model
def test_residual_action_is_offset_from_reference():
    env = _nominal(RESIDUAL, init_joint_noise=0.0)
    env.reset(seed=0)
    env.step(np.zeros(10))
    phase = env._phase  # step の後の位相 = 目標に使った位相
    q_ref = np.clip(
        reference_joints(phase, env._cmd_vx, REFERENCE_GAIT), env._lo, env._hi
    )
    # 行動 0 なら目標は参照そのもの（変化率の制限の範囲内）。
    assert env.data.ctrl == pytest.approx(q_ref, abs=1e-12)
    action = np.full(10, 0.4)
    prev = env._target.copy()
    env.step(action)
    q_ref = np.clip(
        reference_joints(env._phase, env._cmd_vx, REFERENCE_GAIT), env._lo, env._hi
    )
    want = np.clip(q_ref + 0.25 * action, env._lo, env._hi)
    step = np.clip(want - prev, -env._max_step, env._max_step)
    assert env.data.ctrl == pytest.approx(prev + step)
    env.close()


@needs_model
def test_imitation_reward_is_reported_only_with_reference():
    walk = _nominal("BipedWalk-v0")
    walk.reset(seed=0)
    *_, info = walk.step(np.zeros(10))
    assert info["imitate"] == 0.0
    walk.close()
    env = _nominal(RESIDUAL)
    env.reset(seed=0)
    for _ in range(5):
        *_, info = env.step(np.zeros(10))
    assert 0.0 < info["imitate"] <= 1.0
    env.close()


@needs_model
@pytest.mark.parametrize("env_id", [IMITATE, RESIDUAL])
def test_gym_make_runs_imitation_envs(env_id):
    env = gym.make(env_id)
    obs, _ = env.reset(seed=1)
    assert obs.shape == env.observation_space.shape == (39,)
    obs, reward, *_ = env.step(env.action_space.sample())
    assert np.all(np.isfinite(obs)) and np.isfinite(reward)
    env.close()


# --- T03 ---
@needs_model
def test_zero_policy_on_residual_env_replays_reference(tmp_path):
    out = tmp_path / "replay.json"
    result = run_zero_policy(out, "nominal", n_episodes=1, env_id=RESIDUAL)
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["env_id"] == RESIDUAL
    assert saved["env_config"]["residual_scale"] == pytest.approx(0.25)
    assert saved["env_config"]["reference"]["period_sec"] == pytest.approx(1.0)
    assert "参照歩容" in saved["note"] and "参照歩容" in saved["deviations"][0]
    # 参照の開ループ再生は公称条件で 10 秒立っている（#74 と同じ条件の確認）。
    episode = result["episodes"][0]
    assert not episode["fell"]
    assert episode["duration_sec"] == pytest.approx(EPISODE_SECONDS)


@needs_model
def test_run_for_model_evaluates_residual_run(tmp_path):
    config = TrainConfig(
        env_id=RESIDUAL,
        total_timesteps=64,
        seed=7,
        n_steps=32,
        batch_size=16,
        save_every_steps=32,
    )
    run_dir = train(config, tmp_path / "runs")
    results = run_for_model(run_dir, ("nominal",), n_episodes=1)
    assert results["nominal"]["env_id"] == RESIDUAL
    assert results["nominal"]["env_config"]["w_imitate"] > 0
