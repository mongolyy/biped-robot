"""Gymnasium 環境の登録（Issue #40・#82）。import するだけで使える。

- BipedWalk-v0：参照モーションなし（報酬設計だけ）
- BipedImitate-v0：模倣報酬あり、行動は関節の目標角（ADR-0017 の比較の「模倣のみ」）
- BipedImitateResidual-v0：模倣報酬あり、行動は参照のまわりの残差（「模倣＋残差」）
"""

import gymnasium as gym

from biped.envs.biped_walk import ENV_PRESETS, env_factory

ENV_ID = "BipedWalk-v0"
ENV_IDS = tuple(ENV_PRESETS)

for _env_id in ENV_IDS:
    if _env_id not in gym.registry:
        gym.register(id=_env_id, entry_point=env_factory(_env_id))
