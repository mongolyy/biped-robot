"""Tests for the simulation smoke check (T01 / F01)."""

import gymnasium as gym
import numpy as np
import pytest

from biped.sim_check import DEFAULT_ENV_ID, main, run_sim_check


def test_walker2d_reset_and_step():
    env = gym.make(DEFAULT_ENV_ID)
    try:
        obs, info = env.reset(seed=0)
        assert env.observation_space.contains(obs)
        obs, reward, terminated, truncated, info = env.step(env.action_space.sample())
        assert obs.shape == env.observation_space.shape
        assert np.all(np.isfinite(obs))
        assert np.isfinite(reward)
        assert isinstance(terminated, bool) and isinstance(truncated, bool)
    finally:
        env.close()


def test_same_seed_gives_same_trajectory():
    def rollout(seed: int) -> np.ndarray:
        env = gym.make(DEFAULT_ENV_ID)
        try:
            env.action_space.seed(seed)
            obs, _ = env.reset(seed=seed)
            for _ in range(50):
                obs, *_ = env.step(env.action_space.sample())
            return obs
        finally:
            env.close()

    np.testing.assert_array_equal(rollout(123), rollout(123))
    assert not np.array_equal(rollout(123), rollout(124))


def test_run_sim_check_reports_metrics():
    result = run_sim_check(steps=200, seed=0)
    assert result.ok
    assert result.steps == 200
    assert result.episodes >= 1
    assert result.obs_dim == 17 and result.action_dim == 6
    assert result.steps_per_sec > 0


def test_run_sim_check_rejects_non_positive_steps():
    with pytest.raises(ValueError):
        run_sim_check(steps=0)


def test_cli_returns_zero_on_success(capsys):
    assert main(["--steps", "100", "--json"]) == 0
    assert '"ok": true' in capsys.readouterr().out
