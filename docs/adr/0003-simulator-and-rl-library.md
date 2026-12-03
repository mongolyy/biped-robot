# ADR-0003 シミュレーターと強化学習ライブラリ

- 状態：Proposed
- 日付：2026-12-03

## 状況
NVIDIA GPUがなく、CPU（Ryzen 7 7840HS、8C16T）だけで学習する。

## 決定（案）
MuJoCo（CPU）＋ Gymnasium ＋ Stable-Baselines3 PPO を使い、SubprocVecEnv で8〜12並列にする。

## 代替案
- Isaac Lab / Isaac Gym：NVIDIA GPUが必須のため不採用。
- MJX / MuJoCo Playground：GPU/TPU向け。CPUで速いという根拠がない【事実：公式の対象はGPU/TPU/Apple Silicon】。将来GPUを使う場合に再検討する。
- SAC等のoff-policy手法：サンプル効率は良いが、PPOのほうが実績・安定性で有利。PPOで行き詰まったら再評価する。

## 結果
- 独自3Dモデルの学習には数千万ステップが必要になる見込みで、1回あたり数時間〜十数時間かかる【推定】。T07で実測し、判断ゲート（レビュー§4）で見直す。

## 出典
https://mujoco.readthedocs.io/en/stable/mjx.html , https://stable-baselines3.readthedocs.io/

## P7 の判断条件

承認済みの変更提案 P7 に従い、フェーズ4で Open Duck Playground の CPU 学習と SB3 PPO 移植案を比較する。[測定手順と結果欄](../test/learning-platform.md)に NucBox の実測値と移植工数を記録し、オーナーの判断後に採用案と状態を更新する。
