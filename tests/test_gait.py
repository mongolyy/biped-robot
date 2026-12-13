"""参照歩容の生成器と開ループ再生（Issue #71）。歩けるかの判定は docs/research に記録する。"""

import math

import mujoco
import numpy as np
import pytest

from biped.gait import (
    JOINT_ORDER,
    SHIN_M,
    THIGH_M,
    GaitParams,
    foot_target,
    leg_ik,
    reference_joints,
)
from biped.model import LEG_JOINT_NAMES, UPSTREAM_SCENE, load_joint_limits, load_model

needs_model = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(), reason="third_party/open_duck_mini が未取得"
)


def test_joint_order_matches_model():
    assert JOINT_ORDER == LEG_JOINT_NAMES


def test_straight_leg_is_zero():
    hip, knee, ankle = leg_ik(0.0, THIGH_M + SHIN_M)
    assert hip == pytest.approx(0.0, abs=1e-6)
    assert knee == pytest.approx(0.0, abs=1e-6)
    assert ankle == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("x,z", [(0.0, 0.14), (0.03, 0.13), (-0.02, 0.145)])
def test_ik_reaches_target_and_keeps_foot_flat(x, z):
    hip, knee, ankle = leg_ik(x, z)
    # 共通の符号：角度は鉛直下向きからの「前」への回転。
    fx = THIGH_M * math.sin(hip) + SHIN_M * math.sin(hip + knee)
    fz = THIGH_M * math.cos(hip) + SHIN_M * math.cos(hip + knee)
    assert fx == pytest.approx(x, abs=1e-9)
    assert fz == pytest.approx(z, abs=1e-9)
    assert hip + knee + ankle == pytest.approx(0.0, abs=1e-12)
    assert knee > 0  # 鳥のように膝を後ろへ出す（流用元の立ち姿勢と同じ向き）


def test_default_stance_is_close_to_upstream_init_pose():
    """流用元の立ち姿勢（左 股関節 −0.63、膝 +1.37、足首 −0.78）と同じ向きの膝。"""
    q = reference_joints(0.0, 0.0, GaitParams(step_height_m=0.0, leg_height_m=0.12))
    assert q[2] == pytest.approx(-0.63, abs=0.1)
    assert q[3] == pytest.approx(1.37, abs=0.15)
    assert q[4] == pytest.approx(-0.74, abs=0.1)
    assert q[7] == pytest.approx(0.63, abs=0.1)  # 右は股関節ピッチの軸が逆


def test_ik_rejects_unreachable():
    with pytest.raises(ValueError):
        leg_ik(0.0, 0.2)


def test_stance_and_swing_timing():
    p = GaitParams(step_height_m=0.02, swing_ratio=0.5)
    # 左は位相 [0, 0.5) で支持（持ち上げない）、[0.5, 1) で遊脚。
    for phase in np.linspace(0.0, 0.49, 20):
        assert foot_target(phase, 0.1, p)[1] == pytest.approx(p.leg_height_m)
    assert foot_target(0.75, 0.1, p)[1] == pytest.approx(p.leg_height_m - 0.02)


def test_stance_foot_moves_backward_at_command_speed():
    p = GaitParams(period_sec=0.8, swing_ratio=0.3)
    vx = 0.1
    a = foot_target(0.0, vx, p)[0]
    b = foot_target(0.1, vx, p)[0]
    assert (a - b) / (0.1 * p.period_sec) == pytest.approx(vx)


def test_reference_is_continuous_over_a_cycle():
    p = GaitParams(step_height_m=0.02, swing_ratio=0.3, sway_rad=0.1)
    phases = np.linspace(0.0, 1.0, 401)
    q = np.array([reference_joints(ph, 0.1, p) for ph in phases])
    assert np.all(np.isfinite(q))
    assert np.max(np.abs(np.diff(q, axis=0))) < 0.05
    assert np.allclose(q[0], q[-1], atol=1e-9)


