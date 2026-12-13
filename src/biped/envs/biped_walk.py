"""自機モデル（10自由度）の歩行環境（Issue #40、基本設計 §2、ADR-0003）。

観測・報酬・終了は基本設計 §2 の方針に基づく自前の設計であり、Open Duck
Playground の実装は写していない（reuse-register R02、ADR-0010）。

- 物理 2 ms、制御 20 ms（10 ステップ）。MJCF は biped.model が生成する。
- 行動：10 次元、[-1, 1]。0 が直立（全関節 0 rad）、±1 が可動域の端。
  目標角は 1 制御周期あたりの変化量を制限し、位置アクチュエータへ渡す。
- 観測（39 次元）：重力方向（胴体座標）3、角速度 3、関節角 10、関節角速度 10、
  直前の行動 10、速度指令 1、歩行位相 sin/cos 2。関節角はサーボ分解能で量子化し
  ノイズを加える。
- 終了：胴体高さ下限、傾き上限（terminated）。時間上限は truncated。
- 移植対策：質量・摩擦・サーボ剛性・行動遅延・観測ノイズを reset ごとに乱数化する。

重みと範囲は暫定で、実機・実測では確かめていない。速度指令の範囲、サーボ剛性の
ばらつき、遅延は自機の実測後に見直す。
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import ClassVar

import gymnasium as gym
import mujoco
import numpy as np
from gymnasium import spaces

from biped.model import (
    LEG_JOINT_NAMES,
    load_joint_limits,
    load_model,
    motor_torque,
)

PHYSICS_SUBSTEPS = 10
SERVO_RESOLUTION_RAD = 2.0 * math.pi / 4096.0  # STS3215 のエンコーダ 12 bit
OBS_DIM = 3 + 3 + 10 + 10 + 10 + 1 + 2
FOOT_BODIES = ("foot_assembly", "foot_assembly_2")  # 左、右


@dataclass
class BipedEnvConfig:
    episode_seconds: float = 20.0
    # 速度指令（前進、m/s）。目標歩行速度は未確定のため暫定。
    command_vx_range: tuple[float, float] = (0.05, 0.2)
    gait_period_sec: float = 0.8
    init_base_height: float = 0.195
    init_joint_noise: float = 0.02
    # 関節目標角の変化率の上限。configs/joint_limits.yaml の max_rate が null の間の
    # 学習用の暫定値（rad/s）。実機の指令制限としては使わない。
    default_max_rate: float = 4.0
    min_base_height: float = 0.10
    min_upright: float = 0.5  # 胴体の鉛直成分 cos(傾き) の下限
    # 報酬の重み（暫定）
    w_track: float = 1.0
    w_lateral: float = 0.3
    # 向き（ヨー）を初期の向き（世界の +x、T03 が前進距離を測る向き）に保つ加点。
    # 再設計 2 の最初の学習で、胴体の向きの速度だけを追従して旋回し続けたため加えた。
    w_heading: float = 0.3
    # 向きの加点の許容（rad²）。再設計 2c で 0.1 から広げた。0.1 では 30° ずれるとほぼ 0
    # になり、向きを戻す動機にならなかったため。
    heading_width: float = 0.5
    # 平滑したヨー角速度（曲がり続けること）への加点。瞬間のヨー角速度は歩行中に
    # 揺れるので、追従と同じ時定数で平滑して測る（再設計 2c）。
    w_yaw_rate: float = 0.3
    w_upright: float = 0.3
    w_alive: float = 0.2
    w_gait: float = 0.3
    # 再設計 2（#40）：減点が加点の数 % しか効かず、関節を激しく動かす方策になったため
    # 0.002・0.02 から上げた。
    w_energy: float = 0.01
    w_action_rate: float = 0.1
    # 追従報酬に使う前進速度の一次遅れの時定数（秒）。前後の揺れで瞬間的に指令を
    # 横切るだけでは報酬を得られないようにする。
    track_filter_sec: float = 0.8
    w_slip: float = 0.2
    # 乱数化（暫定）
    randomize: bool = True
    mass_scale: float = 0.1
    friction_scale: float = 0.3
    kp_scale: float = 0.15
    max_delay_steps: int = 1
    noise_gravity: float = 0.02
    noise_gyro: float = 0.05
    noise_joint_pos: float = 0.01
    noise_joint_vel: float = 0.05

    def validate(self) -> None:
        lo, hi = self.command_vx_range
        if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
            raise ValueError("command_vx_range must be finite and ordered")
        for name in (
            "episode_seconds",
            "gait_period_sec",
            "init_base_height",
            "default_max_rate",
            "min_base_height",
            "track_filter_sec",
            "heading_width",
        ):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive finite number")
        if not 0.0 < self.min_upright < 1.0:
            raise ValueError("min_upright must be in (0, 1)")
        if self.max_delay_steps < 0:
            raise ValueError("max_delay_steps must be >= 0")
        for name in ("mass_scale", "friction_scale", "kp_scale"):
            if not 0.0 <= getattr(self, name) < 1.0:
                raise ValueError(f"{name} must be in [0, 1)")


class BipedWalkEnv(gym.Env):
    # render_fps は制御周期 20 ms に合わせる（test で control_dt と照合する）。
    metadata: ClassVar[dict] = {
        "render_modes": ["human", "rgb_array"],
        "render_fps": 50,
    }

    def __init__(
        self, config: BipedEnvConfig | None = None, render_mode: str | None = None
    ) -> None:
        if render_mode is not None and render_mode not in self.metadata["render_modes"]:
            raise ValueError(f"unsupported render_mode: {render_mode!r}")
        self.render_mode = render_mode
        self._renderer: mujoco.Renderer | None = None
        self._viewer = None
        self._last_frame: float | None = None
        self.config = config or BipedEnvConfig()
        self.config.validate()
        self.model = load_model()
        self.data = mujoco.MjData(self.model)
        self.control_dt = self.model.opt.timestep * PHYSICS_SUBSTEPS

        limits = load_joint_limits()
        self._lo = np.array([limits[n]["min"] for n in LEG_JOINT_NAMES])
        self._hi = np.array([limits[n]["max"] for n in LEG_JOINT_NAMES])
        # 変化率は null の間、暫定値を使う。
        rates = [
            limits[n]["max_rate"] or self.config.default_max_rate
            for n in LEG_JOINT_NAMES
        ]
        self._max_step = np.array(rates) * self.control_dt

        m = self.model
        self._qadr = np.array([m.joint(n).qposadr[0] for n in LEG_JOINT_NAMES])
        self._vadr = np.array([m.joint(n).dofadr[0] for n in LEG_JOINT_NAMES])
        self._foot_body = [m.body(n).id for n in FOOT_BODIES]
        self._foot_geoms = [
            {g for g in range(m.ngeom) if m.geom_bodyid[g] == b}
            for b in self._foot_body
        ]
        self._floor_geom = m.geom("floor").id
        self._nominal = {
            "mass": m.body_mass.copy(),
            "inertia": m.body_inertia.copy(),
            "friction": m.geom_friction.copy(),
            "gain": m.actuator_gainprm.copy(),
            "bias": m.actuator_biasprm.copy(),
        }

        self.action_space = spaces.Box(-1.0, 1.0, shape=(10,), dtype=np.float32)
        self.observation_space = spaces.Box(
            -np.inf, np.inf, shape=(OBS_DIM,), dtype=np.float32
        )
        self._max_steps = round(self.config.episode_seconds / self.control_dt)
        self._reset_state()

    # --- 内部状態 ---
    def _reset_state(self) -> None:
        self._steps = 0
        self._cmd_vx = 0.0
        self._vx_filtered = 0.0
        self._yaw_rate_filtered = 0.0
        self._phase = 0.0
        self._target = np.zeros(10)
        self._last_action = np.zeros(10)
        self._pending: list[np.ndarray] = []
        self._delay = 0

    def _scale_action(self, action: np.ndarray) -> np.ndarray:
        """0 を 0 rad に、±1 を可動域の端に対応させる。"""
        return np.where(action >= 0.0, action * self._hi, -action * self._lo)

    def _randomize(self) -> None:
        cfg, m, nom = self.config, self.model, self._nominal
        rng = self.np_random
        m.body_mass[:] = nom["mass"]
        m.body_inertia[:] = nom["inertia"]
        m.geom_friction[:] = nom["friction"]
        m.actuator_gainprm[:] = nom["gain"]
        m.actuator_biasprm[:] = nom["bias"]
        if not cfg.randomize:
            self._delay = 0
            return
        s = rng.uniform(1 - cfg.mass_scale, 1 + cfg.mass_scale)
        m.body_mass[:] = nom["mass"] * s
        m.body_inertia[:] = nom["inertia"] * s
        m.geom_friction[:, 0] = nom["friction"][:, 0] * rng.uniform(
            1 - cfg.friction_scale, 1 + cfg.friction_scale
        )
        k = rng.uniform(1 - cfg.kp_scale, 1 + cfg.kp_scale)
        m.actuator_gainprm[:, 0] = nom["gain"][:, 0] * k
        m.actuator_biasprm[:, 1] = nom["bias"][:, 1] * k
        self._delay = int(rng.integers(0, cfg.max_delay_steps + 1))

    # --- 観測 ---
    def _gravity_body(self) -> np.ndarray:
        quat = self.data.qpos[3:7]
        inv = np.zeros(4)
        mujoco.mju_negQuat(inv, quat)
        out = np.zeros(3)
        mujoco.mju_rotVecQuat(out, np.array([0.0, 0.0, -1.0]), inv)
        return out

    def _observe(self) -> np.ndarray:
        cfg, rng = self.config, self.np_random
        d = self.data
        qpos = d.qpos[self._qadr]
        qvel = d.qvel[self._vadr]
        gravity = self._gravity_body()
        gyro = d.qvel[3:6].copy()
        if cfg.randomize:
            qpos = np.round(qpos / SERVO_RESOLUTION_RAD) * SERVO_RESOLUTION_RAD
            qpos = qpos + rng.normal(0.0, cfg.noise_joint_pos, 10)
            qvel = qvel + rng.normal(0.0, cfg.noise_joint_vel, 10)
            gravity = gravity + rng.normal(0.0, cfg.noise_gravity, 3)
            gyro = gyro + rng.normal(0.0, cfg.noise_gyro, 3)
        angle = 2.0 * math.pi * self._phase
        obs = np.concatenate(
            [
                gravity,
                gyro,
                qpos,
                qvel * 0.1,
                self._last_action,
                [self._cmd_vx],
                [math.sin(angle), math.cos(angle)],
            ]
        )
        return obs.astype(np.float32)

    # --- 接触・報酬 ---
    def _foot_contacts(self) -> np.ndarray:
        contact = np.zeros(2, dtype=bool)
        d = self.data
        for i in range(d.ncon):
            c = d.contact[i]
            pair = {c.geom1, c.geom2}
            if self._floor_geom not in pair:
                continue
            other = (pair - {self._floor_geom}).pop() if len(pair) == 2 else None
            for side in (0, 1):
                if other in self._foot_geoms[side]:
                    contact[side] = True
        return contact

    def _foot_forces(self) -> np.ndarray:
        """左右の足と床の接触の法線力の合計（N）。"""
        forces = np.zeros(2)
        d = self.data
        wrench = np.zeros(6)
        for i in range(d.ncon):
            c = d.contact[i]
            if self._floor_geom not in (c.geom1, c.geom2):
                continue
            other = c.geom2 if c.geom1 == self._floor_geom else c.geom1
            for side in (0, 1):
                if other in self._foot_geoms[side]:
                    mujoco.mj_contactForce(self.model, d, i, wrench)
                    forces[side] += abs(wrench[0])
        return forces

    def _foot_speed(self, side: int) -> float:
        vel = np.zeros(6)
        mujoco.mj_objectVelocity(
            self.model,
            self.data,
            mujoco.mjtObj.mjOBJ_BODY,
            self._foot_body[side],
            vel,
            0,
        )
        return float(np.linalg.norm(vel[3:5]))

    def _reward(
        self,
        action: np.ndarray,
        torque: np.ndarray,
        contact: np.ndarray,
        upright: float,
    ):
        cfg, d = self.config, self.data
        # 前進速度は胴体座標のヨーに合わせた水平速度で測る。
        w, x, y, z = d.qpos[3:7]
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
        vx_w, vy_w = d.qvel[0], d.qvel[1]
        vx = math.cos(yaw) * vx_w + math.sin(yaw) * vy_w
        vy = -math.sin(yaw) * vx_w + math.cos(yaw) * vy_w
        yaw_rate = d.qvel[5]
        # 世界の +x 方向（T03 が前進距離を測る向き）の速度を一次遅れで平滑して追従を
        # 測る。胴体の向きの速度で測ると、旋回し続けても報酬を得られるため。許容幅を
        # 絞り、立ち止まる・前後に揺れるだけでは追従報酬をほぼ得られないようにする。
        alpha = min(1.0, self.control_dt / cfg.track_filter_sec)
        self._vx_filtered += alpha * (vx_w - self._vx_filtered)
        self._yaw_rate_filtered += alpha * (yaw_rate - self._yaw_rate_filtered)
        track = math.exp(-((self._vx_filtered - self._cmd_vx) ** 2) / 0.005)
        lateral = math.exp(-(vy**2 + yaw_rate**2) / 0.05)
        heading = math.exp(-(yaw**2) / cfg.heading_width)
        straight = math.exp(-(self._yaw_rate_filtered**2) / 0.005)
        # 位相の前半は左だけが接地、後半は右だけが接地する（時計駆動の歩容）。
        # 両足の接地では得られない（片足ずつ合っていれば半分、とすると両足で立つだけで
        # 半分を得られるため）。
        want_left = self._phase < 0.5
        gait = float(contact[0] == want_left and contact[1] == (not want_left))
        energy = float(np.sum(np.abs(torque * d.qvel[self._vadr])))
        rate = float(np.sum((action - self._last_action) ** 2))
        slip = sum(self._foot_speed(s) for s in (0, 1) if contact[s])
        reward = (
            cfg.w_track * track
            + cfg.w_lateral * lateral
            # 向きと直進の加点は前進の追従に掛ける。立ち止まるだけで得られる加点を
            # 増やさないため（再設計 2c で立ち止まる方策になった。2d）。
            + cfg.w_heading * heading * track
            + cfg.w_yaw_rate * straight * track
            + cfg.w_upright * upright
            + cfg.w_alive
            + cfg.w_gait * gait
            - cfg.w_energy * energy
            - cfg.w_action_rate * rate
            - cfg.w_slip * slip
        )
        info = {
            "vx": vx,
            "vx_filtered": self._vx_filtered,
            "vy": vy,
            "yaw_rate": yaw_rate,
            "track": track,
            "gait": gait,
            "heading": heading,
            "straight": straight,
            "yaw_rate_filtered": self._yaw_rate_filtered,
            # evaluate.py が制御コストとして読む。関節の機械的パワーの絶対値の和（W）で、
            # 実機の電力ではない。
            "reward_ctrl": -energy,
        }
        return float(reward), info

    @property
    def dt(self) -> float:
        """制御周期（秒）。evaluate.py が読む。"""
        return self.control_dt

    def _pose_info(self) -> dict:
        return {
            "x_position": float(self.data.qpos[0]),
            "y_position": float(self.data.qpos[1]),
        }

    # --- Gymnasium API ---
    def reset(self, *, seed: int | None = None, options: dict | None = None):
        super().reset(seed=seed)
        cfg, m, d = self.config, self.model, self.data
        self._reset_state()
        self._randomize()
        mujoco.mj_resetData(m, d)
        d.qpos[:3] = [0.0, 0.0, cfg.init_base_height]
        noise = self.np_random.uniform(-cfg.init_joint_noise, cfg.init_joint_noise, 10)
        d.qpos[self._qadr] = np.clip(noise, self._lo, self._hi)
        self._target = d.qpos[self._qadr].copy()
        lo, hi = cfg.command_vx_range
        self._cmd_vx = float(self.np_random.uniform(lo, hi))
        self._phase = float(self.np_random.uniform(0.0, 1.0)) if cfg.randomize else 0.0
        d.ctrl[:] = self._target
        mujoco.mj_forward(m, d)
        info = {"command_vx": self._cmd_vx, **self._pose_info()}
        if self.render_mode == "human":
            self.render()
        return self._observe(), info

    def step(self, action: np.ndarray):
        cfg, m, d = self.config, self.model, self.data
        action = np.asarray(action, dtype=np.float64)
        if action.shape != (10,) or not np.all(np.isfinite(action)):
            raise ValueError("action must be 10 finite values")
        action = np.clip(action, -1.0, 1.0)
        # 行動遅延：指令は delay 周期後に適用される。
        self._pending.append(action)
        applied = (
            self._pending.pop(0)
            if len(self._pending) > self._delay
            else self._last_action
        )
        want = np.clip(self._scale_action(applied), self._lo, self._hi)
        self._target = self._target + np.clip(
            want - self._target, -self._max_step, self._max_step
        )
        d.ctrl[:] = self._target
        torque_sum = np.zeros(10)
        torque_sq_sum = np.zeros(10)
        torque_abs_max = np.zeros(10)
        motor_sq_sum = np.zeros(10)
        motor_abs_max = np.zeros(10)
        for _ in range(PHYSICS_SUBSTEPS):
            mujoco.mj_step(m, d)
            force = d.actuator_force
            torque_sum += force
            torque_sq_sum += force * force
            torque_abs_max = np.maximum(torque_abs_max, np.abs(force))
            motor = motor_torque(force, d.qvel[self._vadr])
            motor_sq_sum += motor * motor
            motor_abs_max = np.maximum(motor_abs_max, np.abs(motor))
        torque = torque_sum / PHYSICS_SUBSTEPS

        self._steps += 1
        self._phase = (self._phase + self.control_dt / cfg.gait_period_sec) % 1.0
        upright = float(-self._gravity_body()[2])
        contact = self._foot_contacts()
        reward, info = self._reward(action, torque, contact, upright)
        self._last_action = action
        base_z = float(d.qpos[2])
        terminated = bool(base_z < cfg.min_base_height or upright < cfg.min_upright)
        truncated = bool(not terminated and self._steps >= self._max_steps)
        obs = self._observe()
        if not np.all(np.isfinite(obs)) or not math.isfinite(reward):
            # 物理の発散。学習を壊さないよう終了として扱い、情報に残す。
            terminated, reward = True, 0.0
            info["diverged"] = True
        info.update(
            base_height=base_z,
            upright=upright,
            command_vx=self._cmd_vx,
            # 関節トルク（N·m、LEG_JOINT_NAMES の順）。物理ステップごとのアクチュエータ
            # 出力の、制御周期内の二乗平均と絶対値の最大。#41 のトルク推定が読む。
            actuator_force_sq_mean=torque_sq_sum / PHYSICS_SUBSTEPS,
            actuator_force_abs_max=torque_abs_max,
            # 電流相当のトルク（actuator_force − K_EMF·ω、ADR-0018）の同じ統計。
            # 部品確定ゲートはこちらで判定し、上の actuator_force は飽和の指標にする。
            motor_torque_sq_mean=motor_sq_sum / PHYSICS_SUBSTEPS,
            motor_torque_abs_max=motor_abs_max,
            # 足裏の床からの法線力の合計（N、左・右）。T03 の歩数の数え方が読む。
            foot_force=self._foot_forces(),
            **self._pose_info(),
        )
        if self.render_mode == "human":
            self.render()
        return obs, reward, terminated, truncated, info

    def render(self):
        """human は MuJoCo の viewer に表示し、rgb_array は画像を返す。

        human は reset・step から自動で呼ばれ、制御周期に合わせて実時間で進める。
        ウィンドウを閉じた後は表示せずに計算だけを続ける。どちらも OpenGL が
        使えない環境（human は表示先、rgb_array は MUJOCO_GL=egl 等）では失敗する。
        """
        if self.render_mode == "human":
            self._render_human()
            return None
        if self.render_mode != "rgb_array":
            return None
        if self._renderer is None:
            self._renderer = mujoco.Renderer(self.model, height=240, width=320)
        self._renderer.update_scene(self.data)
        return self._renderer.render()

    def _render_human(self) -> None:
        if self._viewer is None:
            import mujoco.viewer  # 表示のときだけ読み込む

            self._viewer = mujoco.viewer.launch_passive(self.model, self.data)
        if not self._viewer.is_running():
            return
        self._viewer.sync()
        if self._last_frame is not None:
            wait = self.control_dt - (time.perf_counter() - self._last_frame)
            if wait > 0:
                time.sleep(wait)
        self._last_frame = time.perf_counter()

    def close(self) -> None:
        if self._viewer is not None:
            self._viewer.close()
            self._viewer = None
            self._last_frame = None
        if self._renderer is not None:
            self._renderer.close()
            self._renderer = None
