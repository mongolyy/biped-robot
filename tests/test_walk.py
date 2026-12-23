"""公称モデルでの平地デモの回帰試験。T03 の代用にはしない。"""

import numpy as np
import pytest

from biped.envs.biped_walk import BipedWalkEnv
from biped.model import LEG_JOINT_NAMES, UPSTREAM_SCENE, load_joint_limits
from biped.torque import PEAK_LIMIT_NM, RMS_LIMIT_NM, STALL_TORQUE_NM
from biped.walk import target, walk


def test_targets_within_limits():
    limits = load_joint_limits()
    angles = np.array([target(i * 0.02) for i in range(500)])
    for i, name in enumerate(LEG_JOINT_NAMES):
        assert angles[:, i].min() >= limits[name]["min"]
        assert angles[:, i].max() <= limits[name]["max"]


@pytest.mark.skipif(not UPSTREAM_SCENE.exists(), reason="Open Duck Mini 未取得")
def test_flat_ground_walk():
    with BipedWalkEnv() as env:
        result = walk(env)
    assert not result["fell"]
    assert result["seconds"] == pytest.approx(10.0)
    assert result["forward_m"] >= 1
    assert abs(result["lateral_m"]) < 0.25
    assert result["steps"] >= 25
    assert result["switches"] >= 25
    assert result["rms_ratio"] * STALL_TORQUE_NM <= RMS_LIMIT_NM
    assert result["peak_ratio"] * STALL_TORQUE_NM <= PEAK_LIMIT_NM
