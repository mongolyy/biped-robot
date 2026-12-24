"""MuJoCo 専用。推奨版 hard84 から両脚支持へ移る通常停止の実験。"""

import argparse
import json
import time
from collections import deque
from dataclasses import replace
from pathlib import Path

import numpy as np

from biped.t03 import BipedWalkEnv, t03_env_config
from biped.torque import PEAK_LIMIT_NM, RMS_LIMIT_NM

# 50 Hz、hard84 の約 0.6 秒周期。行動は正規化された関節角指令。
CENTER = np.array([0, 0, -0.35, 0.573, -0.33, 0, 0, 0.35, 0.573, -0.33])
PERIOD = 30


class StopController:
    """ゼロ速度指令をラッチする。解除は新しい試行でのみ行う。"""

    def __init__(self):
        self.history = deque(maxlen=PERIOD)
        self.elapsed = 0

    def step(self, predict, obs):
        if self.elapsed == 0 and obs[-3] > 0:
            action = predict(obs)
            self.history.append(action.copy())
            return action
        self.elapsed += 1
        k = self.elapsed
        if len(self.history) < PERIOD:
            # 起動直後で周期が揃わない場合は現在指令から中立へ。
            last = self.history[-1] if self.history else np.zeros(10)
            return last * max(0, 1 - k / 40)
        if k <= 20:
            return CENTER + (self.history[k - 1] - CENTER) * (1 - k / 20)
        u = min(1, (k - 20) / 30)
        return CENTER * (1 - 0.2 * u**2 * (3 - 2 * u))


def load_policy(path):
    from stable_baselines3 import PPO

    model = PPO.load(path, device="cpu")
    return lambda o: model.predict(o, deterministic=True)[0]


def run(env, predict, seed, stop_tick, show=None):
    obs, _ = env.reset(seed=seed)
    ctrl = StopController()
    xy = []
    quiet = []
    forces = []
    speeds = []
    sq = []
    peaks = []
    start = None
    for i in range(stop_tick + 250):
        if show and show(env, ctrl.elapsed) and start is None:
            stop_tick = i
        if i == stop_tick:
            start = env.data.qpos[:2].copy()
            env._cmd_vx = 0.0
            obs[-3] = 0.0
        action = ctrl.step(predict, obs)
        obs, _, fell, done, info = env.step(action)
        sq.append(info["motor_torque_sq_mean"])
        peaks.append(info["motor_torque_abs_max"])
        if start is not None:
            xy.append(env.data.qpos[:2].copy())
            speed = np.linalg.norm(env.data.qvel[:3])
            speeds.append(speed)
            forces.append(min(info["foot_force"]))
            quiet.append(
                speed < 0.01
                and np.linalg.norm(env.data.qvel[3:6]) < 0.1
                and forces[-1] > 1
            )
        if fell or done or len(xy) == 250:
            break

    def torque(offset):
        rms = np.sqrt(np.mean(sq[offset:], axis=0)).max()
        peak = np.max(peaks[offset:])
        return {
            "rms_nm": float(rms),
            "peak_nm": float(peak),
            "within_limits": bool(rms <= RMS_LIMIT_NM and peak <= PEAK_LIMIT_NM),
        }

    result = {
        "seed": seed,
        "command_s": stop_tick / 50,
        "fell": bool(fell),
        "reached": start is not None,
        "stopped": False,
        "full": torque(0),
    }
    if start is not None:
        pos = np.asarray(xy)
        last_motion = max((k for k, v in enumerate(quiet) if not v), default=-1)
        drift = (
            np.linalg.norm(pos[100:] - pos[99], axis=1).max()
            if len(pos) == 250
            else None
        )
        result.update(
            x_m=float(start[0]),
            lateral_m=float(abs(start[1])),
            stop=torque(stop_tick),
            excursion_m=float(np.linalg.norm(pos - start, axis=1).max()),
            delta_m=(pos[-1] - start).tolist(),
            settled_s=(last_motion + 2) / 50 if len(pos) == 250 and quiet[-1] else None,
            hold_drift_m=float(drift) if drift is not None else None,
            hold_max_speed_mps=float(max(speeds[100:])) if len(pos) == 250 else None,
            hold_min_force_n=float(min(forces[100:])) if len(pos) == 250 else None,
            stopped=bool(
                not fell and len(pos) == 250 and all(quiet[100:]) and drift < 0.005
            ),
        )
    return result


