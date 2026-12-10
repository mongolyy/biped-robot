"""PPO training on CPU with run metadata (test T02 / requirements F02, F08).

Usage:
    uv run biped-train --timesteps 100000 --seed 0
    uv run biped-train --timesteps 1000000 --n-envs 4 --seed 0

Artifacts are written to runs/<run_id>/ (ignored by Git):
    config.json    training configuration, seed, and PPO hyperparameters
    metadata.json  run_id, Git commit, dependency versions, start/end time
    checkpoints/   periodic checkpoints
    model.zip      final model
    tensorboard/   TensorBoard logs

After saving, model.zip is reloaded and its deterministic actions are compared
with the in-memory model on the same observations (T02 criterion 2). The
maximum absolute difference is stored in metadata.json as reload_check.

Stable-Baselines3 PPO is the chosen learning platform (ADR-0003). The default
environment is the Walker2d check (T02); the own-model environment is
BipedWalk-v0 (--env BipedWalk-v0, biped.envs).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecEnv

import biped.envs  # noqa: F401  (BipedWalk-v0 の登録)
from biped.runmeta import environment_info, git_state, new_run_id, now_iso

DEFAULT_ENV_ID = "Walker2d-v5"
DEFAULT_RUNS_DIR = Path("runs")
MODEL_FILE = "model.zip"

# Stable-Baselines3 2.9 MlpPolicy default (pi/vf [64, 64], activation Tanh).
# Activation is left to the library default and is pinned by the locked version
# recorded in metadata.json.


@dataclass
class TrainConfig:
    env_id: str = DEFAULT_ENV_ID
    algorithm: str = "PPO"
    policy: str = "MlpPolicy"
    total_timesteps: int = 100_000
    seed: int = 0
    n_envs: int = 1
    # Checkpoint interval in total environment steps (across all envs).
    save_every_steps: int = 50_000
    device: str = "cpu"
    torch_threads: int = 1
    learning_rate: float = 3e-4
    n_steps: int = 2048
    batch_size: int = 64
    n_epochs: int = 10
    gamma: float = 0.99
    gae_lambda: float = 0.95
    clip_range: float = 0.2
    ent_coef: float = 0.0
    vf_coef: float = 0.5
    max_grad_norm: float = 0.5
    net_arch_pi: list[int] = field(default_factory=lambda: [64, 64])
    net_arch_vf: list[int] = field(default_factory=lambda: [64, 64])

    def validate(self) -> None:
        if self.algorithm != "PPO":
            raise ValueError("algorithm must be PPO")
        if not isinstance(self.policy, str) or not self.policy:
            raise ValueError("policy must be a non-empty string")
        if self.total_timesteps <= 0:
            raise ValueError("total_timesteps must be positive")
        if self.n_envs <= 0:
            raise ValueError("n_envs must be positive")
        if self.save_every_steps <= 0:
            raise ValueError("save_every_steps must be positive")
        if self.torch_threads <= 0:
            raise ValueError("torch_threads must be positive")
        if self.device != "cpu":
            raise ValueError("only device=cpu is supported (no GPU, ADR-0003)")
        for name in (
            "learning_rate",
            "gamma",
            "gae_lambda",
            "clip_range",
            "ent_coef",
            "vf_coef",
            "max_grad_norm",
        ):
            _require_finite(name, getattr(self, name))
        if self.learning_rate <= 0:
            raise ValueError("learning_rate must be a positive number")
        if self.n_steps <= 0:
            raise ValueError("n_steps must be positive")
        if self.n_epochs <= 0:
            raise ValueError("n_epochs must be positive")
        buffer_size = self.n_steps * self.n_envs
        # SB3 advantage normalization needs more than one sample and batch_size > 1.
        if buffer_size <= 1:
            raise ValueError("n_steps * n_envs must be greater than 1")
        if self.batch_size <= 1:
            raise ValueError("batch_size must be greater than 1")
        if self.batch_size > buffer_size:
            raise ValueError("batch_size must be <= n_steps * n_envs")
        _require_positive_ints("net_arch_pi", self.net_arch_pi)
        _require_positive_ints("net_arch_vf", self.net_arch_vf)


def _require_finite(name: str, value: object) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite number")


def _require_positive_ints(name: str, values: list[int]) -> None:
    if not isinstance(values, list) or not values:
        raise ValueError(f"{name} must be a non-empty list of positive integers")
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a non-empty list of positive integers")


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def allocate_run_dir(runs_dir: Path, env_id: str, seed: int) -> tuple[str, Path]:
    """Create a new run directory. An existing directory is never overwritten."""
    runs_dir = Path(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    for attempt in range(100):
        run_id = new_run_id(env_id, seed, suffix=attempt or None)
        run_dir = runs_dir / run_id
        try:
            run_dir.mkdir(exist_ok=False)
        except FileExistsError:
            continue
        return run_id, run_dir
    raise RuntimeError("failed to allocate a unique run directory")


RELOAD_CHECK_STEPS = 256


def _deterministic_actions(model: PPO, observations: np.ndarray) -> np.ndarray:
    """Unclipped deterministic actions, so saturation cannot hide a difference."""
    obs_tensor, _ = model.policy.obs_to_tensor(observations)
    with torch.no_grad():
        actions = model.policy.get_distribution(obs_tensor).get_actions(
            deterministic=True
        )
    return actions.cpu().numpy()


def reload_check(
    model: PPO, env: VecEnv, model_path: Path, steps: int = RELOAD_CHECK_STEPS
) -> dict:
    """Compare the in-memory model with the reloaded model_path on the same observations."""
    observations = []
    obs = env.reset()
    for _ in range(steps):
        observations.append(obs)
        action, _ = model.predict(obs, deterministic=True)
        obs, _, _, _ = env.step(action)
    batch = np.concatenate(observations)
    loaded = PPO.load(model_path, device=model.device)
    diff = np.abs(
        _deterministic_actions(model, batch) - _deterministic_actions(loaded, batch)
    )
    return {
        "n_observations": int(batch.shape[0]),
        "max_abs_action_diff": float(diff.max()),
    }


def _mark_failed(run_dir: Path, metadata: dict) -> None:
    metadata["status"] = "failed"
    metadata["finished_at"] = now_iso()
    _write_json(run_dir / "metadata.json", metadata)


def train(config: TrainConfig, runs_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    """Train PPO and return the run directory."""
    config.validate()
    # Applies to this process. The NucBox check uses one env (DummyVecEnv).
    torch.set_num_threads(config.torch_threads)

    run_id, run_dir = allocate_run_dir(runs_dir, config.env_id, config.seed)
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

    env = None
    try:
        vec_cls = SubprocVecEnv if config.n_envs > 1 else DummyVecEnv
        env = make_vec_env(
            config.env_id,
            n_envs=config.n_envs,
            seed=config.seed,
            vec_env_cls=vec_cls,
        )
        model = PPO(
            config.policy,
            env,
            learning_rate=config.learning_rate,
            n_steps=config.n_steps,
            batch_size=config.batch_size,
            n_epochs=config.n_epochs,
            gamma=config.gamma,
            gae_lambda=config.gae_lambda,
            clip_range=config.clip_range,
            ent_coef=config.ent_coef,
            vf_coef=config.vf_coef,
            max_grad_norm=config.max_grad_norm,
            policy_kwargs={
                "net_arch": {
                    "pi": list(config.net_arch_pi),
                    "vf": list(config.net_arch_vf),
                }
            },
            seed=config.seed,
            device=config.device,
            tensorboard_log=str(run_dir / "tensorboard"),
            verbose=0,
        )
        # save_freq counts calls per env step, so divide by n_envs.
        checkpoint = CheckpointCallback(
            save_freq=max(config.save_every_steps // config.n_envs, 1),
            save_path=str(run_dir / "checkpoints"),
            name_prefix="ppo",
        )
        start = time.perf_counter()
        model.learn(total_timesteps=config.total_timesteps, callback=checkpoint)
        elapsed = time.perf_counter() - start
        model.save(run_dir / MODEL_FILE)
        steps = int(model.num_timesteps)
        metadata["reload_check"] = reload_check(model, env, run_dir / MODEL_FILE)
        metadata.update(
            status="finished",
            finished_at=now_iso(),
            elapsed_sec=elapsed,
            steps_per_sec=steps / elapsed if elapsed > 0 else None,
            num_timesteps=steps,
        )
        _write_json(run_dir / "metadata.json", metadata)
    except BaseException as exc:
        try:
            _mark_failed(run_dir, metadata)
        except (OSError, ValueError, TypeError) as write_error:
            exc.add_note(f"failed to record status=failed: {write_error}")
        raise
    finally:
        if env is not None:
            env.close()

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
    parser.add_argument("--n-steps", type=int, default=defaults.n_steps)
    parser.add_argument("--batch-size", type=int, default=defaults.batch_size)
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
        n_steps=args.n_steps,
        batch_size=args.batch_size,
        save_every_steps=args.save_every,
    )
    run_dir = train(config, args.runs_dir)
    print(f"run dir: {run_dir}")
    print(f"model  : {run_dir / MODEL_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
