"""Independent evaluation of a saved PPO model (test T02 / requirements F02, F08).

The evaluation seed differs from the training seed recorded in config.json.
Passing a high reward is not a pass criterion by itself (basic design, ch. 2);
distance, duration and fall rate are saved with the per-episode reward.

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

from biped.runmeta import environment_info, git_state, now_iso

DEFAULT_EPISODES = 10
EVAL_SEED_OFFSET = 1000
MODEL_FILE = "model.zip"
EVAL_FILE = "eval.json"


def default_eval_seed(train_seed: int) -> int:
    return train_seed + EVAL_SEED_OFFSET


def evaluate(
    run_dir: Path,
    n_episodes: int = DEFAULT_EPISODES,
    eval_seed: int | None = None,
    model_file: str = MODEL_FILE,
) -> dict:
    """Load the model from run_dir, run n_episodes, save and return metrics."""
    if n_episodes <= 0:
        raise ValueError("n_episodes must be positive")
    run_dir = Path(run_dir)
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    train_seed = int(config["seed"])
    if eval_seed is None:
        eval_seed = default_eval_seed(train_seed)
    # Seeds for episodes are eval_seed .. eval_seed + n_episodes - 1; none may
    # equal the training seed.
    if eval_seed <= train_seed < eval_seed + n_episodes:
        raise ValueError(
            f"evaluation seeds {eval_seed}..{eval_seed + n_episodes - 1} "
            f"include the training seed {train_seed}"
        )

    model = PPO.load(run_dir / model_file, device="cpu")
    env = gym.make(config["env_id"])
    dt = float(env.unwrapped.dt)
    episodes = []
    try:
        for i in range(n_episodes):
            obs, info = env.reset(seed=eval_seed + i)
            start_x = float(info.get("x_position", 0.0))
            total_reward = 0.0
            steps = 0
            terminated = truncated = False
            while not (terminated or truncated):
                action, _ = model.predict(obs, deterministic=True)
                obs, reward, terminated, truncated, info = env.step(action)
                total_reward += float(reward)
                steps += 1
            distance = float(info.get("x_position", start_x)) - start_x
            episodes.append(
                {
                    "seed": eval_seed + i,
                    "return": total_reward,
                    "steps": steps,
                    "duration_sec": steps * dt,
                    "distance_m": distance,
                    # terminated = fell / left healthy range; truncated = time limit.
                    "fell": bool(terminated),
                }
            )
    finally:
        env.close()

    returns = np.array([e["return"] for e in episodes])
    durations = np.array([e["duration_sec"] for e in episodes])
    distances = np.array([e["distance_m"] for e in episodes])
    summary = {
        "n_episodes": n_episodes,
        "return_mean": float(returns.mean()),
        "return_std": float(returns.std()),
        "duration_sec_mean": float(durations.mean()),
        "distance_m_mean": float(distances.mean()),
        "velocity_mps_mean": float((distances / durations).mean()),
        "fall_rate": float(np.mean([e["fell"] for e in episodes])),
    }
    result = {
        "run_id": run_dir.name,
        "evaluated_at": now_iso(),
        "env_id": config["env_id"],
        "train_seed": train_seed,
        "eval_seed": eval_seed,
        "model_file": model_file,
        "deterministic": True,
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
    args = parser.parse_args(argv)

    result = evaluate(args.run_dir, args.episodes, args.eval_seed)
    s = result["summary"]
    print(f"run          : {result['run_id']}")
    print(f"seeds        : train {result['train_seed']} / eval {result['eval_seed']}..")
    print(f"episodes     : {s['n_episodes']}")
    print(f"return       : {s['return_mean']:.1f} ± {s['return_std']:.1f}")
    print(f"duration     : {s['duration_sec_mean']:.2f} s (mean)")
    print(f"distance     : {s['distance_m_mean']:.2f} m (mean)")
    print(f"velocity     : {s['velocity_mps_mean']:.2f} m/s (mean)")
    print(f"fall rate    : {s['fall_rate']:.0%}")
    print(f"saved        : {args.run_dir / EVAL_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