def make_env(condition, ticks):
    config = replace(t03_env_config(condition), episode_seconds=(ticks + 250) / 50)
    return BipedWalkEnv(config)


def display(env, policy, seed, ticks, remote=None):
    import glfw
    import mujoco

    if not glfw.init():
        raise RuntimeError(
            "画面を初期化できません。WSLg などの表示環境を確認してください"
        )
    try:
        window = glfw.create_window(960, 540, "Biped walk | S: stop", None, None)
        if not window:
            raise RuntimeError("OpenGL ウィンドウを作成できません")
        glfw.make_context_current(window)
        glfw.swap_interval(0)
        scene = mujoco.MjvScene(env.model, maxgeom=1000)
        scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = False
        scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = False
        options = mujoco.MjvOption()
        cam = mujoco.MjvCamera()
        cam.distance, cam.azimuth, cam.elevation = 1.05, 125, -14
        context = mujoco.MjrContext(env.model, mujoco.mjtFontScale.mjFONTSCALE_100)
        try:
            stop = False

            def key(_window, code, _scancode, action, _mods):
                nonlocal stop
                if code == glfw.KEY_S and action == glfw.PRESS:
                    stop = True

            glfw.set_key_callback(window, key)
            start = time.monotonic()

            def show(e, elapsed):
                model, data = e.model, e.data
                nonlocal stop
                glfw.poll_events()
                if remote and (
                    remote.should_stop(elapsed) or glfw.window_should_close(window)
                ):
                    stop = True
                if glfw.window_should_close(window):
                    return stop
                # ソフトウェア描画で遅れた場合も物理更新は省略しない。
                if time.monotonic() - start > data.time + env.control_dt:
                    return stop
                cam.lookat[:] = [data.qpos[0] + 0.05, data.qpos[1], 0.20]
                mujoco.mjv_updateScene(
                    model, data, options, None, cam, mujoco.mjtCatBit.mjCAT_ALL, scene
                )
                if elapsed == 1:
                    glfw.set_window_title(window, "Biped | stop requested")
                rect = mujoco.MjrRect(0, 0, *glfw.get_framebuffer_size(window))
                mujoco.mjr_render(rect, scene, context)
                glfw.swap_buffers(window)
                time.sleep(max(0, start + data.time - time.monotonic()))

                return stop

            return run(env, policy, seed, ticks, show)
        finally:
            context.free()
    finally:
        glfw.terminate()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, default=Path("runs/recommended/model.zip"))
    p.add_argument("--seed", type=int, default=1000)
    p.add_argument("--condition", choices=["nominal", "randomized"], default="nominal")
    p.add_argument("--stop-at", type=float, default=10.0)
    p.add_argument("--headless", action="store_true")
    p.add_argument("--phone", metavar="LAN_IP", help="スマホ操作用のPCのIPアドレス")
    p.add_argument(
        "--phone-tls",
        nargs=2,
        metavar=("CERT", "KEY"),
        help="スマホの音声認識用に HTTPS で配信する（PEM 証明書と鍵）",
    )
    args = p.parse_args()
    if args.phone_tls and not args.phone:
        p.error("--phone-tls には --phone が必要です")
    if not 0 <= args.stop_at <= 60:
        p.error("停止時刻は 0〜60 秒で指定してください")
    ticks = round(args.stop_at * 50)
    predict = load_policy(args.model)
    with make_env(args.condition, ticks) as env:
        if args.phone:
            from biped.phone import serve

            def play(remote):
                if not args.headless:
                    return display(env, predict, args.seed, ticks, remote)
                start = time.monotonic()

                def show(e, elapsed):
                    time.sleep(max(0, start + e.data.time - time.monotonic()))
                    return remote.should_stop(elapsed)

                return run(env, predict, args.seed, ticks, show)

            return serve(args.phone, play, args.phone_tls)
        if args.headless:
            result = run(env, predict, args.seed, ticks)
        else:
            print("S キーで予定より早く停止できます。")
            result = display(env, predict, args.seed, ticks)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
