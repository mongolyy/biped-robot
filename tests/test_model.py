"""自機 MJCF（10自由度・頭部固定）の検証（Issue #39、要件 F03）。"""

from pathlib import Path

import mujoco
import numpy as np
import pytest
import yaml

from biped.inspect_mjcf import MASS_GROUPS, inspect_model
from biped.model import (
    FIXED_JOINT_NAMES,
    JOINT_LIMITS_PATH,
    K_EMF_BAM_M6,
    LEG_JOINT_NAMES,
    SERVO_DAMPING,
    SERVO_FORCERANGE_NM,
    SERVO_STALL_NM,
    UPSTREAM_SCENE,
    UPSTREAM_SERVO_ARMATURE,
    UPSTREAM_SERVO_DAMPING,
    UPSTREAM_SERVO_FORCERANGE_NM,
    UPSTREAM_SERVO_FRICTIONLOSS,
    UPSTREAM_SERVO_KP,
    load_joint_limits,
    load_model,
    motor_torque,
)

needs_upstream = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(),
    reason="third_party/open_duck_mini が未取得。skip 中は F03 を確認していない",
)


def _names(model, kind, count):
    return [mujoco.mj_id2name(model, kind, i) for i in range(count)]


def _write_limits(tmp_path: Path, mutate) -> Path:
    data = yaml.safe_load(JOINT_LIMITS_PATH.read_text(encoding="utf-8"))
    mutate(data)
    path = tmp_path / "joint_limits.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def test_load_joint_limits_accepts_provisional_file():
    data = yaml.safe_load(JOINT_LIMITS_PATH.read_text(encoding="utf-8"))
    # 機構確定前。approved へ変えるときは、実機の指令制限へ使う判断とセットで直す。
    assert data["status"] == "provisional"
    limits = load_joint_limits()
    assert set(limits) == set(LEG_JOINT_NAMES)
    for name in LEG_JOINT_NAMES:
        assert limits[name]["min"] < limits[name]["max"]
        # 変化率は未確定。null は制限なしでも 0 でもない。
        assert limits[name]["max_rate"] is None


def test_load_joint_limits_rejects_non_finite_min(tmp_path):
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["left_knee"].__setitem__("min", float("nan")),
    )
    with pytest.raises(ValueError, match="left_knee.min"):
        load_joint_limits(path)


def test_load_joint_limits_rejects_non_finite_max_rate(tmp_path):
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["left_ankle"].__setitem__("max_rate", float("inf")),
    )
    with pytest.raises(ValueError, match="left_ankle.max_rate"):
        load_joint_limits(path)


def test_load_joint_limits_rejects_non_numeric(tmp_path):
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["right_knee"].__setitem__("max", "wide"),
    )
    with pytest.raises(TypeError, match="right_knee.max"):
        load_joint_limits(path)


def test_load_joint_limits_rejects_bool(tmp_path):
    # YAML 1.1 の yes/no は bool になる。可動域の数として受け取らない。
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["left_hip_yaw"].__setitem__("min", True),
    )
    with pytest.raises(TypeError, match="left_hip_yaw.min"):
        load_joint_limits(path)


def test_load_joint_limits_rejects_inverted_range(tmp_path):
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["left_hip_roll"].__setitem__("min", 1.0),
    )
    with pytest.raises(ValueError, match="left_hip_roll"):
        load_joint_limits(path)


def test_load_joint_limits_rejects_equal_range(tmp_path):
    def mutate(data):
        knee = data["joints"]["left_knee"]
        knee["min"] = knee["max"]

    path = _write_limits(tmp_path, mutate)
    with pytest.raises(ValueError, match="left_knee"):
        load_joint_limits(path)


def test_load_joint_limits_rejects_zero_max_rate(tmp_path):
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["left_ankle"].__setitem__("max_rate", 0),
    )
    with pytest.raises(ValueError, match="left_ankle: max_rate must be positive"):
        load_joint_limits(path)


def test_load_joint_limits_accepts_positive_max_rate(tmp_path):
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["right_hip_yaw"].__setitem__("max_rate", 1.5),
    )
    limits = load_joint_limits(path)
    assert limits["right_hip_yaw"]["max_rate"] == pytest.approx(1.5)


def test_load_joint_limits_rejects_unknown_joint(tmp_path):
    def mutate(data):
        data["joints"]["head_yaw"] = {"min": -1.0, "max": 1.0, "max_rate": None}

    path = _write_limits(tmp_path, mutate)
    with pytest.raises(ValueError, match="head_yaw"):
        load_joint_limits(path)


@pytest.fixture(scope="module")
def model():
    return load_model()


@pytest.fixture(scope="module")
def upstream():
    return mujoco.MjModel.from_xml_path(str(UPSTREAM_SCENE))


