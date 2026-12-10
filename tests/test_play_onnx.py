"""流用元 ONNX 方策の再生基盤（Issue #17）。歩行の成否は docs/research に記録し、ここでは判定しない。"""

import numpy as np
import pytest

pytest.importorskip("onnxruntime")

from biped.play_onnx import (
    ACT_DIM,
    DEFAULT_ONNX,
    DEFAULT_SCENE,
    EXPECTED_JOINTS,
    INIT_POS,
    OBS_DIM,
    DuckPlayer,
    build_model,
    run_episode,
)

pytestmark = pytest.mark.skipif(
    not (DEFAULT_SCENE.exists() and DEFAULT_ONNX.exists()),
    reason="third_party/open_duck_mini が未取得",
)


def test_model_has_free_base_and_imu():
    model = build_model()
    assert model.nq == 16 + 7  # 浮遊ベース(7) + 16関節
    assert model.nu == 16
    assert model.nsensor == 2


def test_observation_layout_at_reset():
    player = DuckPlayer(build_model(), DEFAULT_ONNX, period_steps=40)
    player.reset()
    cmd = np.array([0.1, 0, 0, 0, 0, 0, 0])
    obs = player.observe(cmd)
    assert obs.shape == (OBS_DIM,)
    assert np.all(np.isfinite(obs))
    # 並び：gyro3, accel3, 指令7, 関節角-初期姿勢14, 角速度x0.05 14, 過去行動14x3,
    #       モータ目標14, 接地2, 位相2
    assert np.allclose(obs[6:13], cmd)
    assert np.allclose(obs[13:27], 0.0, atol=1e-6)  # 初期姿勢との差
    assert np.allclose(obs[41:83], 0.0)  # 過去行動は0
    assert np.allclose(obs[83:97], INIT_POS)
    assert np.allclose(obs[99:101], [1.0, 0.0])  # 位相0
    assert len(INIT_POS) == ACT_DIM


def test_policy_output_is_finite_and_shaped():
    player = DuckPlayer(build_model(), DEFAULT_ONNX, period_steps=40)
    player.reset()
    out = player.session.run(None, {"obs": player.observe(np.zeros(7))[None]})[0]
    assert out.shape == (1, ACT_DIM)
    assert np.all(np.isfinite(out))


def test_short_episode_runs():
    result = run_episode(seconds=1.0)
    assert result.all_finite and not result.diverged
    assert not result.fell
    assert result.seconds_survived == pytest.approx(1.0)


def test_joint_order_matches_expected_names():
    player = DuckPlayer(build_model(), DEFAULT_ONNX, period_steps=40)
    assert tuple(player.policy_joints) == EXPECTED_JOINTS


def test_joint_order_mismatch_is_rejected(monkeypatch):
    import biped.play_onnx as mod

    swapped = (EXPECTED_JOINTS[1], EXPECTED_JOINTS[0], *EXPECTED_JOINTS[2:])
    monkeypatch.setattr(mod, "EXPECTED_JOINTS", swapped)
    with pytest.raises(ValueError, match="関節の並び"):
        mod.DuckPlayer(build_model(), DEFAULT_ONNX, period_steps=40)


def test_non_finite_observation_is_not_fed_to_policy():
    player = DuckPlayer(build_model(), DEFAULT_ONNX, period_steps=40)
    player.reset()
    player.data.qpos[player.qadr[0]] = np.nan
    before = player.phase_i
    assert player.step_control(np.zeros(7)) is False
    assert player.phase_i == before  # 方策も状態更新も実行されていない


def test_result_records_conditions():
    base = run_episode(seconds=0.2)
    changed = run_episode(seconds=0.2, joint={"damping": 0.123})
    assert changed.joint_params["damping"] == [0.123]
    assert base.joint_params != changed.joint_params
    assert len(base.onnx_sha256) == 64
    assert base.onnx_path.endswith(DEFAULT_ONNX.name)
