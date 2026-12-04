"""自機 MJCF（10自由度・頭部固定）の検証（Issue #39、要件 F03）。"""

import mujoco
import numpy as np
import pytest

from biped.inspect_mjcf import inspect_model
from biped.model import (
    FIXED_JOINT_NAMES,
    LEG_JOINT_NAMES,
    UPSTREAM_SCENE,
    load_joint_limits,
    load_model,
)

pytestmark = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(), reason="third_party/open_duck_mini が未取得"
)


@pytest.fixture(scope="module")
def model():
    return load_model()


def _names(model, kind, count):
    return [mujoco.mj_id2name(model, kind, i) for i in range(count)]


def test_ten_leg_joints_plus_free_base(model):
    joints = _names(model, mujoco.mjtObj.mjOBJ_JOINT, model.njnt)
    assert joints[0] is None  # 胴体の自由関節
    assert tuple(joints[1:]) == LEG_JOINT_NAMES
    assert model.nu == 10
    assert (model.nq, model.nv) == (7 + 10, 6 + 10)
    for name in FIXED_JOINT_NAMES:
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name) == -1
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, name) == -1


def test_actuators_follow_leg_joints(model):
    acts = _names(model, mujoco.mjtObj.mjOBJ_ACTUATOR, model.nu)
    assert tuple(acts) == LEG_JOINT_NAMES
    for i, name in enumerate(acts):
        assert model.actuator_trnid[i, 0] == mujoco.mj_name2id(
            model, mujoco.mjtObj.mjOBJ_JOINT, name
        )


def test_head_mass_is_kept_as_dummy(model):
    # 頭部を固定しても総質量は流用元と同じ（同等質量のダミー。ADR-0005）。
    upstream_total = inspect_model(UPSTREAM_SCENE)["total_mass_kg"]
    assert model.body_mass.sum() == pytest.approx(upstream_total, rel=1e-9)


def test_joint_limits_match_yaml(model):
    limits = load_joint_limits()
    assert set(limits) == set(LEG_JOINT_NAMES)
    for i, name in enumerate(LEG_JOINT_NAMES):
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
        assert model.jnt_limited[jid]
        lo, hi = model.jnt_range[jid]
        assert lo == pytest.approx(limits[name]["min"], abs=1e-6)
        assert hi == pytest.approx(limits[name]["max"], abs=1e-6)
        # 位置指令の上下限も可動域と一致する（inheritrange）。
        clo, chi = model.actuator_ctrlrange[i]
        assert clo == pytest.approx(lo, abs=1e-6)
        assert chi == pytest.approx(hi, abs=1e-6)


def test_feet_collide_with_floor(model):
    data = mujoco.MjData(model)
    for _ in range(500):  # 1 秒（物理周期 2ms）
        mujoco.mj_step(model, data)
    assert np.isfinite(data.qpos).all()
    floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    touching = set()
    for c in data.contact[: data.ncon]:
        if floor in (c.geom1, c.geom2):
            other = c.geom2 if c.geom1 == floor else c.geom1
            touching.add(
                mujoco.mj_id2name(
                    model, mujoco.mjtObj.mjOBJ_BODY, model.geom_bodyid[other]
                )
            )
    assert touching & {"foot_assembly", "foot_assembly_2"}
