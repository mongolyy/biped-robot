"""PPO training on CPU with run metadata (test T02 / requirements F02, F08).

Usage:
    uv run biped-train --timesteps 100000 --seed 0
    uv run biped-train --timesteps 1000000 --n-envs 4 --seed 0

Artifacts are written to runs/<run_id>/ (ignored by Git):
    config.json    training configuration and seed
    metadata.json  run_id, Git commit, dependency versions, start/end time
    checkpoints/   periodic checkpoints
    model.zip      final model
    tensorboard/   TensorBoard logs
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv

from biped.runmeta import environment_info, git_state, new_run_id, now_iso

DEFAULT_ENV_ID = "Walker2d-v5"
DEFAULT_RUNS_DIR = Path("runs")
MODEL_FILE = "model.zip"


@dataclass
class TrainConfig:
    env_id: str = DEFAULT_ENV_ID
    total_timesteps: int = 100_000
    seed: int = 0
    n_envs: int = 1
    # Checkpoint interval in total environment steps (across all envs).
    save_every_steps: int = 50_000
    device: str = "cpu"
    torch_threads: int = 1

    def validate(self) -> None:
        if self.total_timesteps <= 0:
            raise ValueError("total_timesteps must be positive")
        if self.n_envs <= 0:
            raise ValueError("n_envs must be positive")
        if self.save_every_steps <= 0:
            raise ValueError("save_every_steps must be positive")
        if self.device != "cpu":
            raise ValueError("only device=cpu is supported (no GPU, ADR-0003)")


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def train(config: TrainConfig, runs_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    """Train PPO and return the run directory."""
    config.validate()
    torch.set_num_threads(config.torch_threads)

    run_id = new_run_id(config.env_id, config.seed)
    run_dir = Path(runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "checkpoints").mkdir()
    _write_json(run_dir / "config.json", asdict(config))

    metadata = {
        "run_id": run_id,
        "started_at": now_iso(),
        "finished_at": None,
        "elapsed_sec": None,
        "steps_per_sec": None,
        "git": git_state(),
        "environment": environment_info(),
        "status": "running",
    }
    _write_json(run_dir / "metadata.json", metadata)

    vec_cls = SubprocVecEnv if config.n_envs > 1 else DummyVecEnv
    env = make_vec_env(
        config.env_id,
        n_envs=config.n_envs,
        seed=config.seed,
        vec_env_cls=vec_cls,
    )
    try:
        model = PPO(
            "MlpPolicy",
            env,
            seed=config.seed,
            device=config.device,
            tensorboard_log=str(run_dir / "tensorboard"),
            verbose=0,
        )
        # save_freq counts calls per env, so divide by n_envs.
        checkpoint = CheckpointCallback(
            save_freq=max(config.save_every_steps // config.n_envs, 1),
            save_path=str(run_dir / "checkpoints"),
            name_prefix="ppo",
        )
        start = time.perf_counter()
        try:
            model.learn(total_timesteps=config.total_timesteps, callback=checkpoint)
        except BaseException:
            metadata["status"] = "failed"
            metadata["finished_at"] = now_iso()
            _write_json(run_dir / "metadata.json", metadata)
            raise
        elapsed = time.perf_counter() - start
        model.save(run_dir / MODEL_FILE)
        steps = int(model.num_timesteps)
    finally:
        env.close()

    metadata.update(
        status="finished",
        finished_at=now_iso(),
        elapsed_sec=elapsed,
        steps_per_sec=steps / elapsed if elapsed > 0 else None,
        num_timesteps=steps,
    )
    _write_json(run_dir / "metadata.json", metadata)
    return run_dir


def main(argv: list[str] | None = None) -> int:
    defaults = TrainConfig()
    parser = argparse.ArgumentParser(description="PPO training on CPU (T02)")
    parser.add_argument("--env", default=defaults.env_id, help="Gymnasium env id")
    parser.add_argument(
        "--timesteps", type=int, default=defaults.total_timesteps, help="total steps"
    )
    parser.add_argument("--seed", type=int, default=defaults.seed)
    parser.add_argument("--n-envs", type=int, default=defaults.n_envs)
    parser.add_argument(
        "--save-every",
        type=int,
        default=defaults.save_every_steps,
        help="checkpoint steps",
    )
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = parser.parse_args(argv)

    config = TrainConfig(
        env_id=args.env,
        total_timesteps=args.timesteps,
        seed=args.seed,
        n_envs=args.n_envs,
        save_every_steps=args.save_every,
    )
    run_dir = train(config, args.runs_dir)
    print(f"run dir: {run_dir}")
    print(f"model  : {run_dir / MODEL_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
