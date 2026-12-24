"""自機 MJCF（10自由度・頭部固定）を流用元から生成する（Issue #39、ADR-0005・0010）。

流用元の `third_party/open_duck_mini` は編集しない（Apache-2.0、reuse-register R01。
NOTICE は無い）。読み込んだモデルに対し、次の変更だけをメモリ上で行う
（差分は docs/research/2026-12-biped-mjcf-diff.md）。

- 頭部系（首・頭 4 関節、アンテナ 2 関節）の関節とアクチュエータを除く。
  body は親に固定され、質量・慣性・形状はそのまま残る（同等質量のダミー）。
  正面に Waveshare 1.54 インチを描画する。質量の再配分は指定時のみ。
  この質量は流用元スライサの推定であり、自機の実測質量ではない。
- 脚 10 関節の可動域を `configs/joint_limits.yaml`（正本、値は暫定）で上書きする。
  位置指令の ctrlrange は流用元の inheritrange により可動域に従う。
- 胴体 `base` に自由関節を付ける（流用元は固定）。
- 脚 10 関節のアクチュエータの力の上限を、7.4V 版のカタログストール
  ±1.912 N·m にする（ADR-0016。流用元の ±5.2 N·m は根拠未確認でストールの 2.7 倍）。
- 脚 10 関節の damping を BAM m6 の同定値 0.619 にする（ADR-0018。流用元は 1.0。
  T08 で実サーボを測るまで暫定）。

その他のサーボ定数（kp、frictionloss、armature）は上書きしない。
ADR-0009 の STS3215 7.4V 版は、流用元が同定した版と同じだからである。

使い方:
    git submodule update --init third_party/open_duck_mini
    uv run python -m biped.model
"""

from __future__ import annotations

import math
from pathlib import Path

import mujoco
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM_SCENE = (
    ROOT
    / "third_party/open_duck_mini/mini_bdx/robots/open_duck_mini_v2"
    / "scene_position.xml"
)
JOINT_LIMITS_PATH = ROOT / "configs/joint_limits.yaml"

LEG_JOINTS = ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")
LEG_JOINT_NAMES = tuple(f"{side}_{j}" for side in ("left", "right") for j in LEG_JOINTS)
# 固定して質量だけ残す関節（頭部は搭載しない：ADR-0005）。
FIXED_JOINT_NAMES = (
    "neck_pitch",
    "head_pitch",
    "head_yaw",
    "head_roll",
    "left_antenna",
    "right_antenna",
)
# 流用元 robot.xml の position 既定（BAM の feetech_sts3215_7_4V を MuJoCo 単位へ
# 変換した値、という docs/sim2real.md の記述）。自機では未同定のため上書きしない。
# 力の上限はカタログの 7.4V ストール（19.5 kg·cm）より大きい。根拠は未確認。
UPSTREAM_SERVO_KP = 9.5
UPSTREAM_SERVO_FORCERANGE_NM = (-5.2, 5.2)
UPSTREAM_SERVO_DAMPING = 1.0
UPSTREAM_SERVO_FRICTIONLOSS = 0.01
UPSTREAM_SERVO_ARMATURE = 0.01
# 自機モデルの力の上限（ADR-0016）：7.4V 版のストール 19.5 kg·cm。
# ゲートの閾値（ADR-0009）でも連続定格でもない。
KGCM_TO_NM = 0.0980665
SERVO_STALL_NM = 19.5 * KGCM_TO_NM
SERVO_FORCERANGE_NM = (-SERVO_STALL_NM, SERVO_STALL_NM)
# BAM m6（feetech_sts3215_7_4V）の逆起電力の係数 kt²/R [N·m·s/rad]
# = 1.2753202369175398² / 2.753421214375944 ≒ 0.591（ADR-0018）。
K_EMF_BAM_M6 = 1.2753202369175398**2 / 2.753421214375944
# 自機モデルの damping（ADR-0018）：BAM m6 の to_mujoco の値
# friction_viscous + kt²/R ≒ 0.619（docs/research/2026-12-actuator-forcerange.md）。
SERVO_DAMPING = 0.619


def _require_finite(name: str, key: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name}.{key} must be a number, got {type(value).__name__}")
    if not math.isfinite(value):
        raise ValueError(f"{name}.{key} is not finite: {value}")


