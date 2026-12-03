"""Tests for the simulation smoke check (T01 / F01)."""

import gymnasium as gym
import numpy as np
import pytest

from biped.sim_check import DEFAULT_ENV_ID, main, run_sim_check


def test_walker2d_reset_and_step():
    env = gym.make(DEFAULT_ENV_ID)
    try:
        obs, _info = env.reset(seed=0)
        assert env.observation_space.contains(obs)
        obs, reward, terminated, truncated, _info = env.step(env.action_space.sample())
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


class _NonFiniteResetEnv(gym.Env):
    """Every step terminates with a finite observation; resets after the first are NaN."""

    observation_space = gym.spaces.Box(-np.inf, np.inf, shape=(2,), dtype=np.float64)
    action_space = gym.spaces.Box(-1.0, 1.0, shape=(1,), dtype=np.float32)

    def __init__(self, render_mode=None):
        self.render_mode = render_mode
        self._resets = 0

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self._resets += 1
        value = 0.0 if self._resets == 1 else np.nan
        return np.full(2, value), {}

    def step(self, action):
        return np.zeros(2), 0.0, True, False, {}


gym.register(id="BipedTestNonFiniteReset-v0", entry_point=_NonFiniteResetEnv)


@pytest.mark.parametrize("steps", [1, 3])
def test_non_finite_reset_observation_fails_check(steps):
    # steps=1 covers a reset on the final iteration.
    result = run_sim_check(env_id="BipedTestNonFiniteReset-v0", steps=steps)
    assert not result.all_finite
    assert not result.ok
    assert main(["--env", "BipedTestNonFiniteReset-v0", "--steps", str(steps)]) == 1


def test_json_output_is_strict_when_rate_unavailable(monkeypatch, capsys):
    import json

    from biped import sim_check

    monkeypatch.setattr(sim_check.time, "perf_counter", lambda: 0.0)
    assert main(["--steps", "10", "--json"]) == 0
    payload = json.loads(
        capsys.readouterr().out, parse_constant=lambda c: pytest.fail(c)
    )
    assert payload["steps_per_sec"] is None
