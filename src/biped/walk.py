"""自機の平地歩行デモ。公称モデル専用の開ループ指令で、実機には使わない。"""

import argparse
import time

import mujoco
import numpy as np

from biped.envs.biped_walk import PHYSICS_SUBSTEPS, BipedWalkEnv
from biped.gait import SHIN_M, THIGH_M
from biped.model import LEG_JOINT_NAMES, motor_torque
from biped.t03 import EPISODE_SECONDS, count_steps
from biped.torque import STALL_TORQUE_NM

# 左脚の平均角・正弦・余弦の係数 [rad]。右脚は半周期ずらし、軸の向きを合わせる。
PERIOD = 0.59931
CENTER = np.array([0.0, 0.0, -0.43085, 0.89873, -0.51939])
SINE = np.array([-0.13922, -0.123, -0.18046, -0.11595, 0.19648])
COSINE = np.array([-0.11385, -0.26379, -0.06288, 0.00945, 0.04001])
MIRROR = np.array([-1, -1, -1, 1, 1])


def target(seconds: float) -> np.ndarray:
    phase = 2 * np.pi * seconds / PERIOD
    wave = min(seconds / 0.36, 1.0) * (np.sin(phase) * SINE + np.cos(phase) * COSINE)
    return np.concatenate((CENTER + wave, (CENTER - wave) * MIRROR))


def walk(env: BipedWalkEnv, on_frame=None) -> dict:
    """初期姿勢から最長10秒。物理更新ごとに負荷、制御周期ごとに接地力を記録する。"""
    m, d = env.model, env.data
    mujoco.mj_resetData(m, d)
    joints = [m.joint(name) for name in LEG_JOINT_NAMES]
    velocities = [j.dofadr[0] for j in joints]
    d.qpos[[j.qposadr[0] for j in joints]] = target(0.0)
    # 膝を曲げたときの脚長に足裏までの高さと初期クリアランスを加える。
    d.qpos[2] = 0.040 + (THIGH_M + SHIN_M) * np.cos(CENTER[3] / 2)
    forces = []
    torques = []
    fell = False
    for k in range(round(EPISODE_SECONDS / env.control_dt)):
        d.ctrl[:] = target(k * env.control_dt)
        for _ in range(PHYSICS_SUBSTEPS):
            mujoco.mj_step(m, d)
            torques.append(motor_torque(d.actuator_force, d.qvel[velocities]))
        forces.append(env.foot_forces())
        upright = 1 - 2 * np.sum(d.qpos[4:6] ** 2)
        fell = bool(
            not np.isfinite(d.qpos).all()
            or d.qpos[2] < env.config.min_base_height
            or upright < env.config.min_upright
        )
        if on_frame is not None:
            on_frame(m, d)
        if fell:
            break
    # 両足支持と空中を除き、実際に支持脚が入れ替わった回数を数える。
    left, right = np.array(forces).T
    support = np.where(
        (left > 1) & (right == 0), 1, np.where((right > 1) & (left == 0), -1, 0)
    )
    switches = np.count_nonzero(np.diff(support[support != 0]))
    return {
        "seconds": len(forces) * env.control_dt,
        "forward_m": float(d.qpos[0]),
        "lateral_m": float(d.qpos[1]),
        "fell": fell,
        "steps": count_steps(forces),
        "switches": int(switches),
        "rms_ratio": float(
            np.sqrt(np.mean(np.square(torques), axis=0)).max() / STALL_TORQUE_NM
        ),
        "peak_ratio": float(np.max(np.abs(torques)) / STALL_TORQUE_NM),
    }


def render_walk(env: BipedWalkEnv) -> dict:
    """描画と終了処理を同一スレッドで行い、胴体をカメラで追う。"""
    import glfw

    if not glfw.init():
        raise RuntimeError(
            "画面を初期化できません。WSLg などの表示環境を確認してください"
        )
    try:
        window = glfw.create_window(960, 540, "Biped walk", None, None)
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
            start = time.monotonic()

            def show(model, data):
                glfw.poll_events()
                if glfw.window_should_close(window):
                    return
                # ソフトウェア描画で遅れた場合も物理更新は省略しない。
                if time.monotonic() - start > data.time + env.control_dt:
                    return
                cam.lookat[:] = [data.qpos[0] + 0.05, data.qpos[1], 0.20]
                mujoco.mjv_updateScene(
                    model, data, options, None, cam, mujoco.mjtCatBit.mjCAT_ALL, scene
                )
                rect = mujoco.MjrRect(0, 0, *glfw.get_framebuffer_size(window))
                mujoco.mjr_render(rect, scene, context)
                glfw.swap_buffers(window)
                time.sleep(max(0, start + data.time - time.monotonic()))

            return walk(env, show)
        finally:
            context.free()
    finally:
        glfw.terminate()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render", action="store_true", help="追従カメラで歩行を表示")
    parser.add_argument(
        "--display-mass-g",
        type=float,
        default=0.0,
        help="固定頭部から液晶位置へ移す質量 [g]。既定は 0（描画のみ）",
    )
    args = parser.parse_args(argv)
    with BipedWalkEnv(display_mass_g=args.display_mass_g) as env:
        print(
            f"Waveshare 1.54 型　頭部からの再配分 {args.display_mass_g:g} g　総質量 {env.model.body_mass.sum():.4f} kg"
        )
        result = render_walk(env) if args.render else walk(env)
    print(
        (
            "時間 {seconds:.2f} s  前進 {forward_m:.3f} m  横ずれ {lateral_m:+.3f} m  "
            "歩数 {steps}  支持脚交代 {switches} 回  転倒 {fell}\n"
            "電流相当トルクのストール比（全関節の最大） RMS {rms_ratio:.1%}  ピーク {peak_ratio:.1%}"
        ).format(**result)
    )
    return int(result["fell"])


if __name__ == "__main__":
    raise SystemExit(main())
