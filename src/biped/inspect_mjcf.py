"""流用元 MJCF の関節・質量・アクチュエータ設定を一覧化する（Issue #14）。

使い方:
    git submodule update --init third_party/open_duck_mini
    uv run python -m biped.inspect_mjcf [--model PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import mujoco

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = (
    ROOT
    / "third_party/open_duck_mini/mini_bdx/robots/open_duck_mini_v2"
    / "scene_position.xml"
)
KGCM_TO_NM = 0.0980665

# 流用元 MJCF の body 名による質量の区分（2026-12-04 に robot.xml を目視で分類）。
MASS_GROUPS = {
    "trunk": ["trunk_assembly"],
    "left_leg": [
        "hip_roll_assembly",
        "left_roll_to_pitch_assembly",
        "knee_and_ankle_assembly",
        "knee_and_ankle_assembly_2",
        "foot_assembly",
    ],
    "right_leg": [
        "hip_roll_assembly_2",
        "right_roll_to_pitch_assembly",
        "knee_and_ankle_assembly_3",
        "knee_and_ankle_assembly_4",
        "foot_assembly_2",
    ],
    "head_neck_antenna": [
        "neck_pitch_assembly",
        "head_pitch_to_yaw",
        "neck_yaw_assembly",
        "head_assembly",
        "left_antenna_holder",
        "right_antenna_holder",
    ],
}


def _name(model: mujoco.MjModel, kind: mujoco.mjtObj, idx: int) -> str:
    return mujoco.mj_id2name(model, kind, idx) or f"#{idx}"


def inspect_model(path: Path) -> dict:
    """関節・アクチュエータ・質量を辞書にまとめる。"""
    model = mujoco.MjModel.from_xml_path(str(path))
    actuator_of = {
        int(model.actuator_trnid[a][0]): a for a in range(len(model.actuator_trnid))
    }
    joints = []
    for j in range(model.njnt):
        if model.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
            continue
        dof = int(model.jnt_dofadr[j])
        row = {
            "name": _name(model, mujoco.mjtObj.mjOBJ_JOINT, j),
            "body": _name(model, mujoco.mjtObj.mjOBJ_BODY, int(model.jnt_bodyid[j])),
            "range_deg": [round(math.degrees(v), 1) for v in model.jnt_range[j]],
            "limited": bool(model.jnt_limited[j]),
            "damping": float(model.dof_damping[dof]),
            "frictionloss": float(model.dof_frictionloss[dof]),
            "armature": float(model.dof_armature[dof]),
        }
        a = actuator_of.get(j)
        if a is not None:
            row["actuator"] = {
                "type": "position" if model.actuator_biasprm[a][1] != 0 else "other",
                "kp": float(model.actuator_gainprm[a][0]),
                "forcerange_nm": [float(v) for v in model.actuator_forcerange[a]]
                if model.actuator_forcelimited[a]
                else None,
            }
        joints.append(row)

    body_masses = {}
    for b in range(1, model.nbody):
        body_masses[_name(model, mujoco.mjtObj.mjOBJ_BODY, b)] = float(
            model.body_mass[b]
        )
    return {
        "model": str(path.relative_to(ROOT))
        if path.is_relative_to(ROOT)
        else str(path),
        "nq": int(model.nq),
        "nv": int(model.nv),
        "nu": int(model.nu),
        "timestep": float(model.opt.timestep),
        "total_mass_kg": float(model.body_mass.sum()),
        "joints": joints,
        "body_masses": body_masses,
        "group_masses_kg": {
            group: sum(body_masses.get(b, 0.0) for b in bodies)
            for group, bodies in MASS_GROUPS.items()
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.model.exists():
        print(
            f"model not found: {args.model} (init the submodule first)", file=sys.stderr
        )
        return 1
    info = inspect_model(args.model)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    print(
        f"{info['model']}: nq={info['nq']} nu={info['nu']} "
        f"mass={info['total_mass_kg']:.3f}kg dt={info['timestep']}"
    )
    for j in info["joints"]:
        act = j.get("actuator")
        print(
            j["name"],
            j["range_deg"],
            j["damping"],
            j["frictionloss"],
            j["armature"],
            act,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
