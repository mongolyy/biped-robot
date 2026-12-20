"""T03-b 評価（#40）と関節トルクのゲート比較（#41）のテスト。"""

import json
import math

import numpy as np
import pytest

from biped.envs.biped_walk import BipedWalkEnv
from biped.model import LEG_JOINT_NAMES, UPSTREAM_SCENE
from biped.t03 import (
    COMMAND_VX,
    EPISODE_SECONDS,
    count_steps,
    criteria_met,
    evaluate_t03,
    heading_displacement,
    run_for_model,
    t03_env_config,
    training_gate,
    zero_policy,
)
from biped.t03 import (
    main as t03_main,
)
from biped.torque import (
    PEAK_LIMIT_NM,
    RMS_LIMIT_NM,
    STALL_TORQUE_NM,
    estimate_current_a,
    format_table,
    gate_passed,
    gate_rows,
)
from biped.torque import (
    main as torque_main,
)
from biped.train import TrainConfig, train

# 流用元の MJCF（サブモジュール）が要るテスト。CI はサブモジュールを取得しない。
needs_model = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(),
    reason="third_party/open_duck_mini が未取得。skip 中は環境を確認していない",
)

MIN_DISTANCE_STANDING = 0.2  # 直立（行動 0）で前進しない目安 [m]


# --- 歩数 ---
def _forces(left, right):
    return np.column_stack([left, right]).astype(float)


def test_count_steps_counts_reload_after_long_swing():
    on, off = 20.0, 0.0
    left = [on, on, off, off, off, on, on]  # 3 周期の遊脚 → 1 歩
    right = [on] * 7
    assert count_steps(_forces(left, right)) == 1


def test_count_steps_ignores_short_dips():
    on, off = 20.0, 0.0
    left = [on, off, off, on, off, on]  # 2 周期と 1 周期の離地は歩にしない
    assert count_steps(_forces(left, [on] * 6)) == 0


def test_count_steps_needs_initial_contact_and_sums_both_feet():
    on, off = 20.0, 0.0
    # 最初の接地までの離地は数えない。
    left = [off, off, off, on, off, off, off, on]
    right = [on, off, off, off, on, off, off, off]
    assert count_steps(_forces(left, right)) == 2


def test_count_steps_threshold_is_exclusive():
    at = 10.0
    left = [20.0, at, at, at, 20.0]
    assert count_steps(_forces(left, [20.0] * 5), threshold=10.0) == 1


@pytest.mark.parametrize("bad", [np.zeros(5), np.zeros((5, 3))])
def test_count_steps_rejects_bad_shape(bad):
    with pytest.raises(ValueError):
        count_steps(bad)


def test_count_steps_rejects_non_positive_swing():
    with pytest.raises(ValueError):
        count_steps(np.zeros((3, 2)), min_swing=0)


# --- 変位 ---
def test_heading_displacement_uses_initial_heading():
    forward, lateral = heading_displacement([0, 0], [1.0, 0.5], 0.0)
    assert forward == pytest.approx(1.0) and lateral == pytest.approx(0.5)
    forward, lateral = heading_displacement([1, 1], [1.0, 3.0], math.pi / 2)
    assert forward == pytest.approx(2.0) and lateral == pytest.approx(0.0, abs=1e-12)
    _, lateral = heading_displacement([0, 0], [0.0, -0.3], 0.0)
    assert lateral == pytest.approx(0.3)


# --- 条件 ---
def test_env_config_follows_t03_conditions():
    nominal = t03_env_config("nominal")
    assert nominal.episode_seconds == EPISODE_SECONDS == 10.0
    assert nominal.command_vx_range == (COMMAND_VX, COMMAND_VX)
    assert nominal.randomize is False
    assert t03_env_config("randomized").randomize is True
    with pytest.raises(ValueError):
        t03_env_config("other")


@needs_model
def test_env_info_has_torque_and_foot_force():
    env = BipedWalkEnv(t03_env_config("nominal"))
    env.reset(seed=0)
    for _ in range(30):
        *_, info = env.step(np.zeros(10))
    assert info["foot_force"].shape == (2,)
    assert np.all(info["foot_force"] > 0)  # 直立で両足が接地
    for key in ("actuator_force", "motor_torque"):
        sq, peak = info[f"{key}_sq_mean"], info[f"{key}_abs_max"]
        assert sq.shape == peak.shape == (10,)
        assert np.all(peak + 1e-12 >= np.sqrt(sq))
    env.close()


