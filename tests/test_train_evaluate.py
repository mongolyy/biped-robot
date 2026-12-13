"""Tests for training, saving, reloading and independent evaluation (T02)."""

import json
import math
from pathlib import Path

import pytest
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.env_util import make_vec_env

from biped.evaluate import (
    EVAL_FILE,
    control_cost,
    default_eval_seed,
    episode_velocity_mps,
    evaluate,
    seeds_overlap,
)
from biped.runmeta import git_state, new_run_id
from biped.train import (
    MODEL_FILE,
    RELOAD_CHECK_STEPS,
    TrainConfig,
    allocate_run_dir,
    reload_check,
    train,
)


@pytest.fixture(scope="module")
def trained_run(tmp_path_factory):
    runs_dir = tmp_path_factory.mktemp("runs")
    config = TrainConfig(
        total_timesteps=64,
        seed=7,
        n_steps=32,
        batch_size=16,
        save_every_steps=32,
    )
    return train(config, runs_dir)


def test_installed_torch_is_cpu_build():
    assert torch.version.cuda is None
    assert not torch.cuda.is_available()


def test_default_config_records_ppo_hyperparameters():
    config = TrainConfig()
    assert config.algorithm == "PPO"
    assert config.policy == "MlpPolicy"
    assert config.device == "cpu"
    assert config.learning_rate == 3e-4
    assert config.n_steps == 2048
    assert config.batch_size == 64
    assert config.net_arch_pi == [64, 64]
    assert config.net_arch_vf == [64, 64]


def test_train_writes_artifacts_and_metadata(trained_run):
    assert (trained_run / MODEL_FILE).exists()
    assert list((trained_run / "checkpoints").glob("ppo_*_steps.zip"))
    assert list((trained_run / "tensorboard").rglob("events.out.tfevents*"))

    config = json.loads((trained_run / "config.json").read_text(encoding="utf-8"))
    assert config["seed"] == 7 and config["device"] == "cpu"
    assert config["learning_rate"] == 3e-4
    assert config["n_steps"] == 32 and config["batch_size"] == 16
    assert config["net_arch_pi"] == [64, 64]

    meta = json.loads((trained_run / "metadata.json").read_text(encoding="utf-8"))
    assert meta["run_id"] == trained_run.name
    assert meta["status"] == "finished"
    assert meta["num_timesteps"] >= 64
    assert meta["started_at"] and meta["finished_at"]
    assert meta["environment"]["packages"]["stable-baselines3"]
    assert meta["environment"]["packages"]["torch"]
    assert "commit" in meta["git"] and "dirty" in meta["git"]


def test_saved_model_reloads(trained_run):
    model = PPO.load(trained_run / MODEL_FILE, device="cpu")
    assert model.num_timesteps >= 64
    assert model.n_steps == 32
    assert model.batch_size == 16
    assert model.learning_rate == 3e-4
    assert model.policy.net_arch == {"pi": [64, 64], "vf": [64, 64]}


def test_reloaded_model_returns_same_actions(trained_run):
    # T02 criterion 2: same deterministic actions before saving and after reloading.
    meta = json.loads((trained_run / "metadata.json").read_text(encoding="utf-8"))
    check = meta["reload_check"]
    assert check["n_observations"] == RELOAD_CHECK_STEPS
    assert 0.0 <= check["max_abs_action_diff"] <= 1e-6


def test_reload_check_detects_different_parameters(trained_run, tmp_path):
    env = make_vec_env("Walker2d-v5", n_envs=1, seed=0)
    try:
        model = PPO.load(trained_run / MODEL_FILE, env=env, device="cpu")
        with torch.no_grad():
            for param in model.policy.parameters():
                param.add_(0.1)
        check = reload_check(model, env, trained_run / MODEL_FILE, steps=8)
    finally:
        env.close()
    assert check["n_observations"] == 8
    assert check["max_abs_action_diff"] > 1e-3


def test_evaluate_runs_ten_independent_episodes(trained_run):
    result = evaluate(trained_run)
    assert result["train_seed"] == 7
    assert result["n_envs"] == 1
    assert result["train_status"] == "finished"
    assert result["eval_seed"] == default_eval_seed(7) != 7
    assert result["energy_indicator"] == "ctrl_cost"
    assert len(result["episodes"]) == 10
    assert {e["seed"] for e in result["episodes"]} == set(range(1007, 1017))
    summary = result["summary"]
    assert 0.0 <= summary["fall_rate"] <= 1.0
    assert summary["duration_sec_mean"] > 0
    assert summary["ctrl_cost_mean"] >= 0
    assert all(episode["ctrl_cost"] >= 0 for episode in result["episodes"])
    assert all(math.isfinite(episode["velocity_mps"]) for episode in result["episodes"])
    saved = json.loads((trained_run / EVAL_FILE).read_text(encoding="utf-8"))
    assert saved["summary"] == summary