def test_sweep_references_are_within_joint_limits():
    """掃引する歩容は可動域（configs/joint_limits.yaml）の内側にある。"""
    from biped.gait_playback import sweep_grid

    limits = load_joint_limits()
    lo = np.array([limits[n]["min"] for n in LEG_JOINT_NAMES])
    hi = np.array([limits[n]["max"] for n in LEG_JOINT_NAMES])
    for p, vx in sweep_grid():
        for ph in np.linspace(0.0, 1.0, 41):
            q = reference_joints(ph, vx, p)
            assert np.all(q >= lo) and np.all(q <= hi), (p, ph)


def test_invalid_params_are_rejected():
    with pytest.raises(ValueError):
        reference_joints(0.0, 0.1, GaitParams(swing_ratio=0.7))
    with pytest.raises(ValueError):
        reference_joints(math.nan, 0.1, GaitParams())


@needs_model
@pytest.mark.parametrize("phase", [0.0, 0.3, 0.8])
def test_ik_matches_model_kinematics(phase):
    """MJCF の順運動学で、足首の位置と足裏の水平を確かめる（胴体は水平）。"""
    model = load_model()
    data = mujoco.MjData(model)
    p = GaitParams(step_height_m=0.02, foot_x_offset_m=0.01)
    vx = 0.1
    q = reference_joints(phase, vx, p)
    qadr = [model.joint(n).qposadr[0] for n in LEG_JOINT_NAMES]
    data.qpos[qadr] = q
    data.qpos[2] = 0.3
    mujoco.mj_kinematics(model, data)
    for side, offset, body in (
        ("left", 0.0, "foot_assembly"),
        ("right", 0.5, "foot_assembly_2"),
    ):
        hip = data.xanchor[model.joint(f"{side}_hip_pitch").id]
        ankle = data.xanchor[model.joint(f"{side}_ankle").id]
        x, z = foot_target(phase + offset, vx, p)
        assert ankle[0] - hip[0] == pytest.approx(x, abs=2e-3)
        assert hip[2] - ankle[2] == pytest.approx(z, abs=2e-3)
        rot = data.xmat[model.body(body).id].reshape(3, 3)
        foot_pitch = math.atan2(-rot[2, 0], rot[0, 0])
        assert foot_pitch == pytest.approx(0.0, abs=1e-3)


@needs_model
def test_playback_runs_and_reports():
    from biped.gait_playback import run

    p = GaitParams(step_height_m=0.0)
    fixed = run(p, 0.0, fixed_base=True, settle_sec=0.2, ramp_sec=0.2, walk_sec=0.5)
    assert fixed.condition == "fixed" and not fixed.fell
    assert fixed.forward_m == 0.0
    assert set(fixed.torque_rms_nm) == set(LEG_JOINT_NAMES)
    free = run(p, 0.0, fixed_base=False, settle_sec=0.2, ramp_sec=0.2, walk_sec=0.5)
    assert free.condition == "free"
    # 足踏みしない立ち姿勢は 0.5 秒では倒れない。
    assert not free.fell and free.walked_sec == pytest.approx(0.5)
    assert free.worst_peak_ratio < 1.0


@needs_model
def test_damping_override_and_motor_torque():
    from biped.gait_playback import K_EMF_BAM_M6, build_model, run

    assert K_EMF_BAM_M6 == pytest.approx(0.5907, abs=1e-3)
    model = build_model(True, damping=0.5)
    dofs = [model.joint(n).dofadr[0] for n in LEG_JOINT_NAMES]
    assert np.allclose(model.dof_damping[dofs], 0.5)
    with pytest.raises(ValueError):
        build_model(True, damping=-1.0)
    p = GaitParams(period_sec=1.0, step_height_m=0.01)
    kw = {"settle_sec": 0.2, "ramp_sec": 0.2, "walk_sec": 1.0}
    r = run(p, 0.1, fixed_base=True, damping=0.619, **kw)
    assert r.damping == pytest.approx(0.619)
    # 関節が動くと、電流相当は出力より小さい（逆起電力の分）。
    assert r.motor_worst_rms_ratio < r.worst_rms_ratio
    # k_emf = 0 なら両者は一致する。
    r0 = run(p, 0.1, fixed_base=True, k_emf=0.0, **kw)
    assert r0.motor_worst_rms_ratio == pytest.approx(r0.worst_rms_ratio)
    assert r0.motor_worst_peak_ratio == pytest.approx(r0.worst_peak_ratio)
