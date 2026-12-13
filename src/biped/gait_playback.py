"""参照歩容の開ループ再生（Issue #71、ADR-0017）。学習は使わない。

biped.gait の q_ref を自機モデル（力の上限 ±1.912 N·m、ADR-0016）の位置アクチュエータへ
50Hz で与え、次を測る。

- 胴体固定（fixed）：胴体を空中に固定し、関節の追従誤差とトルク（脚の慣性・重力のみ）。
- 自由（free）：床の上で歩かせ、追従誤差、トルク、立っていられた時間、前進距離、横ずれ、向き。

最初に参照の初期姿勢で静止させ（settle_sec）、続いて歩容の振幅を 0 から 1 へ上げる
（ramp_sec）。測定は walk_sec の区間だけで行う。トルクのゲート基準は biped.torque
（RMS ≦ ストールの 1/3、ピーク ≦ 70%）と同じ。

トルクは 2 通りで測る（#74）。

- `actuator_force`：位置アクチュエータの出力。#41 のゲートと同じ量。
- 電流相当 `actuator_force − K_EMF·ω`：BAM の `to_mujoco` は damping に逆起電力 kt²/R を
  含めるため、出力は電圧に相当し、モータの電流（発熱）に比例するのはこの差である【推定】。
  K_EMF は BAM m6 の同定値から計算した 0.591（docs/research/2026-12-actuator-forcerange.md）。

`--damping` は感度を見るための実験用の上書きで、モデルの既定（ADR-0016）は変えない。

使い方:
    uv run python -m biped.gait_playback                       # 既定の 1 条件
    uv run python -m biped.gait_playback --sweep --out <file>  # 条件の掃引
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from dataclasses import asdict, dataclass, replace

import mujoco
import numpy as np

from biped.gait import JOINT_ORDER, GaitParams, reference_joints
from biped.model import LEG_JOINT_NAMES, build_spec
from biped.torque import PEAK_LIMIT_NM, RMS_LIMIT_NM, STALL_TORQUE_NM

CONTROL_DT = 0.02
MIN_BASE_HEIGHT = 0.10  # BipedWalkEnv と同じ終了条件
MIN_UPRIGHT = 0.5
FIXED_BASE_LIFT_M = 0.1
# BAM m6（feetech_sts3215_7_4V）の kt²/R [N·m·s/rad]：1.2753202369175398² / 2.753421214375944。
K_EMF_BAM_M6 = 1.2753202369175398**2 / 2.753421214375944


def build_model(fixed_base: bool, damping: float | None = None) -> mujoco.MjModel:
    """再生用のモデル。damping を与えると脚 10 関節の damping を上書きする（実験用）。"""
    spec = build_spec()
    if fixed_base:
        base = spec.body("base")
        for joint in list(base.joints):
            if joint.type == mujoco.mjtJoint.mjJNT_FREE:
                spec.delete(joint)
        base.pos[2] += FIXED_BASE_LIFT_M
    model = spec.compile()
    if damping is not None:
        if not math.isfinite(damping) or damping < 0:
            raise ValueError("damping must be finite and >= 0")
        for name in LEG_JOINT_NAMES:
            model.dof_damping[model.joint(name).dofadr[0]] = damping
    return model


@dataclass
class PlaybackResult:
    condition: str
    params: dict
    vx: float
    walked_sec: float
    fell: bool
    forward_m: float
    lateral_m: float
    yaw_deg: float
    tracking_rms_rad: dict
    tracking_max_rad: dict
    torque_rms_nm: dict
    torque_peak_nm: dict
    rms_ok_all: bool
    peak_ok_all: bool
    worst_rms_ratio: float
    worst_peak_ratio: float
    ref_speed_max_rad_s: float
    damping: float
    motor_rms_nm: dict
    motor_peak_nm: dict
    motor_rms_ok_all: bool
    motor_peak_ok_all: bool
    motor_worst_rms_ratio: float
    motor_worst_peak_ratio: float


def _yaw(quat: np.ndarray) -> float:
    w, x, y, z = quat
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def _upright(quat: np.ndarray) -> float:
    _, x, y, _ = quat
    return 1 - 2 * (x * x + y * y)  # 胴体 z 軸の鉛直成分


def run(
    params: GaitParams,
    vx: float,
    fixed_base: bool,
    settle_sec: float = 1.0,
    ramp_sec: float = 1.0,
    walk_sec: float = 10.0,
    damping: float | None = None,
    k_emf: float = K_EMF_BAM_M6,
) -> PlaybackResult:
    params.validate()
    model = build_model(fixed_base, damping)
    data = mujoco.MjData(model)
    substeps = round(CONTROL_DT / model.opt.timestep)
    qadr = np.array([model.joint(n).qposadr[0] for n in LEG_JOINT_NAMES])
    vadr = np.array([model.joint(n).dofadr[0] for n in LEG_JOINT_NAMES])

    q0 = reference_joints(0.0, 0.0, replace(params, step_height_m=0.0, sway_rad=0.0))
    data.qpos[qadr] = q0
    data.ctrl[:] = q0
    if not fixed_base:
        # 膝を曲げた分だけ胴体を下げ、少し上から置く。
        data.qpos[2] = 0.195 - (0.1573 - params.leg_height_m) + 0.003
    mujoco.mj_forward(model, data)

    n_settle = round(settle_sec / CONTROL_DT)
    n_ramp = round(ramp_sec / CONTROL_DT)
    n_walk = round(walk_sec / CONTROL_DT)
    err_sq = np.zeros(10)
    err_max = np.zeros(10)
    tq_sq = np.zeros(10)
    tq_peak = np.zeros(10)
    mt_sq = np.zeros(10)
    mt_peak = np.zeros(10)
    n_meas = 0
    n_phys = 0
    phase = 0.0
    fell = False
    start_xy = None
    walked = 0
    prev_target = None
    ref_speed_max = 0.0
    for k in range(n_settle + n_ramp + n_walk):
        walking = k >= n_settle
        gain = min(1.0, (k - n_settle) / max(n_ramp, 1)) if walking else 0.0
        p = replace(
            params,
            step_height_m=params.step_height_m * gain,
            sway_rad=params.sway_rad * gain,
        )
        target = reference_joints(phase, vx * gain, p)
        data.ctrl[:] = target
        if prev_target is not None:
            speed = np.abs(target - prev_target).max() / CONTROL_DT
            ref_speed_max = max(ref_speed_max, float(speed))
        prev_target = target
        measuring = k >= n_settle + n_ramp
        if measuring and start_xy is None:
            start_xy = data.qpos[:2].copy()
            start_yaw = 0.0 if fixed_base else _yaw(data.qpos[3:7])
        for _ in range(substeps):
            mujoco.mj_step(model, data)
            if measuring:
                f = data.actuator_force
                tq_sq += f * f
                tq_peak = np.maximum(tq_peak, np.abs(f))
                mt = f - k_emf * data.qvel[vadr]
                mt_sq += mt * mt
                mt_peak = np.maximum(mt_peak, np.abs(mt))
                n_phys += 1
        if walking:
            phase = (phase + CONTROL_DT / params.period_sec) % 1.0
        if measuring:
            e = np.abs(data.qpos[qadr] - target)
            err_sq += e * e
            err_max = np.maximum(err_max, e)
            n_meas += 1
            walked += 1
        if not fixed_base and (
            data.qpos[2] < MIN_BASE_HEIGHT or _upright(data.qpos[3:7]) < MIN_UPRIGHT
        ):
            fell = True
            break
        if not np.all(np.isfinite(data.qpos)):
            fell = True
            break

    def per_joint(values: np.ndarray) -> dict:
        return {n: float(v) for n, v in zip(LEG_JOINT_NAMES, values, strict=True)}

    tq_rms = np.sqrt(tq_sq / max(n_phys, 1))
    mt_rms = np.sqrt(mt_sq / max(n_phys, 1))
    trk_rms = np.sqrt(err_sq / max(n_meas, 1))
    if fixed_base or start_xy is None:
        fwd = lat = yaw = 0.0
    else:
        fwd = float(data.qpos[0] - start_xy[0])
        lat = float(data.qpos[1] - start_xy[1])
        yaw = math.degrees(_yaw(data.qpos[3:7]) - start_yaw)
    return PlaybackResult(
        condition="fixed" if fixed_base else "free",
        params=asdict(params),
        vx=vx,
        walked_sec=walked * CONTROL_DT,
        fell=fell,
        forward_m=fwd,
        lateral_m=lat,
        yaw_deg=yaw,
        tracking_rms_rad=per_joint(trk_rms),
        tracking_max_rad=per_joint(err_max),
        torque_rms_nm=per_joint(tq_rms),
        torque_peak_nm=per_joint(tq_peak),
        rms_ok_all=bool(np.all(tq_rms <= RMS_LIMIT_NM)),
        peak_ok_all=bool(np.all(tq_peak <= PEAK_LIMIT_NM)),
        worst_rms_ratio=float(tq_rms.max() / STALL_TORQUE_NM),
        worst_peak_ratio=float(tq_peak.max() / STALL_TORQUE_NM),
        ref_speed_max_rad_s=ref_speed_max,
        damping=float(model.dof_damping[vadr[0]]),
        motor_rms_nm=per_joint(mt_rms),
        motor_peak_nm=per_joint(mt_peak),
        motor_rms_ok_all=bool(np.all(mt_rms <= RMS_LIMIT_NM)),
        motor_peak_ok_all=bool(np.all(mt_peak <= PEAK_LIMIT_NM)),
        motor_worst_rms_ratio=float(mt_rms.max() / STALL_TORQUE_NM),
        motor_worst_peak_ratio=float(mt_peak.max() / STALL_TORQUE_NM),
    )


def sweep_grid() -> list[tuple[GaitParams, float]]:
    """掃引する条件（歩容の候補）。値は暫定の探索範囲。速度指令は 0.1 m/s（F04 相当）。"""
    grid = []
    for period, height, swing, step, sway, x_off in itertools.product(
        (0.6, 0.8, 1.0),
        (0.135, 0.145),
        (0.3, 0.5),
        (0.01, 0.02),
        (-0.15, 0.0, 0.15),
        (-0.01, 0.0, 0.01),
    ):
        params = GaitParams(
            period_sec=period,
            leg_height_m=height,
            step_height_m=step,
            swing_ratio=swing,
            foot_x_offset_m=x_off,
            sway_rad=sway,
        )
        grid.append((params, 0.1))
    return grid


def summary_line(r: PlaybackResult) -> str:
    p = r.params
    return (
        f"{r.condition:5s} T={p['period_sec']:.2f} h={p['leg_height_m']:.3f} "
        f"lift={p['step_height_m']:.3f} sw={p['swing_ratio']:.1f} "
        f"xo={p['foot_x_offset_m']:+.2f} sway={p['sway_rad']:+.2f} vx={r.vx:.2f} | "
        f"walked {r.walked_sec:5.2f}s fell={r.fell!s:5s} fwd {r.forward_m:+.2f}m "
        f"lat {r.lateral_m:+.2f}m yaw {r.yaw_deg:+6.1f}° | "
        f"ref speed {r.ref_speed_max_rad_s:.2f}rad/s "
        f"trk max {max(r.tracking_max_rad.values()):.3f}rad | "
        f"RMS {r.worst_rms_ratio:.0%} peak {r.worst_peak_ratio:.0%} of stall "
        f"(motor {r.motor_worst_rms_ratio:.0%}/{r.motor_worst_peak_ratio:.0%}, "
        f"damping {r.damping:g})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--period", type=float, default=GaitParams.period_sec)
    parser.add_argument("--leg-height", type=float, default=GaitParams.leg_height_m)
    parser.add_argument("--step-height", type=float, default=GaitParams.step_height_m)
    parser.add_argument("--sway", type=float, default=GaitParams.sway_rad)
    parser.add_argument("--swing-ratio", type=float, default=GaitParams.swing_ratio)
    parser.add_argument("--foot-x", type=float, default=GaitParams.foot_x_offset_m)
    parser.add_argument("--vx", type=float, default=0.1)
    parser.add_argument("--walk-sec", type=float, default=10.0)
    parser.add_argument("--sweep", action="store_true", help="条件を掃引する")
    parser.add_argument("--out", help="結果の JSON の保存先")
    parser.add_argument(
        "--damping",
        type=float,
        help="脚の damping の上書き（実験用。既定はモデルのまま）",
    )
    args = parser.parse_args(argv)

    if args.sweep:
        cases = sweep_grid()
    else:
        cases = [
            (
                GaitParams(
                    period_sec=args.period,
                    leg_height_m=args.leg_height,
                    step_height_m=args.step_height,
                    sway_rad=args.sway,
                    swing_ratio=args.swing_ratio,
                    foot_x_offset_m=args.foot_x,
                ),
                args.vx,
            )
        ]
    results = []
    for params, vx in cases:
        for fixed in (True, False):
            r = run(params, vx, fixed, walk_sec=args.walk_sec, damping=args.damping)
            results.append(r)
            print(summary_line(r), flush=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "joint_order": list(JOINT_ORDER),
                    "results": [asdict(r) for r in results],
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
