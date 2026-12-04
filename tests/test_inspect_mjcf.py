"""流用元 MJCF の関節構成が ADR-0005 の前提と一致するか確認する（Issue #14）。"""

import math

import pytest

from biped.inspect_mjcf import DEFAULT_MODEL, KGCM_TO_NM, MASS_GROUPS, inspect_model

pytestmark = pytest.mark.skipif(
    not DEFAULT_MODEL.exists(), reason="third_party/open_duck_mini が未取得"
)

LEG_JOINTS = ["hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle"]


@pytest.fixture(scope="module")
def info():
    return inspect_model(DEFAULT_MODEL)


def test_leg_has_five_dof_per_side(info):
    names = {j["name"] for j in info["joints"]}
    for side in ("left", "right"):
        assert {f"{side}_{j}" for j in LEG_JOINTS} <= names
    # 足首ロールは無い（10自由度構成）
    assert not any("ankle_roll" in n for n in names)
    assert len(info["joints"]) == 16  # 脚10 + 首・頭4 + アンテナ2
    assert info["nu"] == 16


def test_every_joint_is_limited_and_actuated(info):
    for j in info["joints"]:
        assert j["limited"], j["name"]
        assert j["actuator"]["type"] == "position", j["name"]


def test_sim_torque_limit_exceeds_sts3215_stall(info):
    # ADR-0009: STS3215(12V) のストール 30 kg·cm ≒ 2.94 N·m。
    stall = 30 * KGCM_TO_NM
    limits = {j["actuator"]["forcerange_nm"][1] for j in info["joints"]}
    assert limits == {5.2}
    assert max(limits) > stall


def test_masses_add_up(info):
    # 質量 1e-9 kg のダミー body（trunk, head, left_foot, right_foot）は区分に含めない
    grouped = sum(info["group_masses_kg"].values())
    assert math.isclose(grouped, info["total_mass_kg"], abs_tol=1e-6)
    assert set(info["group_masses_kg"]) == set(MASS_GROUPS)
