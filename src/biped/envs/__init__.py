"""Gymnasium 環境の登録（Issue #40）。import するだけで BipedWalk-v0 が使える。"""

import gymnasium as gym

ENV_ID = "BipedWalk-v0"

if ENV_ID not in gym.registry:
    gym.register(id=ENV_ID, entry_point="biped.envs.biped_walk:BipedWalkEnv")