@needs_upstream
def test_ten_leg_joints_plus_free_base(model):
    joints = _names(model, mujoco.mjtObj.mjOBJ_JOINT, model.njnt)
    assert joints[0] is None  # 胴体の自由関節
    assert tuple(joints[1:]) == LEG_JOINT_NAMES
    assert model.nu == 10
    assert (model.nq, model.nv) == (7 + 10, 6 + 10)
    for name in FIXED_JOINT_NAMES:
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name) == -1
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, name) == -1


@needs_upstream
def test_actuators_follow_leg_joints(model):
    acts = _names(model, mujoco.mjtObj.mjOBJ_ACTUATOR, model.nu)
    assert tuple(acts) == LEG_JOINT_NAMES
    for i, name in enumerate(acts):
        assert model.actuator_trnid[i, 0] == mujoco.mj_name2id(
            model, mujoco.mjtObj.mjOBJ_JOINT, name
        )


@needs_upstream
def test_head_mass_is_kept_as_dummy(model):
    # 頭部を固定しても総質量は流用元と同じ（同等質量のダミー。ADR-0005）。
    # 数値は流用元スライサの推定であり、自機部品の実測質量ではない。
    upstream_total = inspect_model(UPSTREAM_SCENE)["total_mass_kg"]
    assert model.body_mass.sum() == pytest.approx(upstream_total, rel=1e-9)


@needs_upstream
def test_head_bodies_keep_upstream_mass_and_inertia(model, upstream):
    for name in MASS_GROUPS["head_neck_antenna"]:
        bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, name)
        uid = mujoco.mj_name2id(upstream, mujoco.mjtObj.mjOBJ_BODY, name)
        assert bid >= 0
        assert model.body_mass[bid] == pytest.approx(upstream.body_mass[uid])
        assert model.body_inertia[bid] == pytest.approx(upstream.body_inertia[uid])


@needs_upstream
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


@needs_upstream
def test_yaml_range_overrides_upstream(tmp_path):
    # 正本を変えると、流用元の range ではなく書き込んだ値がコンパイル結果になる。
    path = _write_limits(
        tmp_path,
        lambda data: data["joints"]["left_knee"].__setitem__("max", 0.4),
    )
    overridden = load_model(limits_path=path)
    jid = mujoco.mj_name2id(overridden, mujoco.mjtObj.mjOBJ_JOINT, "left_knee")
    aid = mujoco.mj_name2id(overridden, mujoco.mjtObj.mjOBJ_ACTUATOR, "left_knee")
    assert overridden.jnt_range[jid][1] == pytest.approx(0.4)
    assert overridden.actuator_ctrlrange[aid][1] == pytest.approx(0.4)


@needs_upstream
def test_servo_constants_stay_on_upstream_7_4v_identification(model):
    """脚のサーボ定数は流用元の 7.4V 同定値のまま（ADR-0009）。

    力の上限（ADR-0016）と damping（ADR-0018）は例外で、別のテストで確かめる。

    このテストは同定値を保持していることの確認であり、実機トルクの合格ではない。
    """
    for i, name in enumerate(LEG_JOINT_NAMES):
        assert model.actuator_gainprm[i][0] == pytest.approx(UPSTREAM_SERVO_KP)
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
        dof = int(model.jnt_dofadr[jid])
        assert model.dof_frictionloss[dof] == pytest.approx(UPSTREAM_SERVO_FRICTIONLOSS)
        assert model.dof_armature[dof] == pytest.approx(UPSTREAM_SERVO_ARMATURE)


@needs_upstream
def test_servo_forcerange_is_7_4v_stall(model, upstream):
    """脚の力の上限は 7.4V 版ストール 19.5 kg·cm（ADR-0016）。流用元は ±5.2 のまま。"""
    assert SERVO_STALL_NM == pytest.approx(1.912, abs=5e-4)
    for name in LEG_JOINT_NAMES:
        aid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, name)
        uid = mujoco.mj_name2id(upstream, mujoco.mjtObj.mjOBJ_ACTUATOR, name)
        assert model.actuator_forcelimited[aid]
        assert model.actuator_forcerange[aid] == pytest.approx(SERVO_FORCERANGE_NM)
        assert upstream.actuator_forcerange[uid] == pytest.approx(
            UPSTREAM_SERVO_FORCERANGE_NM
        )


