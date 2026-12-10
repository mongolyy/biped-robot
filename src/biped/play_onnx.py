"""Open Duck Mini の ONNX 方策を MuJoCo（CPU）で再生する（Issue #17）。

流用元（third_party/open_duck_mini）の MJCF に浮遊ベースと IMU を加え、
ONNX 方策（観測101次元・行動14次元）を 50Hz で動かして歩行の可否を測る。

観測の並びは、流用元 Runtime（reuse-register R03、参照のみ・未コピー）の
`v2_rl_walk_mujoco.py` で確認したものに合わせた。基準周期・初期姿勢・アクチュエータ値など
確認できなかった部分は引数で振って結果を記録する。コードは本リポジトリで書いたもの。

使い方:
    git submodule update --init third_party/open_duck_mini
    uv run python -m biped.play_onnx --onnx third_party/open_duck_mini/BEST_WALK_ONNX_2.onnx
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ROBOT_DIR = ROOT / "third_party/open_duck_mini/mini_bdx/robots/open_duck_mini_v2"
DEFAULT_SCENE = ROBOT_DIR / "scene_position.xml"
DEFAULT_ONNX = ROOT / "third_party/open_duck_mini/BEST_WALK_ONNX_2.onnx"

ANTENNAS = ("left_antenna", "right_antenna")
# 流用元 experiments/v2/onnx_AWD_mujoco.py の初期姿勢（アンテナ2つを除いた14関節）。
INIT_POS = np.array(
    [0.002, 0.053, -0.63, 1.368, -0.784]  # 左脚
    + [0.0, 0.0, 0.0, 0.0]  # neck_pitch, head_pitch, head_yaw, head_roll
    + [-0.003, -0.065, 0.635, 1.379, -0.796]  # 右脚
)
# INIT_POS の並び（左脚 5、頭 4、右脚 5）に対応する関節名。MJCF の順序が変わったら止める。
EXPECTED_JOINTS = (
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
)  # fmt: skip
ACTION_SCALE = 0.25
CONTROL_STEPS = 10  # 物理 2ms × 10 = 制御 20ms（50Hz）
OBS_DIM = 101
ACT_DIM = 14
FALL_HEIGHT_M = (
    0.12  # trunk の高さがこれを下回れば転倒とみなす（本プロジェクトの暫定値）
)


@dataclass
class EpisodeResult:
    seconds_requested: float
    seconds_survived: float
    fell: bool  # 高さ判定による転倒のみ。数値の発散は diverged で表す
    diverged: bool  # 観測または行動が非有限になった
    forward_m: float
    lateral_m: float
    period_steps: int
    command: list[float]
    kp: float
    force_limit: float
    all_finite: bool
    # 再現性（F08）：適用した関節パラメータと方策の識別情報
    joint_params: dict[str, list[float]]
    onnx_path: str
    onnx_sha256: str


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _joint_params(model: mujoco.MjModel) -> dict[str, list[float]]:
    """ヒンジ関節に実際に適用されている値（重複を除いた昇順の一覧）。"""
    hinge = model.dof_jntid >= 0
    hinge &= model.jnt_type[model.dof_jntid] == mujoco.mjtJoint.mjJNT_HINGE
    return {
        key: sorted({float(v) for v in getattr(model, f"dof_{key}")[hinge]})
        for key in ("damping", "frictionloss", "armature")
    }


def build_model(
    scene: Path = DEFAULT_SCENE,
    kp: float | None = None,
    force_limit: float | None = None,
    joint: dict[str, float] | None = None,
) -> mujoco.MjModel:
    """流用元 MJCF に浮遊ベース・IMU を加えてコンパイルする（submodule は編集しない）。"""
    spec = mujoco.MjSpec.from_file(str(scene))
    base = spec.body("base")
    base.add_freejoint()
    trunk = spec.body("trunk_assembly")
    site = trunk.add_site(name="imu", pos=[0, 0, 0])
    spec.add_sensor(
        name="gyro",
        type=mujoco.mjtSensor.mjSENS_GYRO,
        objtype=mujoco.mjtObj.mjOBJ_SITE,
        objname="imu",
    )
    spec.add_sensor(
        name="accelerometer",
        type=mujoco.mjtSensor.mjSENS_ACCELEROMETER,
        objtype=mujoco.mjtObj.mjOBJ_SITE,
        objname="imu",
    )
    del site
    for actuator in spec.actuators:
        if kp is not None:
            actuator.gainprm[0] = kp
            actuator.biasprm[1] = -kp
        if force_limit is not None:
            actuator.forcerange = [-force_limit, force_limit]
    model = spec.compile()
    hinge = model.dof_jntid >= 0
    hinge &= model.jnt_type[model.dof_jntid] == mujoco.mjtJoint.mjJNT_HINGE
    for key, value in (joint or {}).items():
        getattr(model, f"dof_{key}")[hinge] = value
    return model


class _VideoWriter:
    """追従カメラのフレームを ffmpeg に流して mp4 にする（MUJOCO_GL=osmesa/egl が必要）。"""

    def __init__(self, path: Path, model: mujoco.MjModel, body: int, fps: int = 50):
        import subprocess

        self.renderer = mujoco.Renderer(model, 360, 480)
        self.camera = mujoco.MjvCamera()
        self.camera.type = mujoco.mjtCamera.mjCAMERA_TRACKING
        self.camera.trackbodyid = body
        self.camera.distance = 0.9
        self.camera.azimuth = 135
        self.camera.elevation = -15
        self.proc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
                "-pix_fmt", "rgb24", "-s", "480x360", "-r", str(fps), "-i", "-",
                "-pix_fmt", "yuv420p", str(path),
            ],
            stdin=subprocess.PIPE,
        )  # fmt: skip

    def add(self, data: mujoco.MjData) -> None:
        self.renderer.update_scene(data, self.camera)
        self.proc.stdin.write(self.renderer.render().tobytes())

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait()


class DuckPlayer:
    """ONNX 方策と MuJoCo モデルを結びつけ、観測の組み立てと制御を行う。"""

    def __init__(self, model: mujoco.MjModel, onnx_path: Path, period_steps: int):
        import onnxruntime as ort

        self.model = model
        self.data = mujoco.MjData(model)
        self.session = ort.InferenceSession(
            str(onnx_path), providers=["CPUExecutionProvider"]
        )
        shape = self.session.get_inputs()[0].shape
        if shape[-1] != OBS_DIM:
            raise ValueError(f"観測次元が{OBS_DIM}ではない: {shape}")
        self.period_steps = period_steps

        names = [
            mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j)
            for j in range(model.njnt)
        ]
        self.policy_joints = [n for n in names if n and n not in ANTENNAS]
        if tuple(self.policy_joints) != EXPECTED_JOINTS:
            raise ValueError(
                "関節の並びが INIT_POS の想定と異なる: "
                f"{self.policy_joints} != {list(EXPECTED_JOINTS)}"
            )
        jid = [
            mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)
            for n in self.policy_joints
        ]
        self.qadr = [int(model.jnt_qposadr[j]) for j in jid]
        self.vadr = [int(model.jnt_dofadr[j]) for j in jid]
        self.act_idx = [
            int(np.where(model.actuator_trnid[:, 0] == j)[0][0]) for j in jid
        ]
        self.antenna_act = [
            int(
                np.where(
                    model.actuator_trnid[:, 0]
                    == mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)
                )[0][0]
            )
            for n in ANTENNAS
        ]
        self.feet = [
            mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, n)
            for n in ("foot_assembly", "foot_assembly_2")
        ]
        self.floor_geom = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        self.trunk = mujoco.mj_name2id(
            model, mujoco.mjtObj.mjOBJ_BODY, "trunk_assembly"
        )

    def reset(self) -> None:
        m, d = self.model, self.data
        mujoco.mj_resetData(m, d)
        for adr, q in zip(self.qadr, INIT_POS):
            d.qpos[adr] = q
        d.ctrl[:] = 0.0
        for a, q in zip(self.act_idx, INIT_POS):
            d.ctrl[a] = q
        d.qpos[3:7] = [1, 0, 0, 0]
        mujoco.mj_forward(m, d)
        # 最下点が床に触れる高さへ持ち上げる（メッシュの AABB 頂点から計算）
        lowest = np.inf
        for g in range(m.ngeom):
            if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH or m.geom_contype[g] == 0:
                continue
            c = m.geom_aabb[g][:3]
            s = m.geom_aabb[g][3:]
            corners = np.array(
                [
                    [c[0] + i * s[0], c[1] + j * s[1], c[2] + k * s[2]]
                    for i in (-1, 1)
                    for j in (-1, 1)
                    for k in (-1, 1)
                ]
            )
            world = d.geom_xpos[g] + corners @ d.geom_xmat[g].reshape(3, 3).T
            lowest = min(lowest, float(world[:, 2].min()))
        d.qpos[2] += 0.002 - lowest
        mujoco.mj_forward(m, d)
        self.last = [np.zeros(ACT_DIM) for _ in range(3)]
        self.motor_targets = INIT_POS.copy()
        self.phase_i = 0.0

    def foot_contacts(self) -> np.ndarray:
        out = np.zeros(2)
        for c in self.data.contact[: self.data.ncon]:
            if self.floor_geom not in (c.geom1, c.geom2):
                continue
            other = c.geom2 if c.geom1 == self.floor_geom else c.geom1
            for i, foot in enumerate(self.feet):
                if self.model.geom_bodyid[other] == foot:
                    out[i] = 1.0
        return out

    def observe(self, command: np.ndarray) -> np.ndarray:
        d = self.data
        gyro = d.sensor("gyro").data
        accel = d.sensor("accelerometer").data
        theta = self.phase_i / self.period_steps * 2 * np.pi
        dof_pos = np.array([d.qpos[a] for a in self.qadr])
        dof_vel = np.array([d.qvel[a] for a in self.vadr])
        obs = np.concatenate(
            [
                gyro,
                accel,
                command,
                dof_pos - INIT_POS,
                dof_vel * 0.05,
                self.last[0],
                self.last[1],
                self.last[2],
                self.motor_targets,
                self.foot_contacts(),
                [np.cos(theta), np.sin(theta)],
            ]
        )
        assert obs.shape == (OBS_DIM,)
        return obs.astype(np.float32)

    def step_control(self, command: np.ndarray) -> bool:
        """制御1周期（20ms）進める。観測・行動が有限なら True。"""
        obs = self.observe(command)
        if not np.all(np.isfinite(obs)):
            return False  # 非有限の観測は方策に渡さず、状態も更新しない
        self.phase_i = (self.phase_i + 1) % self.period_steps
        action = self.session.run(None, {"obs": obs[None]})[0][0]
        finite = bool(np.all(np.isfinite(action)))
        self.last = [action.copy(), self.last[0], self.last[1]]
        self.motor_targets = INIT_POS + action * ACTION_SCALE
        for a, q in zip(self.act_idx, self.motor_targets):
            self.data.ctrl[a] = q
        for a in self.antenna_act:
            self.data.ctrl[a] = 0.0
        for _ in range(CONTROL_STEPS):
            mujoco.mj_step(self.model, self.data)
        return finite


def run_episode(
    onnx_path: Path = DEFAULT_ONNX,
    seconds: float = 10.0,
    period_steps: int = 40,
    command: tuple[float, ...] = (0.15, 0, 0, 0, 0, 0, 0),
    kp: float | None = None,
    force_limit: float | None = None,
    scene: Path = DEFAULT_SCENE,
    joint: dict[str, float] | None = None,
    video: Path | None = None,
) -> EpisodeResult:
    model = build_model(scene, kp, force_limit, joint)
    player = DuckPlayer(model, onnx_path, period_steps)
    player.reset()
    cmd = np.array(command, dtype=float)
    start = player.data.qpos[:2].copy()
    steps = int(seconds / (CONTROL_STEPS * model.opt.timestep))
    recorder = _VideoWriter(video, model, player.trunk) if video else None
    finite = True
    survived = steps
    fell = False
    for i in range(steps):
        finite &= player.step_control(cmd)
        if recorder is not None:
            recorder.add(player.data)
        height = player.data.xpos[player.trunk][2]
        fell = bool(height < FALL_HEIGHT_M)
        if not finite or fell:
            survived = i + 1
            break
    if recorder is not None:
        recorder.close()
    end = player.data.qpos[:2]
    return EpisodeResult(
        seconds_requested=seconds,
        seconds_survived=survived * CONTROL_STEPS * model.opt.timestep,
        fell=fell,
        diverged=not finite,
        forward_m=float(end[0] - start[0]),
        lateral_m=float(end[1] - start[1]),
        period_steps=period_steps,
        command=list(command),
        kp=float(model.actuator_gainprm[0][0]),
        force_limit=float(model.actuator_forcerange[0][1]),
        all_finite=finite,
        joint_params=_joint_params(model),
        onnx_path=str(onnx_path),
        onnx_sha256=_sha256(onnx_path),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--onnx", type=Path, default=DEFAULT_ONNX)
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--period-steps", type=int, nargs="+", default=[40])
    parser.add_argument("--vx", type=float, default=0.15)
    parser.add_argument("--kp", type=float, default=None)
    parser.add_argument("--force-limit", type=float, default=None)
    parser.add_argument(
        "--video", type=Path, default=None, help="mp4 の出力先（最初の周期のみ）"
    )
    parser.add_argument("--damping", type=float, default=None)
    parser.add_argument("--frictionloss", type=float, default=None)
    parser.add_argument("--armature", type=float, default=None)
    args = parser.parse_args(argv)
    for path in (args.onnx, DEFAULT_SCENE):
        if not path.exists():
            print(f"not found: {path} (init the submodule first)", file=sys.stderr)
            return 1
    joint = {
        k: v
        for k, v in (
            ("damping", args.damping),
            ("frictionloss", args.frictionloss),
            ("armature", args.armature),
        )
        if v is not None
    }
    for period in args.period_steps:
        result = run_episode(
            args.onnx,
            args.seconds,
            period,
            (args.vx, 0, 0, 0, 0, 0, 0),
            args.kp,
            args.force_limit,
            joint=joint,
            video=args.video,
        )
        print(json.dumps(asdict(result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
