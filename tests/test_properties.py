"""Hypothesis によるプロパティベーステスト。

例を1つずつ書く代わりに、入力を自動生成して「どの入力でも成り立つ性質」を確かめる。
対象は次の3つ。

1. load_joint_limits：正しい設定は通り、壊れた設定（非有限・min>=max・型違い・
   関節の過不足）は必ず例外になる。
2. BipedEnvConfig.validate：範囲外の値は必ず例外になる。
3. BipedWalkEnv.step の指令の性質：どんな行動列（範囲外・極端な値を含む）でも、
   関節目標角は可動域内に収まり、1 制御周期の変化量は上限以下で、観測は有限。
   観測に入る直前の行動は [-1, 1] に切り詰められている。

3 は学習環境の目標角の制限であり、実機の指令制限器（ADR-0015）の試験ではない。
"""

from __future__ import annotations

import functools
import math

import numpy as np
import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from biped.envs.biped_walk import BipedEnvConfig, BipedWalkEnv
from biped.model import LEG_JOINT_NAMES, UPSTREAM_SCENE, load_joint_limits

# --- 1. load_joint_limits ---------------------------------------------------

finite = st.floats(min_value=-10.0, max_value=10.0, allow_nan=False)
non_finite = st.sampled_from([math.nan, math.inf, -math.inf])


@st.composite
def joint_limit(draw):
    lo = draw(finite)
    hi = draw(st.floats(min_value=lo, max_value=lo + 10.0, exclude_min=True))
    rate = draw(st.none() | st.floats(min_value=1e-3, max_value=100.0))
    return {"min": lo, "max": hi, "max_rate": rate}


valid_joints = st.fixed_dictionaries({name: joint_limit() for name in LEG_JOINT_NAMES})


def _write(tmp_path_factory, joints) -> object:
    path = tmp_path_factory.mktemp("limits") / "joint_limits.yaml"
    path.write_text(yaml.safe_dump({"joints": joints}), encoding="utf-8")
    return path


# tmp_path_factory はセッション単位なので、例ごとに作り直さなくてよい。
_hc = settings(suppress_health_check=[HealthCheck.function_scoped_fixture])


@_hc
@given(joints=valid_joints)
def test_valid_joint_limits_round_trip(tmp_path_factory, joints):
    loaded = load_joint_limits(_write(tmp_path_factory, joints))
    assert set(loaded) == set(LEG_JOINT_NAMES)
    for name, lim in loaded.items():
        assert lim["min"] < lim["max"]
        assert lim == joints[name]


@_hc
@given(
    joints=valid_joints,
    name=st.sampled_from(LEG_JOINT_NAMES),
    key=st.sampled_from(["min", "max", "max_rate"]),
    bad=non_finite | st.booleans() | st.text(max_size=3),
)
def test_non_numeric_or_non_finite_limit_is_rejected(
    tmp_path_factory, joints, name, key, bad
):
    joints[name][key] = bad
    with pytest.raises((TypeError, ValueError)):
        load_joint_limits(_write(tmp_path_factory, joints))


@_hc
@given(joints=valid_joints, name=st.sampled_from(LEG_JOINT_NAMES))
def test_inverted_or_empty_range_is_rejected(tmp_path_factory, joints, name):
    lim = joints[name]
    lim["min"], lim["max"] = lim["max"], lim["min"]  # min > max
    with pytest.raises(ValueError, match="min must be < max"):
        load_joint_limits(_write(tmp_path_factory, joints))
    lim["max"] = lim["min"]  # min == max
    with pytest.raises(ValueError, match="min must be < max"):
        load_joint_limits(_write(tmp_path_factory, joints))


@_hc
@given(
    joints=valid_joints,
    name=st.sampled_from(LEG_JOINT_NAMES),
    rate=st.floats(max_value=0.0, allow_nan=False, allow_infinity=False),
)
def test_non_positive_rate_is_rejected(tmp_path_factory, joints, name, rate):
    joints[name]["max_rate"] = rate
    with pytest.raises(ValueError, match="max_rate must be positive"):
        load_joint_limits(_write(tmp_path_factory, joints))


@_hc
@given(
    joints=valid_joints,
    drop=st.sets(st.sampled_from(LEG_JOINT_NAMES), max_size=3),
    extra=st.sets(
        st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=12).filter(
            lambda s: s not in LEG_JOINT_NAMES
        ),
        max_size=2,
    ),
)
def test_joint_set_must_be_exactly_the_ten_leg_joints(
    tmp_path_factory, joints, drop, extra
):
    for name in drop:
        del joints[name]
    for name in extra:
        joints[name] = {"min": -1.0, "max": 1.0, "max_rate": None}
    path = _write(tmp_path_factory, joints)
    if not drop and not extra:
        load_joint_limits(path)
    else:
        with pytest.raises(ValueError, match="exactly the 10 leg joints"):
            load_joint_limits(path)


# --- 2. BipedEnvConfig.validate ---------------------------------------------


