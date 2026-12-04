"""Tests for training, saving, reloading and independent evaluation (T02)."""

import json

import pytest
from stable_baselines3 import PPO

from biped.evaluate import EVAL_FILE, default_eval_seed, evaluate
from biped.train import MODEL_FILE, TrainConfig, train


@pytest.fixture(scope="module")
def trained_run(tmp_path_factory):
    runs_dir = tmp_path_factory.mktemp("runs")
    config = TrainConfig(total_timesteps=2048, seed=7, save_every_steps=1024)
    return train(config, runs_dir)


def test_train_writes_artifacts_and_metadata(trained_run):
    assert (trained_run / MODEL_FILE).exists()
    assert list((trained_run / "checkpoints").glob("ppo_*_steps.zip"))
    assert (trained_run / "tensorboard").exists()

    config = json.loads((trained_run / "config.json").read_text(encoding="utf-8"))
    assert config["seed"] == 7 and config["device"] == "cpu"

    meta = json.loads((trained_run / "metadata.json").read_text(encoding="utf-8"))
    assert meta["run_id"] == trained_run.name
    assert meta["status"] == "finished"
    assert meta["num_timesteps"] >= 2048
    assert meta["started_at"] and meta["finished_at"]
    assert meta["environment"]["packages"]["stable-baselines3"]
    assert "commit" in meta["git"] and "dirty" in meta["git"]


def test_saved_model_reloads(trained_run):
    model = PPO.load(trained_run / MODEL_FILE, device="cpu")
    assert model.num_timesteps >= 2048


def test_evaluate_runs_ten_independent_episodes(trained_run):
    result = evaluate(trained_run)
    assert result["train_seed"] == 7
    assert result["eval_seed"] == default_eval_seed(7) != 7
    assert len(result["episodes"]) == 10
    assert {e["seed"] for e in result["episodes"]} == set(range(1007, 1017))
    summary = result["summary"]
    assert 0.0 <= summary["fall_rate"] <= 1.0
    assert summary["duration_sec_mean"] > 0
    saved = json.loads((trained_run / EVAL_FILE).read_text(encoding="utf-8"))
    assert saved["summary"] == summary


def test_evaluate_rejects_overlap_with_training_seed(trained_run):
    with pytest.raises(ValueError, match="training seed"):
        evaluate(trained_run, n_episodes=3, eval_seed=6)


def test_evaluate_rejects_non_positive_episodes(trained_run):
    with pytest.raises(ValueError):
        evaluate(trained_run, n_episodes=0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"total_timesteps": 0},
        {"n_envs": 0},
        {"save_every_steps": 0},
        {"device": "cuda"},
    ],
)
def test_train_config_validation(kwargs, tmp_path):
    with pytest.raises(ValueError):
        train(TrainConfig(**kwargs), tmp_path)
    assert not any(tmp_path.iterdir())


@pytest.mark.slow
def test_train_with_multiple_envs(tmp_path):
    run = train(TrainConfig(total_timesteps=4096, n_envs=2, seed=1), tmp_path)
    assert (run / MODEL_FILE).exists()
