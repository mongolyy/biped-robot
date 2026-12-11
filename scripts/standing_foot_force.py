"""直立（行動 0）での足裏の接地力の統計（T03 の歩数の閾値の確認用）。

公称条件（T03-b の設定）で seed 0〜9 の 10 試行を 10 秒ずつ実行し、制御周期ごとの
左右の接地力（info["foot_force"]）の平均と、閾値以下だった周期の割合を出す。

使い方:
    uv run python scripts/standing_foot_force.py
"""

import json

import numpy as np

from biped.envs.biped_walk import BipedWalkEnv
from biped.t03 import CONTACT_THRESHOLD_N, t03_env_config


def main() -> None:
    forces = []
    for seed in range(10):
        env = BipedWalkEnv(t03_env_config("nominal"))
        env.reset(seed=seed)
        done = False
        while not done:
            _, _, terminated, truncated, info = env.step(np.zeros(10, dtype=np.float32))
            force = np.asarray(info["foot_force"], dtype=float)
            if not np.all(np.isfinite(force)):
                raise ValueError(f"non-finite foot force (seed {seed}): {force}")
            forces.append(force)
            done = terminated or truncated
        env.close()
    f = np.array(forces)
    result = {
        "threshold_n": CONTACT_THRESHOLD_N,
        "n_cycles": len(f),
        "mean_force_n": {"left": float(f[:, 0].mean()), "right": float(f[:, 1].mean())},
        "fraction_le_threshold": {
            "left": float((f[:, 0] <= CONTACT_THRESHOLD_N).mean()),
            "right": float((f[:, 1] <= CONTACT_THRESHOLD_N).mean()),
        },
    }
    print(json.dumps(result, indent=1, allow_nan=False))


if __name__ == "__main__":
    main()
