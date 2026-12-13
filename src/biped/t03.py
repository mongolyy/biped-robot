"""T03-b 仮想歩行の評価（要件 F04、試験仕様 T03-b、Issue #40）。

試験仕様の条件で、保存した方策を決定論的に 10 試行実行し、試行ごとの前進距離・
平均速度・歩数・横ずれ・終了理由と、関節トルクの統計（#41）を保存する。

- 指令：前進 vx = 0.2 m/s【暫定】、横・旋回はゼロ（環境は前進指令だけを持つ）。
- 時間上限：10 秒（truncated）。転倒は環境の終了判定（terminated）。
- ランダム化：``nominal``（公称値、乱数化なし）と ``randomized``（学習時の範囲）
  を別々に実行し、別ファイルに保存する。どちらを合否に使うかは要判断【提案】。
- 初期姿勢：流用元の MJCF に keyframe が無いため、環境の reset（全関節 0 rad に
  微小な乱数、胴体高さ 0.195 m）を使う。試験仕様の「keyframe を使う」からの逸脱
  として結果に記録する。
- 判定：10 試行中 8 回以上で、転倒せず 10 秒を完走し、前進 1 m 以上。条件の数値が
  【暫定】【提案】の間は、試験仕様 1.2 により総合判定を ``pending``（保留）とし、
  基準を満たしたかどうかだけを ``criteria_met`` に記録する。
- 判断ゲート（WBS 5.2）：学習が 50M ステップまたは 24 時間に達していて基準を満たさ
  なければ、参照モーションの調整などを検討する。metadata.json から判定する。

使い方:
    uv run biped-t03 runs/<run_id>                       # nominal と randomized
    uv run biped-t03 runs/<run_id> --condition nominal
    uv run biped-t03 runs/<run_id> --model-file checkpoints/ppo_10000000_steps.zip
    uv run biped-t03 --zero-policy --condition nominal --out runs/standing.json  # 直立の参考値
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import numpy as np

from biped.envs.biped_walk import (
    ENV_PRESETS,
    BipedEnvConfig,
    BipedWalkEnv,
    preset_config,
)
from biped.evaluate import default_eval_seed, seeds_overlap
from biped.model import LEG_JOINT_NAMES
from biped.runmeta import environment_info, git_state, now_iso

CONDITIONS = ("nominal", "randomized")
EPISODES = 10
EPISODE_SECONDS = 10.0
COMMAND_VX = 0.2  # 【暫定】
MIN_DISTANCE_M = 1.0
MIN_SUCCESSES = 8
CONTACT_THRESHOLD_N = 10.0  # 【暫定】
MIN_SWING_CYCLES = 3  # 【暫定】
GATE_STEPS = 50_000_000
GATE_SECONDS = 24 * 3600.0
PROVISIONAL_NOTE = (
    "指令速度・接地力の閾値は【暫定】、合否に使うランダム化条件は【提案】。"
    "試験仕様 1.2 により、書き戻し・承認まで総合判定は保留とする"
)
DEFAULT_ENV_ID = "BipedWalk-v0"
INIT_DEVIATION = (
    "流用元 MJCF に keyframe が無いため、環境の reset の初期姿勢"
    "（全関節 0 rad＋微小乱数、胴体高さ 0.195 m）を使った"
)
INIT_DEVIATION_REFERENCE = (
    "流用元 MJCF に keyframe が無いため、環境の reset の初期姿勢"
    "（参照歩容の初期位相の姿勢＋微小乱数、脚を曲げた分だけ胴体を下げる）を使った"
)

Policy = Callable[[np.ndarray], np.ndarray]


def t03_env_config(condition: str, env_id: str = DEFAULT_ENV_ID) -> BipedEnvConfig:
    """T03 の条件の環境設定。env_id の登録設定（参照モーション等）に重ねる。"""
    if condition not in CONDITIONS:
        raise ValueError(f"condition must be one of {CONDITIONS}")
    return preset_config(
        env_id,
        episode_seconds=EPISODE_SECONDS,
        command_vx_range=(COMMAND_VX, COMMAND_VX),
        randomize=condition == "randomized",
    )


def criteria_met(n_episodes: int, successes: int) -> bool | None:
    """F04 の「10 試行中 8 回以上」。試行数が 10 以外のときは判定しない（None）。"""
    if n_episodes != EPISODES:
        return None
    return bool(successes >= MIN_SUCCESSES)


def count_steps(
    foot_force: np.ndarray,
    threshold: float = CONTACT_THRESHOLD_N,
    min_swing: int = MIN_SWING_CYCLES,
) -> int:
    """歩数を数える（試験仕様 T03-b の定義）。

    足ごとに、接地力が閾値を超えている状態から、閾値以下が ``min_swing`` 制御周期
    以上続き、再び超えた時点で 1 歩とする。左右の合計を返す。
    ``foot_force`` は形状 (T, 2) の、制御周期ごとの左右の接地力 [N]。
    """
    forces = np.asarray(foot_force, dtype=np.float64)
    if forces.ndim != 2 or forces.shape[1] != 2:
        raise ValueError("foot_force must have shape (T, 2)")
    if min_swing <= 0:
        raise ValueError("min_swing must be positive")
    steps = 0
    for side in (0, 1):
        was_loaded = False
        swing = 0
        for value in forces[:, side]:
            loaded = value > threshold
            if loaded:
                if was_loaded and swing >= min_swing:
                    steps += 1
                was_loaded = True
                swing = 0
            elif was_loaded:
                swing += 1
    return steps


def heading_displacement(
    start_xy: np.ndarray, end_xy: np.ndarray, yaw: float
) -> tuple[float, float]:
    """初期の正面方向（yaw）への変位と、直交方向の変位の絶対値を返す。"""
    delta = np.asarray(end_xy, dtype=np.float64) - np.asarray(start_xy, np.float64)
    forward = math.cos(yaw) * delta[0] + math.sin(yaw) * delta[1]
    lateral = -math.sin(yaw) * delta[0] + math.cos(yaw) * delta[1]
    return float(forward), float(abs(lateral))


def _base_yaw(env: BipedWalkEnv) -> float:
    w, x, y, z = env.data.qpos[3:7]
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def run_episode(env: BipedWalkEnv, policy: Policy, seed: int) -> dict:
    obs, _ = env.reset(seed=seed)
    start_xy = env.data.qpos[:2].copy()
    yaw = _base_yaw(env)
    forces, sq_means, abs_maxes = [], [], []
    motor_sq_means, motor_abs_maxes = [], []
    terminated = truncated = False
    info: dict = {}
    steps = 0
    while not (terminated or truncated):
        action = policy(obs)
        obs, _, terminated, truncated, info = env.step(action)
        forces.append(info["foot_force"])
        sq_means.append(info["actuator_force_sq_mean"])
        abs_maxes.append(info["actuator_force_abs_max"])
        motor_sq_means.append(info["motor_torque_sq_mean"])
        motor_abs_maxes.append(info["motor_torque_abs_max"])
        steps += 1
    duration = steps * env.dt
    forward, lateral = heading_displacement(start_xy, env.data.qpos[:2], yaw)
    if info.get("diverged"):
        reason = "diverged"
    elif terminated:
        reason = "fell"
    else:
        reason = "time_limit"
    fell = bool(terminated)
    completed = bool(truncated) and duration >= EPISODE_SECONDS - 1e-9
    sq = np.asarray(sq_means)
    motor_sq = np.asarray(motor_sq_means)
    return {
        "seed": seed,
        "steps": steps,
        "duration_sec": duration,
        "distance_m": forward,
        "velocity_mps": forward / duration if duration > 0 else 0.0,
        "walk_steps": count_steps(np.asarray(forces)),
        "lateral_m": lateral,
        "end_reason": reason,
        "fell": fell,
        "success": bool(completed and not fell and forward >= MIN_DISTANCE_M),
        # 関節ごとの、物理ステップ単位の RMS とピーク（N·m）。torque は
        # actuator_force（出力の飽和の指標）、motor_torque は電流相当（ADR-0018）。
        "torque_rms_nm": np.sqrt(sq.mean(axis=0)).tolist(),
        "torque_peak_nm": np.max(np.asarray(abs_maxes), axis=0).tolist(),
        "_torque_sq_sum": sq.sum(axis=0),
        "motor_torque_rms_nm": np.sqrt(motor_sq.mean(axis=0)).tolist(),
        "motor_torque_peak_nm": np.max(np.asarray(motor_abs_maxes), axis=0).tolist(),
        "_motor_torque_sq_sum": motor_sq.sum(axis=0),
    }


def torque_summary(episodes: list[dict], prefix: str = "torque") -> dict:
    """全試行を通した関節ごとの RMS・ピークと、試行ごとの RMS の最大。

    prefix は ``torque``（actuator_force）か ``motor_torque``（電流相当）。
    """
    total_sq = sum(e[f"_{prefix}_sq_sum"] for e in episodes)
    total_steps = sum(e["steps"] for e in episodes)
    rms_all = np.sqrt(total_sq / total_steps)
    rms_worst = np.max([e[f"{prefix}_rms_nm"] for e in episodes], axis=0)
    peak = np.max([e[f"{prefix}_peak_nm"] for e in episodes], axis=0)
    return {
        name: {
            "rms_nm": float(rms_all[i]),
            "rms_worst_episode_nm": float(rms_worst[i]),
            "peak_nm": float(peak[i]),
        }
        for i, name in enumerate(LEG_JOINT_NAMES)
    }


def training_gate(metadata: dict | None) -> dict:
    """判断ゲート（50M ステップまたは 24 時間）に学習が達したかどうか。"""
    if not metadata:
        return {"num_timesteps": None, "elapsed_sec": None, "reached": None}
    steps = metadata.get("num_timesteps")
    elapsed = metadata.get("elapsed_sec")
    reached = None
    if steps is not None or elapsed is not None:
        reached = bool((steps or 0) >= GATE_STEPS or (elapsed or 0.0) >= GATE_SECONDS)
    return {"num_timesteps": steps, "elapsed_sec": elapsed, "reached": reached}


def evaluate_t03(
    policy: Policy,
    condition: str,
    eval_seed: int,
    n_episodes: int = EPISODES,
    env_id: str = DEFAULT_ENV_ID,
) -> dict:
    if n_episodes <= 0:
        raise ValueError("n_episodes must be positive")
    config = t03_env_config(condition, env_id)
    env = BipedWalkEnv(config)
    try:
        episodes = [run_episode(env, policy, eval_seed + i) for i in range(n_episodes)]
    finally:
        env.close()
    torques = torque_summary(episodes)
    motor_torques = torque_summary(episodes, "motor_torque")
    for e in episodes:
        del e["_torque_sq_sum"]
        del e["_motor_torque_sq_sum"]
    successes = sum(e["success"] for e in episodes)
    return {
        "condition": condition,
        "env_id": env_id,
        "eval_seed": eval_seed,
        "n_episodes": n_episodes,
        "env_config": {
            "episode_seconds": config.episode_seconds,
            "command_vx": COMMAND_VX,
            "randomize": config.randomize,
            "init_joint_noise": config.init_joint_noise,
            "init_base_height": config.init_base_height,
            "mass_scale": config.mass_scale,
            "friction_scale": config.friction_scale,
            "kp_scale": config.kp_scale,
            "max_delay_steps": config.max_delay_steps,
            "gait_period_sec": config.gait_period_sec,
            "reference": None if config.reference is None else asdict(config.reference),
            "w_imitate": config.w_imitate,
            "residual_scale": config.residual_scale,
        },
        "criteria": {
            "min_successes": MIN_SUCCESSES,
            "episode_seconds": EPISODE_SECONDS,
            "min_distance_m": MIN_DISTANCE_M,
            "contact_threshold_n": CONTACT_THRESHOLD_N,
            "min_swing_cycles": MIN_SWING_CYCLES,
        },
        "successes": successes,
        "criteria_met": criteria_met(n_episodes, successes),
        "verdict": "pending",
        "verdict_note": PROVISIONAL_NOTE,
        "deviations": [
            INIT_DEVIATION if config.reference is None else INIT_DEVIATION_REFERENCE
        ],
        "summary": {
            "fall_rate": float(np.mean([e["fell"] for e in episodes])),
            "distance_m_mean": float(np.mean([e["distance_m"] for e in episodes])),
            "velocity_mps_mean": float(np.mean([e["velocity_mps"] for e in episodes])),
            "walk_steps_mean": float(np.mean([e["walk_steps"] for e in episodes])),
            "lateral_m_mean": float(np.mean([e["lateral_m"] for e in episodes])),
        },
        # torque は actuator_force（出力の飽和の指標）、motor_torque は電流相当で
        # 部品確定ゲートの判定に使う（ADR-0018、biped-torque）。
        "torque": torques,
        "motor_torque": motor_torques,
        "episodes": episodes,
    }


def _load_json(path: Path) -> dict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def zero_policy(_obs: np.ndarray) -> np.ndarray:
    return np.zeros(10, dtype=np.float32)


def _write(path: Path, result: dict) -> None:
    path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def run_for_model(
    run_dir: Path,
    conditions: tuple[str, ...] = CONDITIONS,
    n_episodes: int = EPISODES,
    eval_seed: int | None = None,
    model_file: str = "model.zip",
) -> dict[str, dict]:
    """runs/<run_id> の方策を評価し、t03_<condition>.json に保存する。"""
    from stable_baselines3 import PPO

    run_dir = Path(run_dir)
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    env_id = config.get("env_id")
    if env_id not in ENV_PRESETS:
        raise ValueError(f"T03 evaluates biped runs only ({', '.join(ENV_PRESETS)})")
    train_seed = int(config["seed"])
    n_envs = int(config.get("n_envs", 1))
    if eval_seed is None:
        eval_seed = default_eval_seed(train_seed, n_envs)
    if seeds_overlap(train_seed, n_envs, eval_seed, n_episodes):
        raise ValueError("evaluation seeds overlap training seeds")
    model = PPO.load(run_dir / model_file, device="cpu")

    def policy(obs: np.ndarray) -> np.ndarray:
        action, _ = model.predict(obs, deterministic=True)
        return action

    metadata = _load_json(run_dir / "metadata.json")
    results = {}
    for condition in conditions:
        result = evaluate_t03(policy, condition, eval_seed, n_episodes, env_id)
        gate = training_gate(metadata)
        result.update(
            run_id=run_dir.name,
            model_file=model_file,
            policy="ppo",
            deterministic=True,
            train_seed=train_seed,
            n_envs=n_envs,
            train_status=(metadata or {}).get("status"),
            training_gate=gate,
            # 試行数が足りず基準を判定していない場合は、再設計の要否も判定しない。
            redesign_needed=(
                None
                if result["criteria_met"] is None or gate["reached"] is None
                else bool(gate["reached"] and not result["criteria_met"])
            ),
            evaluated_at=now_iso(),
            git=git_state(),
            environment=environment_info(),
        )
        _write(run_dir / f"t03_{condition}.json", result)
        results[condition] = result
    return results


def run_zero_policy(
    out: Path,
    condition: str = "nominal",
    n_episodes: int = EPISODES,
    seed: int = 0,
    env_id: str = DEFAULT_ENV_ID,
) -> dict:
    """行動 0 の参考値。T03 の合否には使わない。

    BipedWalk-v0・BipedImitate-v0 では直立（全関節 0 rad）を保つ指令、
    BipedImitateResidual-v0 では参照歩容の開ループ再生になる。
    """
    result = evaluate_t03(zero_policy, condition, seed, n_episodes, env_id)
    residual = ENV_PRESETS[env_id].get("residual_scale") is not None
    what = "参照歩容の開ループ再生" if residual else "直立を保つ指令"
    result.update(
        policy="zero",
        note=f"行動 0（{what}）での参考値。学習した方策ではなく、T03 の合否に使わない",
        evaluated_at=now_iso(),
        git=git_state(),
        environment=environment_info(),
    )
    _write(Path(out), result)
    return result


def _print(result: dict) -> None:
    s = result["summary"]
    print(f"env          : {result['env_id']}")
    print(f"condition    : {result['condition']}")
    print(f"successes    : {result['successes']}/{result['n_episodes']}")
    print(f"criteria met : {result['criteria_met']} (verdict: {result['verdict']})")
    print(f"fall rate    : {s['fall_rate']:.0%}")
    print(f"distance     : {s['distance_m_mean']:.2f} m (mean)")
    print(f"walk steps   : {s['walk_steps_mean']:.1f} (mean)")
    print(f"lateral      : {s['lateral_m_mean']:.3f} m (mean)")
    gate = result.get("training_gate")
    if gate is not None:
        print(
            f"gate reached : {gate['reached']} (redesign: {result['redesign_needed']})"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="T03-b virtual walking evaluation")
    parser.add_argument("run_dir", type=Path, nargs="?", help="runs/<run_id>")
    parser.add_argument("--condition", choices=(*CONDITIONS, "both"), default="both")
    parser.add_argument("--episodes", type=int, default=EPISODES)
    parser.add_argument("--eval-seed", type=int, default=None)
    parser.add_argument(
        "--zero-policy",
        action="store_true",
        help="evaluate the zero action (standing reference) instead of a model",
    )
    parser.add_argument("--out", type=Path, help="output path for --zero-policy")
    parser.add_argument(
        "--env",
        choices=tuple(ENV_PRESETS),
        default=DEFAULT_ENV_ID,
        help="env for --zero-policy (a run uses the env_id in its config.json)",
    )
    parser.add_argument(
        "--model-file",
        default="model.zip",
        help="policy file relative to run_dir (e.g. checkpoints/ppo_10000000_steps.zip)",
    )
    args = parser.parse_args(argv)
    conditions = CONDITIONS if args.condition == "both" else (args.condition,)

    if args.zero_policy:
        if args.out is None or args.run_dir is not None:
            parser.error("--zero-policy needs --out and no run_dir")
        if len(conditions) != 1:
            parser.error("--zero-policy needs a single --condition")
        seed = 0 if args.eval_seed is None else args.eval_seed
        _print(run_zero_policy(args.out, conditions[0], args.episodes, seed, args.env))
        return 0
    if args.run_dir is None:
        parser.error("run_dir is required")
    results = run_for_model(
        args.run_dir, conditions, args.episodes, args.eval_seed, args.model_file
    )
    for result in results.values():
        _print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
