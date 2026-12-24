import numpy as np
import pytest

from biped.model import UPSTREAM_SCENE
from biped.phone import Remote
from biped.stop_demo import CENTER, StopController, make_env, run

needs_model = pytest.mark.skipif(
    not UPSTREAM_SCENE.exists(),
    reason="third_party/open_duck_mini が未取得。停止デモの物理シミュレーションにはモデルが必要",
)


def test_latched_stop():
    obs = np.zeros(39)
    obs[-3] = 0.2
    controller = StopController()
    actions = np.linspace(-0.5, 0.5, 40)[:, None] * np.ones(10)
    for action in actions:
        np.testing.assert_equal(controller.step(lambda _, a=action: a, obs), action)
    obs[-3] = 0
    first = controller.step(None, obs)
    np.testing.assert_allclose(first, CENTER + (actions[-30] - CENTER) * 0.95)
    obs[-3] = 0.2
    for _ in range(99):
        hold = controller.step(None, obs)
    np.testing.assert_allclose(hold, 0.8 * CENTER)


@needs_model
def test_stop_before_first_step():
    with make_env("nominal", 0) as env:
        result = run(env, None, 1000, 0)
        assert result["stopped"]
        assert abs(env.data.time - 5) < 1e-6


@needs_model
def test_early_stop():
    with make_env("nominal", 500) as env:
        result = run(
            env, lambda _: np.zeros(10), 1000, 500, lambda e, _: e.data.time >= 0.2
        )
        assert result["stopped"]
        assert result["command_s"] < 0.25
        assert abs(env.data.time - result["command_s"] - 5) < 1e-6


@needs_model
def test_phone_stop_in_simulation():
    remote = Remote()
    remote.command("walk", 0)

    def show(env, elapsed):
        if env.data.time >= 0.2:
            remote.command("stop", 1)
        return remote.should_stop(elapsed)

    with make_env("nominal", 500) as env:
        result = run(env, lambda _: np.zeros(10), 1000, 500, show)
    remote.finish(result)
    assert 0.2 <= result["command_s"] < 0.25
    assert remote.state == "静止確認済み"