@needs_upstream
def test_servo_damping_is_bam_m6(model, upstream):
    """脚の damping は BAM m6 の 0.619（ADR-0018）。流用元は 1.0 のまま。"""
    assert K_EMF_BAM_M6 == pytest.approx(0.5907, abs=1e-3)
    # damping = 粘性摩擦 + kt²/R。粘性摩擦の分（BAM m6 で約 0.028）は正であること。
    assert 0.0 < SERVO_DAMPING - K_EMF_BAM_M6 < 0.05
    for name in LEG_JOINT_NAMES:
        dof = int(model.jnt_dofadr[model.joint(name).id])
        assert model.dof_damping[dof] == pytest.approx(SERVO_DAMPING)
        assert not np.any(model.dof_dampingpoly[dof])
        udof = int(upstream.jnt_dofadr[upstream.joint(name).id])
        assert upstream.dof_damping[udof] == pytest.approx(UPSTREAM_SERVO_DAMPING)


def test_motor_torque_subtracts_back_emf():
    """電流相当のトルクは出力から K_EMF·ω を引いたもの。静止では出力と同じ。"""
    force = np.array([1.0, -1.0, 0.5])
    assert motor_torque(force, np.zeros(3)) == pytest.approx(force)
    qvel = np.array([1.0, -2.0, 0.0])
    expected = force - K_EMF_BAM_M6 * qvel
    assert motor_torque(force, qvel) == pytest.approx(expected)


@needs_upstream
def test_actuator_force_saturates_at_stall(model):
    """大きな位置誤差でも、アクチュエータの力はストールで頭打ちになる。"""
    data = mujoco.MjData(model)
    mujoco.mj_resetData(model, data)
    data.ctrl[:] = model.actuator_ctrlrange[:, 1]
    mujoco.mj_forward(model, data)
    assert model.nu == len(LEG_JOINT_NAMES)
    forces = np.abs(data.actuator_force)
    assert forces.max() <= SERVO_STALL_NM + 1e-9
    assert forces.max() == pytest.approx(SERVO_STALL_NM)


@needs_upstream
def test_foot_floor_contact_is_defined(model, upstream):
    floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    assert model.geom_type[floor] == mujoco.mjtGeom.mjGEOM_PLANE
    assert int(model.geom_contype[floor]) != 0
    assert int(model.geom_conaffinity[floor]) != 0
    for body in ("foot_assembly", "foot_assembly_2"):
        bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, body)
        uid = mujoco.mj_name2id(upstream, mujoco.mjtObj.mjOBJ_BODY, body)
        geoms = [i for i in range(model.ngeom) if model.geom_bodyid[i] == bid]
        upstream_geoms = [
            i for i in range(upstream.ngeom) if upstream.geom_bodyid[i] == uid
        ]
        assert geoms
        assert len(geoms) == len(upstream_geoms)
        for geom, ug in zip(geoms, upstream_geoms, strict=True):
            assert int(model.geom_contype[geom]) & int(model.geom_conaffinity[floor])
            assert int(model.geom_contype[floor]) & int(model.geom_conaffinity[geom])
            # 摩擦は流用元の定義のまま。自機の足裏で測った値ではない。
            assert model.geom_friction[geom] == pytest.approx(
                upstream.geom_friction[ug]
            )


@needs_upstream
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


@needs_upstream
def test_waveshare_geometry_and_mass_transfer(model):
    shifted = load_model(display_mass_g=15)
    assert model.body("waveshare_154").mass[0] == 0
    panel = shifted.body("waveshare_154")
    assert panel.mass[0] == pytest.approx(0.015)
    assert panel.jntnum[0] == 0
    assert shifted.nu == model.nu == 10
    assert shifted.body_mass.sum() == pytest.approx(model.body_mass.sum())
    before, after = model.body("head_assembly"), shifted.body("head_assembly")
    assert after.mass[0] == pytest.approx(before.mass[0] - 0.015)
    assert after.inertia == pytest.approx(before.inertia * after.mass / before.mass)
    assert np.all(panel.inertia > 0)
    geoms = shifted.geom_bodyid == panel.id
    assert not shifted.geom_contype[geoms].any()
    assert not shifted.geom_conaffinity[geoms].any()
    assert shifted.geom("waveshare_board").size * 2000 == pytest.approx([6, 50, 35])
    lcd = shifted.geom("waveshare_lcd")
    assert lcd.size[1:] * 2000 == pytest.approx([27.72, 27.72])
    data = mujoco.MjData(shifted)
    mujoco.mj_forward(shifted, data)
    assert data.geom_xpos[lcd.id, 0] > data.xpos[panel.id, 0] > data.xipos[after.id, 0]
    assert data.geom_xpos[lcd.id, 1] == pytest.approx(data.body("head").xpos[1])


@needs_upstream
@pytest.mark.parametrize("mass", [-1, float("nan"), float("inf"), 353])
def test_invalid_display_mass(mass):
    with pytest.raises(ValueError, match="display_mass_g"):
        load_model(display_mass_g=mass)
