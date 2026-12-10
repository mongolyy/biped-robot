"""Simulation smoke check (test T01 / requirement F01).

Runs a Gymnasium MuJoCo environment with random actions and reports
whether reset/step work, plus simulation throughput on this machine.

Usage:
    uv run biped-sim-check                      # headless, Walker2d-v5
    uv run biped-sim-check --render             # open a viewer window (WSLg)
    uv run biped-sim-check --steps 5000 --json  # machine-readable result
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from dataclasses import asdict, dataclass

import gymnasium as gym
import mujoco
import numpy as np

import biped.envs  # noqa: F401  (BipedWalk-v0 の登録)

DEFAULT_ENV_ID = "Walker2d-v5"


@dataclass
class SimCheckResult:
    env_id: str
    seed: int
    steps: int
    episodes: int
    elapsed_sec: float
    steps_per_sec: float | None  # None when elapsed time could not be measured
    obs_dim: int
    action_dim: int
    all_finite: bool
    mujoco_version: str
    gymnasium_version: str
    python_version: str

    @property
    def ok(self) -> bool:
        return self.steps > 0 and self.all_finite


def run_sim_check(
    env_id: str = DEFAULT_ENV_ID,
    steps: int = 1000,
    seed: int = 0,
    render: bool = False,
) -> SimCheckResult:
    """Step the environment with seeded random actions and collect metrics."""
    if steps <= 0:
        raise ValueError("steps must be positive")

    env = gym.make(env_id, render_mode="human" if render else None)
    try:
        env.action_space.seed(seed)
        obs, _ = env.reset(seed=seed)
        all_finite = bool(np.all(np.isfinite(obs)))
        episodes = 1

        start = time.perf_counter()
        for _ in range(steps):
            action = env.action_space.sample()
            obs, reward, terminated, truncated, _ = env.step(action)
            all_finite &= bool(np.all(np.isfinite(obs)) and np.isfinite(reward))
            if terminated or truncated:
                obs, _ = env.reset()
                all_finite &= bool(np.all(np.isfinite(obs)))
                episodes += 1
        elapsed = time.perf_counter() - start

        return SimCheckResult(
            env_id=env_id,
            seed=seed,
            steps=steps,
            episodes=episodes,
            elapsed_sec=elapsed,
            steps_per_sec=steps / elapsed if elapsed > 0 else None,
            obs_dim=int(np.prod(env.observation_space.shape)),
            action_dim=int(np.prod(env.action_space.shape)),
            all_finite=all_finite,
            mujoco_version=mujoco.__version__,
            gymnasium_version=gym.__version__,
            python_version=platform.python_version(),
        )
    finally:
        env.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MuJoCo simulation smoke check (T01)")
    parser.add_argument(
        "--env", default=DEFAULT_ENV_ID, help="Gymnasium environment id"
    )
    parser.add_argument(
        "--steps", type=int, default=1000, help="number of steps to run"
    )
    parser.add_argument("--seed", type=int, default=0, help="random seed")
    parser.add_argument("--render", action="store_true", help="show a viewer window")
    parser.add_argument("--json", action="store_true", help="print result as JSON")
    args = parser.parse_args(argv)

    result = run_sim_check(args.env, args.steps, args.seed, args.render)

    if args.json:
        print(
            json.dumps(
                {**asdict(result), "ok": result.ok}, ensure_ascii=False, allow_nan=False
            )
        )
    else:
        print(f"env            : {result.env_id} (seed={result.seed})")
        print(f"obs/action dim : {result.obs_dim} / {result.action_dim}")
        print(f"steps/episodes : {result.steps} / {result.episodes}")
        print(f"elapsed        : {result.elapsed_sec:.3f} s")
        rate = "n/a" if result.steps_per_sec is None else f"{result.steps_per_sec:,.0f}"
        print(f"steps/sec      : {rate}")
        print(f"all finite     : {result.all_finite}")
        print(
            f"versions       : python {result.python_version}, "
            f"mujoco {result.mujoco_version}, gymnasium {result.gymnasium_version}"
        )
        print("RESULT         : " + ("PASS" if result.ok else "FAIL"))
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