@given(
    field=st.sampled_from(
        [
            "episode_seconds",
            "gait_period_sec",
            "init_base_height",
            "default_max_rate",
            "min_base_height",
        ]
    ),
    value=st.floats(max_value=0.0) | non_finite,
)
def test_config_rejects_non_positive_or_non_finite(field, value):
    with pytest.raises(ValueError):
        BipedEnvConfig(**{field: value}).validate()


@given(
    field=st.sampled_from(["mass_scale", "friction_scale", "kp_scale"]),
    value=st.floats(min_value=0.0, max_value=1.0, exclude_max=True),
)
def test_config_accepts_scales_in_unit_interval(field, value):
    BipedEnvConfig(**{field: value}).validate()


@given(
    field=st.sampled_from(["mass_scale", "friction_scale", "kp_scale"]),
    value=st.floats(max_value=0.0, exclude_max=True)
    | st.floats(min_value=1.0)
    | non_finite,
)
def test_config_rejects_scales_outside_unit_interval(field, value):
    with pytest.raises(ValueError):
        BipedEnvConfig(**{field: value}).validate()


@given(lo=st.floats(allow_nan=True), hi=st.floats(allow_nan=True))
def test_config_command_range_must_be_finite_and_ordered(lo, hi):
    cfg = BipedEnvConfig(command_vx_range=(lo, hi))
    if math.isfinite(lo) and math.isfinite(hi) and lo <= hi:
        cfg.validate()
    else:
        with pytest.raises(ValueError):
            cfg.validate()


# --- 3. BipedWalkEnv の指令の性質 -------------------------------------------

needs_model = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(),
    reason="third_party/open_duck_mini が未取得。skip 中は環境を確認していない",
)


@functools.cache
def _shared_env(randomize: bool) -> BipedWalkEnv:
    # 環境の生成（MJCF のコンパイル）は重いので、例ごとには作らず reset で戻す。
    return BipedWalkEnv(BipedEnvConfig(randomize=randomize))


# 観測のうち直前の行動の位置（重力 3、角速度 3、関節角 10、関節角速度 10 の後）。
LAST_ACTION = slice(26, 36)

# 範囲外・極端な値も含める（step は [-1, 1] に切り詰める前提）。
action_value = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False)
actions = st.lists(
    st.lists(action_value, min_size=10, max_size=10).map(np.array),
    min_size=1,
    max_size=15,
)


@needs_model
@settings(max_examples=40, deadline=None)
@given(
    seed=st.integers(min_value=0, max_value=2**31 - 1),
    randomize=st.booleans(),
    seq=actions,
)
def test_step_keeps_targets_within_limits_and_rate(seed, randomize, seq):
    env = _shared_env(randomize)
    obs, _ = env.reset(seed=seed)
    assert np.all(np.isfinite(obs))
    lo, hi, max_step = env._lo, env._hi, env._max_step
    eps = 1e-12
    prev = env.data.ctrl.copy()
    for action in seq:
        obs, reward, terminated, _, _ = env.step(action)
        ctrl = env.data.ctrl.copy()
        assert np.all(ctrl >= lo - eps) and np.all(ctrl <= hi + eps)
        assert np.all(np.abs(ctrl - prev) <= max_step + eps)
        assert np.all(np.isfinite(obs)) and math.isfinite(reward)
        # 観測の「直前の行動」は切り詰め後の値（[-1, 1]）。
        assert np.all(np.abs(obs[LAST_ACTION]) <= 1.0)
        prev = ctrl
        if terminated:
            break


@needs_model
@settings(max_examples=200, deadline=None)
@given(
    a=st.lists(st.floats(-1.0, 1.0), min_size=10, max_size=10).map(np.array),
    b=st.lists(st.floats(-1.0, 1.0), min_size=10, max_size=10).map(np.array),
)
def test_action_scaling_is_monotonic_and_bounded(a, b):
    env = _shared_env(False)
    sa, sb = env._scale_action(a), env._scale_action(b)
    # 可動域内、0 は 0 rad、各関節で単調非減少。
    assert np.all(sa >= env._lo) and np.all(sa <= env._hi)
    assert np.all(env._scale_action(np.zeros(10)) == 0.0)
    assert np.all((sa <= sb) | (a > b))


@needs_model
@settings(max_examples=50, deadline=None)
@given(
    bad=st.one_of(
        st.lists(st.floats(-1, 1), min_size=0, max_size=9),
        st.lists(st.floats(-1, 1), min_size=11, max_size=20),
        st.lists(st.floats(-1, 1), min_size=10, max_size=10).flatmap(
            lambda xs: st.tuples(st.integers(0, 9), non_finite).map(
                lambda iv: [iv[1] if i == iv[0] else x for i, x in enumerate(xs)]
            )
        ),
    )
)
def test_step_rejects_wrong_shape_or_non_finite_action(bad):
    env = _shared_env(False)
    env.reset(seed=0)
    with pytest.raises(ValueError, match="10 finite values"):
        env.step(np.array(bad, dtype=float))