def load_joint_limits(path: Path = JOINT_LIMITS_PATH) -> dict[str, dict]:
    """configs/joint_limits.yaml の関節別の設定を返す。

    min・max と、null でない max_rate は有限の数であること。max_rate: null は
    「制限なし」ではない。変化率の上限が未確定であることを表し、この関数は
    変化率をモデルへ書かない。status が provisional の間、値は実機の指令制限
    にもサーボの角度制限にも使わない。
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("joints"), dict):
        raise TypeError("joint limits must be a mapping with a joints mapping")
    joints: dict[str, dict] = data["joints"]
    missing = sorted(set(LEG_JOINT_NAMES) - set(joints))
    unknown = sorted(set(joints) - set(LEG_JOINT_NAMES))
    if missing or unknown:
        raise ValueError(
            "joint limits must name exactly the 10 leg joints: "
            f"missing={missing} unknown={unknown}"
        )
    for name, limits in joints.items():
        if not isinstance(limits, dict):
            raise TypeError(f"{name} must be a mapping")
        _require_finite(name, "min", limits.get("min"))
        _require_finite(name, "max", limits.get("max"))
        if limits["min"] >= limits["max"]:
            raise ValueError(f"{name}: min must be < max")
        if "max_rate" not in limits:
            raise ValueError(f"{name}: max_rate is required (use null if unknown)")
        rate = limits["max_rate"]
        if rate is not None:
            _require_finite(name, "max_rate", rate)
            if rate <= 0:
                raise ValueError(f"{name}: max_rate must be positive")
    return joints


def _apply_joint_limits(spec: mujoco.MjSpec, limits: dict[str, dict]) -> None:
    """可動域の正本を脚関節へ書く。ctrlrange は inheritrange が追従する。"""
    for name in LEG_JOINT_NAMES:
        spec.joint(name).range[:] = [limits[name]["min"], limits[name]["max"]]


def _apply_servo_forcerange(spec: mujoco.MjSpec) -> None:
    """脚のアクチュエータの力の上限をストールにする（ADR-0016）。"""
    for name in LEG_JOINT_NAMES:
        actuator = spec.actuator(name)
        actuator.forcelimited = mujoco.mjtLimited.mjLIMITED_TRUE
        actuator.forcerange[:] = SERVO_FORCERANGE_NM


def _apply_servo_damping(spec: mujoco.MjSpec) -> None:
    """脚の関節の damping を BAM m6 の値にする（ADR-0018）。"""
    for name in LEG_JOINT_NAMES:
        # damping は [線形, 多項式の項…] の配列。線形の係数だけを書き換える。
        spec.joint(name).damping[0] = SERVO_DAMPING


def motor_torque(actuator_force: np.ndarray, qvel: np.ndarray) -> np.ndarray:
    """電流相当のトルク ``actuator_force − K_EMF·ω`` [N·m]（ADR-0018）。

    BAM の ``to_mujoco`` は position アクチュエータの出力を「電圧 × kt/R」とし、
    逆起電力 kt²/R を damping に含める。モータの電流（発熱）に相当するのは出力から
    逆起電力の分を引いたもの、と解釈する【推定。T08 で確認】。
    """
    return actuator_force - K_EMF_BAM_M6 * qvel


def _add_display(spec: mujoco.MjSpec, display_mass_g: float) -> None:
    """固定ダミーの一部を基板位置に移す感度試験。0 g は描画のみ。"""
    head = spec.body("head_assembly")
    _require_finite("waveshare", "display_mass_g", display_mass_g)
    mass = display_mass_g / 1000
    if not 0 <= mass < head.mass:
        raise ValueError(
            "display_mass_g must be nonnegative and below head_assembly mass"
        )
    # 残るダミーは同じ形状・重心で密度だけを下げる。首とアンテナは変えない。
    head.inertia[:] *= 1 - mass / head.mass
    head.mass -= mass

    # head マーカー基準で +X が前。筐体前端 x=95 mm に厚さ仮定 6 mm の基板を配置。
    panel = spec.body("head").add_body(name="waveshare_154", pos=[0.098, 0, -0.032])

    def box(name, pos_mm, size_mm, color, mass_kg=0.0):
        panel.add_geom(
            name=name,
            type=mujoco.mjtGeom.mjGEOM_BOX,
            pos=np.array(pos_mm) / 1000,
            size=np.array(size_mm) / 2000,
            rgba=[*color, 1],
            mass=mass_kg,
            contype=0,
            conaffinity=0,
        )

    # 質量と慣性は一様な直方体に集約する。表示面とアイコンは描画専用。
    box("waveshare_board", [0, 0, 0], [6, 50, 35], [0.06, 0.11, 0.17], mass)
    box("waveshare_lcd", [3.25, 0, 0], [0.5, 27.72, 27.72], [0.015, 0.025, 0.045])
    cyan = [0.13, 0.95, 1.0]
    for side in (-1, 1):
        box(f"eye_{side}", [3.6, side * 6, 3], [0.2, 3, 6], cyan)
        box(f"smile_{side}", [3.6, side * 4, -4], [0.2, 2, 2], cyan)
    box("smile", [3.6, 0, -6], [0.2, 6, 2], cyan)


def build_spec(
    scene: Path = UPSTREAM_SCENE,
    limits_path: Path = JOINT_LIMITS_PATH,
    *,
    display_mass_g: float = 0.0,
) -> mujoco.MjSpec:
    """流用元から自機の MjSpec を作る。"""
    spec = mujoco.MjSpec.from_file(str(scene))
    for name in FIXED_JOINT_NAMES:
        spec.delete(spec.actuator(name))
        spec.delete(spec.joint(name))
    _apply_joint_limits(spec, load_joint_limits(limits_path))
    _apply_servo_forcerange(spec)
    _apply_servo_damping(spec)
    _add_display(spec, display_mass_g)
    spec.body("base").add_freejoint()
    return spec


def load_model(
    scene: Path = UPSTREAM_SCENE,
    limits_path: Path = JOINT_LIMITS_PATH,
    *,
    display_mass_g: float = 0.0,
) -> mujoco.MjModel:
    return build_spec(scene, limits_path, display_mass_g=display_mass_g).compile()


def main() -> None:
    model = load_model()
    print(
        f"nq={model.nq} nv={model.nv} nu={model.nu} mass={model.body_mass.sum():.4f} kg"
    )


if __name__ == "__main__":
    main()