def test_evaluate_cli(trained_run, capsys):
    from biped.evaluate import main

    assert main([str(trained_run), "--episodes", "2", "--eval-seed", "3000"]) == 0
    assert "ctrl cost" in capsys.readouterr().out
    saved = json.loads((trained_run / EVAL_FILE).read_text(encoding="utf-8"))
    assert saved["summary"]["n_episodes"] == 2
    assert saved["eval_seed"] == 3000


def test_evaluate_cli_render_requests_human_mode(trained_run, monkeypatch):
    # ウィンドウは開かず、human モードで環境を作ることだけを確かめる（#76）。
    import gymnasium as gym

    from biped.evaluate import main

    modes = []
    real_make = gym.make

    def make(env_id, **kwargs):
        modes.append(kwargs.get("render_mode"))
        return real_make(env_id)

    monkeypatch.setattr("biped.evaluate.gym.make", make)
    args = [str(trained_run), "--episodes", "1", "--eval-seed", "3000", "--render"]
    assert main(args) == 0
    assert modes == ["human"]


def test_train_cli_smoke(tmp_path, capsys):
    from biped.train import main

    assert (
        main(
            [
                "--timesteps",
                "16",
                "--seed",
                "3",
                "--n-steps",
                "16",
                "--batch-size",
                "8",
                "--save-every",
                "16",
                "--runs-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert "model" in capsys.readouterr().out
    runs = list(tmp_path.iterdir())
    assert len(runs) == 1
    assert (runs[0] / MODEL_FILE).exists()


def test_evaluate_rejects_overlap_with_training_seed(trained_run):
    with pytest.raises(ValueError, match="training seed"):
        evaluate(trained_run, n_episodes=3, eval_seed=6)


def test_evaluate_rejects_overlap_with_parallel_training_seeds(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "config.json").write_text(
        json.dumps({"env_id": "Walker2d-v5", "seed": 7, "n_envs": 4}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="training seed"):
        evaluate(run, n_episodes=1, eval_seed=10)


def test_evaluate_accepts_seed_ranges_that_only_touch_training(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "config.json").write_text(
        json.dumps({"env_id": "Walker2d-v5", "seed": 7, "n_envs": 1}),
        encoding="utf-8",
    )
    # The seed check passes; loading then fails because no model was saved.
    for eval_seed in (8, 4):
        with pytest.raises(FileNotFoundError):
            evaluate(run, n_episodes=3, eval_seed=eval_seed)


@pytest.mark.parametrize(
    ("train_seed", "n_envs", "eval_seed", "n_episodes", "overlaps"),
    [
        (7, 1, 8, 3, False),
        (7, 1, 4, 3, False),
        (7, 1, 6, 3, True),
        (7, 4, 10, 1, True),
        (7, 4, 11, 1, False),
    ],
)
def test_seeds_overlap_boundaries(train_seed, n_envs, eval_seed, n_episodes, overlaps):
    assert seeds_overlap(train_seed, n_envs, eval_seed, n_episodes) is overlaps


def test_evaluate_rejects_non_positive_episodes(trained_run):
    with pytest.raises(ValueError):
        evaluate(trained_run, n_episodes=0)


def test_control_cost_uses_walker_reward_ctrl():
    assert control_cost({"reward_ctrl": -0.25}, [1.0, 2.0]) == pytest.approx(0.25)


def test_control_cost_falls_back_to_squared_action():
    assert control_cost({}, [1.0, 2.0]) == pytest.approx(5.0)


def test_episode_velocity_is_zero_when_duration_is_zero():
    assert episode_velocity_mps(1.0, 0.0) == 0.0
    assert episode_velocity_mps(1.0, 2.0) == pytest.approx(0.5)


def test_git_state_ignores_repository_overrides(monkeypatch):
    monkeypatch.setenv("GIT_DIR", "/tmp/not-a-git-dir")
    monkeypatch.setenv("GIT_WORK_TREE", "/tmp/not-a-work-tree")
    state = git_state(Path.cwd())
    assert state["commit"] is not None
    assert len(state["commit"]) == 40
    assert isinstance(state["dirty"], bool)


def test_new_run_id_keeps_env_and_seed():
    assert new_run_id("Walker2d-v5", 0).endswith("_Walker2d-v5_s0")
    assert new_run_id("Walker2d-v5", 0, suffix=2).endswith("_Walker2d-v5_s0_2")


def test_allocate_run_dir_does_not_overwrite(tmp_path, monkeypatch):
    from biped import train as train_mod

    def fixed_id(env_id: str, seed: int, *, suffix: int | None = None) -> str:
        base = f"fixed_{env_id}_s{seed}"
        return base if not suffix else f"{base}_{suffix}"

    monkeypatch.setattr(train_mod, "new_run_id", fixed_id)
    first_id, first_dir = allocate_run_dir(tmp_path, "Walker2d-v5", 0)
    second_id, second_dir = allocate_run_dir(tmp_path, "Walker2d-v5", 0)
    assert first_id != second_id
    assert first_dir != second_dir
    assert first_dir.is_dir() and second_dir.is_dir()


def test_save_failure_marks_run_failed(tmp_path, monkeypatch):
    def fail_save(self, path, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("biped.train.PPO.save", fail_save)
    config = TrainConfig(
        total_timesteps=16,
        n_steps=16,
        batch_size=8,
        save_every_steps=1_000_000,
        seed=0,
    )
    with pytest.raises(OSError, match="disk full"):
        train(config, tmp_path)
    runs = list(tmp_path.iterdir())
    assert len(runs) == 1
    meta = json.loads((runs[0] / "metadata.json").read_text(encoding="utf-8"))
    assert meta["status"] == "failed"
    assert meta["finished_at"]
    assert not (runs[0] / MODEL_FILE).exists()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"total_timesteps": 0},
        {"n_envs": 0},
        {"save_every_steps": 0},
        {"device": "cuda"},
        {"n_steps": 0},
        {"batch_size": 1},
        {"learning_rate": 0},
        {"n_epochs": 0},
        {"n_steps": 1, "n_envs": 1},
        {"batch_size": 4096},
        {"net_arch_pi": []},
        {"learning_rate": float("nan")},
        {"learning_rate": float("inf")},
        {"learning_rate": float("-inf")},
        {"gamma": float("inf")},
        {"gae_lambda": float("nan")},
        {"algorithm": "SAC"},
    ],
)
def test_train_config_validation(kwargs, tmp_path):
    with pytest.raises(ValueError):
        train(TrainConfig(**kwargs), tmp_path)
    assert not any(tmp_path.iterdir())


def test_finite_hyperparameters_pass_validation():
    TrainConfig(learning_rate=1e-4, gamma=0.99, ent_coef=0.0).validate()


def test_evaluate_ignores_incomplete_metadata(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "config.json").write_text(
        json.dumps({"env_id": "Walker2d-v5", "seed": 0, "n_envs": 1}),
        encoding="utf-8",
    )
    (run / "metadata.json").write_text("{", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        evaluate(run, n_episodes=1, eval_seed=1000)


def test_metadata_write_failure_is_noted_on_the_training_error(tmp_path, monkeypatch):
    from biped import train as train_mod

    def fail_save(self, path, *args, **kwargs):
        raise OSError("disk full")

    real_write = train_mod._write_json

    def fail_failed_record(path, payload):
        if isinstance(payload, dict) and payload.get("status") == "failed":
            raise OSError("cannot record")
        real_write(path, payload)

    monkeypatch.setattr(train_mod.PPO, "save", fail_save)
    monkeypatch.setattr(train_mod, "_write_json", fail_failed_record)
    config = TrainConfig(
        total_timesteps=16,
        n_steps=16,
        batch_size=8,
        save_every_steps=1_000_000,
        seed=0,
    )
    with pytest.raises(OSError, match="disk full") as caught:
        train(config, tmp_path)
    assert any("cannot record" in note for note in caught.value.__notes__)


@pytest.mark.slow
def test_train_with_multiple_envs(tmp_path):
    run = train(
        TrainConfig(
            total_timesteps=32,
            n_envs=2,
            n_steps=16,
            batch_size=16,
            seed=1,
            save_every_steps=32,
        ),
        tmp_path,
    )
    assert (run / MODEL_FILE).exists()
