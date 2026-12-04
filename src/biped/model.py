"""自機 MJCF（10自由度・頭部固定）を流用元から生成する（Issue #39、ADR-0005・0010）。

流用元の `third_party/open_duck_mini` は編集しない。読み込んだモデルに対し、
次の変更だけをメモリ上で行う（差分は docs/research/2026-12-biped-mjcf-diff.md）。

- 頭部系（首・頭 4 関節、アンテナ 2 関節）の関節とアクチュエータを除く。
  body は親に固定され、質量・慣性・形状はそのまま残る（同等質量のダミー）。
- 胴体 `base` に自由関節を付ける（流用元は固定）。

使い方:
    git submodule update --init third_party/open_duck_mini
    uv run python -m biped.model
"""

from __future__ import annotations

from pathlib import Path

import mujoco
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


def build_spec(scene: Path = UPSTREAM_SCENE) -> mujoco.MjSpec:
    """流用元から自機の MjSpec を作る。"""
    spec = mujoco.MjSpec.from_file(str(scene))
    for name in FIXED_JOINT_NAMES:
        spec.delete(spec.actuator(name))
        spec.delete(spec.joint(name))
    spec.body("base").add_freejoint()
    return spec


def load_model(scene: Path = UPSTREAM_SCENE) -> mujoco.MjModel:
    return build_spec(scene).compile()


def load_joint_limits(path: Path = JOINT_LIMITS_PATH) -> dict[str, dict]:
    """configs/joint_limits.yaml の関節別の設定を返す。"""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data["joints"]


def main() -> None:
    model = load_model()
    print(
        f"nq={model.nq} nv={model.nv} nu={model.nu} mass={model.body_mass.sum():.4f} kg"
    )


if __name__ == "__main__":
    main()
