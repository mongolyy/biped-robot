"""Independent evaluation of a saved PPO model (test T02 / requirements F02, F08).

The evaluation seeds differ from the training seeds (``seed`` .. ``seed + n_envs - 1``).
Passing a high reward is not a pass criterion by itself (basic design, ch. 2).
Distance, duration, fall rate, velocity, and control cost are saved with the
per-episode return. Control cost is the energy indicator: Walker2d's
``ctrl_cost_weight * ||action||^2`` (default weight 1e-3), not joules.

Usage:
    uv run biped-eval runs/<run_id>
    uv run biped-eval runs/<run_id> --episodes 10 --eval-seed 1000
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import gymnasium as gym
import numpy as np
from stable_baselines3 import PPO

import biped.envs  # noqa: F401  (BipedWalk-v0 の登録)
from biped.runmeta import environment_info, git_state, now_iso

DEFAULT_EPISODES = 10
EVAL_SEED_OFFSET = 1000
MODEL_FILE = "model.zip"
EVAL_FILE = "eval.json"


def default_eval_seed(train_seed: int, n_envs: int = 1) -> int:
    if n_envs <= 0:
        raise ValueError("n_envs must be positive")
    return train_seed + max(EVAL_SEED_OFFSET, n_envs)


def seeds_overlap(
    train_seed: int, n_envs: int, eval_seed: int, n_episodes: int
) -> bool:
    """True when the inclusive training and evaluation seed ranges intersect."""
    if n_envs <= 0:
        raise ValueError("n_envs must be positive")
    if n_episodes <= 0:
        raise ValueError("n_episodes must be positive")
    train_last = train_seed + n_envs - 1
    eval_last = eval_seed + n_episodes - 1
    return eval_seed <= train_last and train_seed <= eval_last


def control_cost(info: dict, action: np.ndarray) -> float:
    """Positive control cost for one step.

    Walker2d-v5 stores ``-ctrl_cost`` in ``info["reward_ctrl"]``.
    Without that key, the unweighted sum of squared actions is used.
    """
    if "reward_ctrl" in info:
        return -float(info["reward_ctrl"])
    return float(np.sum(np.square(np.asarray(action, dtype=np.float64))))


def episode_velocity_mps(distance_m: float, duration_sec: float) -> float:
    if duration_sec <= 0:
        return 0.0
    return distance_m / duration_sec


def evaluate(
    run_dir: Path,
    n_episodes: int = DEFAULT_EPISODES,
    eval_seed: int | None = None,
    model_file: str = MODEL_FILE,
    render: bool = False,
) -> dict:
    """Load the model from run_dir, run n_episodes, save and return metrics.

    render=True shows the episodes in a viewer window; the metrics are unchanged.
    """
    if n_episodes <= 0:
        raise ValueError("n_episodes must be positive")
    run_dir = Path(run_dir)
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    train_seed = int(config["seed"])
    n_envs = int(config.get("n_envs", 1))
    if n_envs <= 0:
        raise ValueError("n_envs must be positive")
    if eval_seed is None:
        eval_seed = default_eval_seed(train_seed, n_envs)
    if seeds_overlap(train_seed, n_envs, eval_seed, n_episodes):
        raise ValueError(
            f"evaluation seeds {eval_seed}..{eval_seed + n_episodes - 1} "
            f"overlap training seeds {train_seed}..{train_seed + n_envs - 1}"
        )

    metadata_path = run_dir / "metadata.json"
    train_status = None
    if metadata_path.is_file():
        # A partial write must not block evaluation of a saved checkpoint.
        try:
            payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            payload = None
        if isinstance(payload, dict):
            train_status = payload.get("status")

    model = PPO.load(run_dir / model_file, device="cpu")
    env = gym.make(config["env_id"], render_mode="human" if render else None)
    dt = float(env.unwrapped.dt)
    episodes = []
    try:
        for i in range(n_episodes):
            obs, info = env.reset(seed=eval_seed + i)
            start_x = float(info.get("x_position", 0.0))
            total_reward = 0.0
            cost = 0.0
            steps = 0
            terminated = truncated = False
            while not (terminated or truncated):
                action, _ = model.predict(obs, deterministic=True)
                obs, reward, terminated, truncated, info = env.step(action)
                total_reward += float(reward)
                cost += control_cost(info, action)
                steps += 1
            distance = float(info.get("x_position", start_x)) - start_x
            duration = steps * dt
            episodes.append(
                {
                    "seed": eval_seed + i,
                    "return": total_reward,
                    "steps": steps,
                    "duration_sec": duration,
                    "distance_m": distance,
                    "velocity_mps": episode_velocity_mps(distance, duration),
                    # Walker2d control cost (energy indicator, not joules).
                    "ctrl_cost": cost,
                    # terminated = fell / left healthy range; truncated = time limit.
                    "fell": bool(terminated),
                }
            )
    finally:
        env.close()

    returns = np.array([e["return"] for e in episodes])
    durations = np.array([e["duration_sec"] for e in episodes])
    distances = np.array([e["distance_m"] for e in episodes])
    velocities = np.array([e["velocity_mps"] for e in episodes])
    costs = np.array([e["ctrl_cost"] for e in episodes])
    summary = {
        "n_episodes": n_episodes,
        "return_mean": float(returns.mean()),
        "return_std": float(returns.std()),
        "duration_sec_mean": float(durations.mean()),
        "distance_m_mean": float(distances.mean()),
        "velocity_mps_mean": float(velocities.mean()),
        "ctrl_cost_mean": float(costs.mean()),
        "fall_rate": float(np.mean([e["fell"] for e in episodes])),
    }
    result = {
        "run_id": run_dir.name,
        "evaluated_at": now_iso(),
        "env_id": config["env_id"],
        "train_seed": train_seed,
        "n_envs": n_envs,
        "train_status": train_status,
        "eval_seed": eval_seed,
        "model_file": model_file,
        "deterministic": True,
        "energy_indicator": "ctrl_cost",
        "git": git_state(),
        "environment": environment_info(),
        "summary": summary,
        "episodes": episodes,
    }
    (run_dir / EVAL_FILE).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate a saved PPO model (T02)")
    parser.add_argument("run_dir", type=Path, help="runs/<run_id> directory")
    parser.add_argument("--episodes", type=int, default=DEFAULT_EPISODES)
    parser.add_argument(
        "--eval-seed",
        type=int,
        default=None,
        help=f"first evaluation seed (default: train seed + {EVAL_SEED_OFFSET})",
    )
    parser.add_argument(
        "--render", action="store_true", help="show the episodes in a viewer window"
    )
    args = parser.parse_args(argv)

    result = evaluate(args.run_dir, args.episodes, args.eval_seed, render=args.render)
    s = result["summary"]
    train_last = result["train_seed"] + result["n_envs"] - 1
    print(f"run          : {result['run_id']}")
    print(f"train status : {result['train_status']}")
    print(
        f"seeds        : train {result['train_seed']}..{train_last}"
        f" / eval {result['eval_seed']}.."
    )
    print(f"episodes     : {s['n_episodes']}")
    print(f"return       : {s['return_mean']:.1f} ± {s['return_std']:.1f}")
    print(f"duration     : {s['duration_sec_mean']:.2f} s (mean)")
    print(f"distance     : {s['distance_m_mean']:.2f} m (mean)")
    print(f"velocity     : {s['velocity_mps_mean']:.2f} m/s (mean)")
    print(f"fall rate    : {s['fall_rate']:.0%}")
    print(f"ctrl cost    : {s['ctrl_cost_mean']:.4f} (mean)")
    print(f"saved        : {args.run_dir / EVAL_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