@needs_model
def test_env_motor_torque_is_actuator_force_minus_back_emf(monkeypatch):
    """制御周期を 1 物理ステップにすると、info の電流相当は最後の状態の
    actuator_force − K_EMF·ω に一致する。動いている関節では actuator_force と違う。"""
    from biped.envs import biped_walk
    from biped.model import K_EMF_BAM_M6

    monkeypatch.setattr(biped_walk, "PHYSICS_SUBSTEPS", 1)
    env = BipedWalkEnv(t03_env_config("nominal"))
    env.reset(seed=0)
    for _ in range(3):
        *_, info = env.step(np.full(10, 0.5))
    d = env.data
    vadr = [env.model.joint(n).dofadr[0] for n in LEG_JOINT_NAMES]
    motor = d.actuator_force - K_EMF_BAM_M6 * d.qvel[vadr]
    assert info["motor_torque_abs_max"] == pytest.approx(np.abs(motor))
    assert info["actuator_force_abs_max"] == pytest.approx(np.abs(d.actuator_force))
    assert np.any(np.abs(d.qvel[vadr]) > 1e-3)
    assert not np.allclose(info["motor_torque_abs_max"], info["actuator_force_abs_max"])
    env.close()


@needs_model
def test_evaluate_t03_with_zero_policy():
    result = evaluate_t03(zero_policy, "nominal", eval_seed=0, n_episodes=2)
    assert result["n_episodes"] == 2 and len(result["episodes"]) == 2
    for e in result["episodes"]:
        assert e["end_reason"] == "time_limit" and not e["fell"]
        assert e["duration_sec"] == pytest.approx(EPISODE_SECONDS)
        assert abs(e["distance_m"]) < MIN_DISTANCE_STANDING
        assert not e["success"]
        assert len(e["torque_rms_nm"]) == len(e["torque_peak_nm"]) == 10
        assert len(e["motor_torque_rms_nm"]) == len(e["motor_torque_peak_nm"]) == 10
        assert "_torque_sq_sum" not in e and "_motor_torque_sq_sum" not in e
    assert set(result["torque"]) == set(LEG_JOINT_NAMES)
    assert set(result["motor_torque"]) == set(LEG_JOINT_NAMES)
    # 10 試行以外は基準を判定しない。暫定値のため総合判定は常に保留。
    assert result["criteria_met"] is None
    assert result["verdict"] == "pending"
    assert result["deviations"]
    json.dumps(result, allow_nan=False)


@needs_model
def test_evaluate_t03_is_reproducible_with_same_seed():
    a = evaluate_t03(zero_policy, "randomized", eval_seed=3, n_episodes=1)
    b = evaluate_t03(zero_policy, "randomized", eval_seed=3, n_episodes=1)
    assert a["episodes"] == b["episodes"]


@needs_model
def test_evaluate_t03_rejects_non_positive_episodes():
    with pytest.raises(ValueError):
        evaluate_t03(zero_policy, "nominal", eval_seed=0, n_episodes=0)


# --- 判断ゲート ---
@pytest.mark.parametrize(
    ("metadata", "reached"),
    [
        (None, None),
        ({}, None),
        ({"num_timesteps": 1_000_000, "elapsed_sec": 3600.0}, False),
        ({"num_timesteps": 50_000_000, "elapsed_sec": 3600.0}, True),
        ({"num_timesteps": 1_000_000, "elapsed_sec": 24 * 3600.0}, True),
        ({"num_timesteps": None, "elapsed_sec": None}, None),
    ],
)
def test_training_gate(metadata, reached):
    assert training_gate(metadata)["reached"] is reached


# --- 学習済みモデルの評価 ---
@pytest.fixture(scope="module")
def biped_run(tmp_path_factory):
    config = TrainConfig(
        env_id="BipedWalk-v0",
        total_timesteps=64,
        seed=5,
        n_steps=32,
        batch_size=16,
        save_every_steps=32,
    )
    return train(config, tmp_path_factory.mktemp("runs"))


@needs_model
def test_run_for_model_writes_both_conditions(biped_run):
    results = run_for_model(biped_run, n_episodes=1)
    assert set(results) == {"nominal", "randomized"}
    for condition in results:
        saved = json.loads(
            (biped_run / f"t03_{condition}.json").read_text(encoding="utf-8")
        )
        assert saved["condition"] == condition
        assert saved["train_seed"] == 5
        assert saved["eval_seed"] == 1005  # 学習 seed と重ならない
        assert saved["training_gate"]["reached"] is False
        assert saved["criteria_met"] is None  # 1 試行では判定しない
        assert saved["redesign_needed"] is None
        assert saved["git"]["commit"]


@needs_model
def test_run_for_model_rejects_overlapping_seed(biped_run):
    with pytest.raises(ValueError):
        run_for_model(biped_run, ("nominal",), n_episodes=1, eval_seed=5)


