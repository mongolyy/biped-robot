"""参照歩容の生成器（Issue #71、ADR-0017）。

位相と前進速度から、脚 10 関節の参照角 q_ref [rad] を返す純粋関数。MuJoCo に
依存しない（実機ランタイムでも同じ式を評価できるように）。コードは自前で書いたもので、
Open Duck の参照生成器（reuse-register R04）は写していない（ADR-0010）。

方式：足首関節の位置を股関節ピッチ軸に対して決め、矢状面の 2 リンクの解析 IK で
股関節ピッチ・膝・足首を求める。足首は足裏を胴体と平行に保つ。

- 各脚の遊脚期は周期の swing_ratio。左の遊脚期は位相 0.75、右は 0.25 を中心にする。
  swing_ratio = 0.5 のとき、位相 [0, 0.5) は左だけ、[0.5, 1) は右だけが接地する
  （BipedWalkEnv の接地の加点と同じ）。0.5 未満では両足支持の区間ができる。
- 支持脚の足は前から後ろへ等速で動き、遊脚は後ろから前へ滑らかに戻りながら持ち上がる。
- 横の体重移動：足首ロールが無いので、左右の股関節ロールに同じ角を与えて胴体を左右に
  傾ける（sway）。符号と大きさの妥当性は開ループ再生で確かめる【未検証】。

関節の符号（自機 MJCF で確認、2026-12-13）：左の股関節ピッチは正で脚が前、右は正で
脚が後ろ（軸が逆）。膝・足首は左右とも同じ向きで、正で足先が前。

膝は鳥のように後ろへ出す（大腿を後ろへ、膝を正に曲げる）。流用元の立ち姿勢
（biped.play_onnx.INIT_POS：左 股関節 −0.63、膝 +1.37、足首 −0.78 rad）と、股関節ピッチの
可動域（前 30°、後ろ 70°）がこの向きだからである。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# biped.model.LEG_JOINT_NAMES と同じ順（テストで照合する）。
JOINT_ORDER = (
    "left_hip_yaw",
    "left_hip_roll",
    "left_hip_pitch",
    "left_knee",
    "left_ankle",
    "right_hip_yaw",
    "right_hip_roll",
    "right_hip_pitch",
    "right_knee",
    "right_ankle",
)
# 自機 MJCF の関節位置から測った長さ [m]（股関節ピッチ→膝→足首、2026-12-13）。
THIGH_M = 0.0786
SHIN_M = 0.0787
# 左右の股関節ピッチの符号（正の値で脚を前へ振るための係数）。
_HIP_PITCH_SIGN = {"left": 1.0, "right": -1.0}


@dataclass(frozen=True)
class GaitParams:
    period_sec: float = 0.8
    # 股関節ピッチ軸から足首関節までの鉛直距離 [m]。脚を伸ばすと THIGH_M + SHIN_M。
    leg_height_m: float = 0.125
    step_height_m: float = 0.02
    swing_ratio: float = 0.5
    # 足首の前後の中心（股関節ピッチ軸からの前方向の距離）[m]。
    foot_x_offset_m: float = 0.0
    sway_rad: float = 0.0

    def validate(self) -> None:
        for name in ("period_sec", "leg_height_m"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive finite number")
        if not math.isfinite(self.step_height_m) or self.step_height_m < 0:
            raise ValueError("step_height_m must be finite and >= 0")
        for name in ("foot_x_offset_m", "sway_rad"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        if not 0.0 < self.swing_ratio <= 0.5:
            raise ValueError("swing_ratio must be in (0, 0.5]")
        if self.leg_height_m - self.step_height_m <= abs(THIGH_M - SHIN_M):
            raise ValueError("leg_height_m - step_height_m is too small")


def leg_ik(x: float, z: float) -> tuple[float, float, float]:
    """足首の位置（股関節ピッチ軸から前 x・下 z [m]）を出す (股関節, 膝, 足首) [rad]。

    角度は「正で下端が前へ動く」向きの共通の符号で返す（左脚の関節の符号）。
    膝は後ろへ出す（正）。足首は足裏を胴体と平行に保つ。届かない位置は ValueError。
    """
    reach = math.hypot(x, z)
    if not (abs(THIGH_M - SHIN_M) < reach <= THIGH_M + SHIN_M) or z <= 0:
        raise ValueError(f"foot position out of reach: x={x}, z={z}")
    cos_knee = (THIGH_M**2 + SHIN_M**2 - reach**2) / (2 * THIGH_M * SHIN_M)
    bend = math.pi - math.acos(max(-1.0, min(1.0, cos_knee)))
    cos_hip = (THIGH_M**2 + reach**2 - SHIN_M**2) / (2 * THIGH_M * reach)
    hip = math.atan2(x, z) - math.acos(max(-1.0, min(1.0, cos_hip)))
    knee = bend
    ankle = -(hip + knee)
    return hip, knee, ankle


def foot_target(phase: float, vx: float, params: GaitParams) -> tuple[float, float]:
    """左脚の足首の目標（前 x、下 z）。右脚は位相を 0.5 ずらして使う。"""
    s = phase % 1.0
    sw = params.swing_ratio
    # 支持期に足が動く距離 = 速度 × 支持期の長さ。
    stride = vx * params.period_sec * (1.0 - sw)
    swing_start = 0.75 - sw / 2.0
    # 遊脚：後ろから前へ滑らかに、持ち上げて戻す
    if swing_start <= s < swing_start + sw:
        u = (s - swing_start) / sw
        x = stride * (-0.5 + (1 - math.cos(math.pi * u)) / 2)
        lift = params.step_height_m * math.sin(math.pi * u)
    else:  # 支持：前から後ろへ等速
        u = ((s - (swing_start + sw)) % 1.0) / (1.0 - sw)
        x = stride * (0.5 - u)
        lift = 0.0
    return x + params.foot_x_offset_m, params.leg_height_m - lift


def reference_joints(phase: float, vx: float, params: GaitParams) -> np.ndarray:
    """位相 [0, 1)・前進速度 vx [m/s] の参照角 [rad]（JOINT_ORDER の順）。"""
    params.validate()
    if not (math.isfinite(phase) and math.isfinite(vx)):
        raise ValueError("phase and vx must be finite")
    sway = params.sway_rad * math.sin(2.0 * math.pi * phase)
    q = np.zeros(10)
    for i, (side, offset) in enumerate((("left", 0.0), ("right", 0.5))):
        x, z = foot_target(phase + offset, vx, params)
        hip, knee, ankle = leg_ik(x, z)
        base = 5 * i
        q[base + 1] = sway
        q[base + 2] = _HIP_PITCH_SIGN[side] * hip
        q[base + 3] = knee
        q[base + 4] = ankle
    return q