def test_run_for_model_rejects_other_env(tmp_path):
    run = tmp_path / "walker"
    run.mkdir()
    (run / "config.json").write_text(
        json.dumps({"env_id": "Walker2d-v5", "seed": 0}), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        run_for_model(run, n_episodes=1)


@needs_model
def test_t03_cli_zero_policy_and_torque_cli(tmp_path, capsys):
    out = tmp_path / "standing.json"
    assert (
        t03_main(
            [
                "--zero-policy",
                "--condition",
                "nominal",
                "--episodes",
                "1",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert json.loads(out.read_text(encoding="utf-8"))["policy"] == "zero"
    assert torque_main([str(out)]) == 0
    text = capsys.readouterr().out
    assert "left_hip_roll" in text and "gate (torque only)" in text
    assert "電流相当" in text


def test_torque_cli_reads_legacy_result_without_motor_torque(tmp_path, capsys):
    stats = _stats(0.1, 0.2)
    legacy = {"condition": "nominal", "torque": {"left_knee": stats}}
    path = tmp_path / "old.json"
    path.write_text(json.dumps(legacy), encoding="utf-8")
    assert torque_main([str(path)]) == 0
    text = capsys.readouterr().out
    assert "旧形式" in text and "gate (torque only): pass" in text


def test_t03_cli_argument_errors(tmp_path):
    with pytest.raises(SystemExit):
        t03_main([])
    with pytest.raises(SystemExit):
        t03_main(["--zero-policy"])  # --out が無い
    with pytest.raises(SystemExit):
        t03_main(["--zero-policy", "--out", str(tmp_path / "x.json")])  # both


# --- トルクのゲート ---
def test_gate_limits_follow_adr_0009():
    assert STALL_TORQUE_NM == pytest.approx(1.9123, abs=1e-4)
    assert RMS_LIMIT_NM == pytest.approx(STALL_TORQUE_NM / 3)
    assert PEAK_LIMIT_NM == pytest.approx(STALL_TORQUE_NM * 0.7)


def _stats(rms, peak, rms_all=None):
    return {
        "rms_worst_episode_nm": rms,
        "rms_nm": rms if rms_all is None else rms_all,
        "peak_nm": peak,
    }


def test_gate_rows_judge_worst_episode_rms_and_peak():
    rows = gate_rows(
        {
            "ok": _stats(RMS_LIMIT_NM, PEAK_LIMIT_NM),
            "rms_ng": _stats(RMS_LIMIT_NM + 1e-6, 0.1, rms_all=0.1),
            "peak_ng": _stats(0.1, PEAK_LIMIT_NM + 1e-6),
            "stall": _stats(0.1, STALL_TORQUE_NM + 0.5),
        }
    )
    by = {r["joint"]: r for r in rows}
    assert by["ok"]["rms_ok"] and by["ok"]["peak_ok"]
    assert not by["rms_ng"]["rms_ok"]
    assert not by["peak_ng"]["peak_ok"] and not by["peak_ng"]["exceeds_stall"]
    assert by["stall"]["exceeds_stall"]
    assert not gate_passed(rows)
    assert gate_passed([by["ok"]])
    assert not gate_passed([])
    assert "（ストール超）" in format_table(rows)
    assert all(r["force_peak_nm"] is None and r["saturated"] is None for r in rows)


def test_gate_rows_mark_saturation_from_actuator_force():
    motor = {"a": _stats(0.3, 0.9), "b": _stats(0.3, 0.9)}
    force = {"a": _stats(0.5, STALL_TORQUE_NM), "b": _stats(0.5, 1.5)}
    by = {r["joint"]: r for r in gate_rows(motor, force)}
    # 判定は電流相当で行い、出力の飽和は別に示す。
    assert by["a"]["rms_ok"] and by["a"]["peak_ok"] and by["a"]["saturated"]
    assert by["b"]["force_peak_nm"] == pytest.approx(1.5) and not by["b"]["saturated"]
    assert "（飽和）" in format_table(list(by.values()))


def test_estimate_current_is_linear_in_torque():
    assert estimate_current_a(STALL_TORQUE_NM) == pytest.approx(2.5)
    assert estimate_current_a(-STALL_TORQUE_NM / 2) == pytest.approx(1.25)


@needs_model
def test_t03_cli_evaluates_checkpoint(biped_run):
    checkpoint = min((biped_run / "checkpoints").glob("ppo_*_steps.zip"))
    rel = str(checkpoint.relative_to(biped_run))
    args = [str(biped_run), "--condition", "nominal", "--episodes", "1"]
    assert t03_main([*args, "--model-file", rel]) == 0
    saved = json.loads((biped_run / "t03_nominal.json").read_text(encoding="utf-8"))
    assert saved["model_file"] == rel


@pytest.mark.parametrize(
    ("n_episodes", "successes", "expected"),
    [(10, 8, True), (10, 10, True), (10, 7, False), (20, 8, None), (5, 5, None)],
)
def test_criteria_met_only_for_ten_episodes(n_episodes, successes, expected):
    assert criteria_met(n_episodes, successes) is expected


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan")])
def test_gate_rows_reject_non_finite(bad):
    torque = {"left_knee": {"rms_worst_episode_nm": bad, "rms_nm": 0.1, "peak_nm": 0.1}}
    with pytest.raises(ValueError):
        gate_rows(torque)
