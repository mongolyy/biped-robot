# ADR-0003 シミュレーターと強化学習ライブラリ

- 状態：Accepted
- 日付：2026-12-05
- 決定者：Claude Code（ユーザーが「AI 向けのプロセスの判断」として委任。PR のマージで確認）
- 関連：変更提案 P7、Issue #18、[学習基盤の判断材料](../research/2026-12-learning-platform-decision.md)、[測定手順と結果](../test/learning-platform.md)

## 状況
NVIDIA GPUがなく、CPU（Ryzen 7 7840HS、8C16T）だけで学習する。変更提案 P7 は、Open Duck Playground の CPU 実行と SB3 への移植を実測で比べることを求めていた。

## 決定
- MuJoCo（CPU）＋ Gymnasium ＋ Stable-Baselines3 PPO を使い、SubprocVecEnv で並列化する。並列数は T07 の実測で決める。
- 環境の観測・報酬は、Playground の実装を写さず、基本設計 §2 の方針に基づいて自前で設計する。
- P7 の実測比較は行わない。比較の相手（Playground）が下記の理由で本番に使えないためである。SB3 の速度は Walker2d（T07）と自機環境（#40）で測る。

## 代替案
- Isaac Lab / Isaac Gym：NVIDIA GPUが必須。
- MJX / MuJoCo Playground（Open Duck Playground を含む）：公式の対象は GPU/TPU/Apple Silicon で、CPUで速い根拠がない【事実】。Open Duck Playground はライセンスが未確認で、作者への確認も行わないため（ユーザー判断）、ADR-0010 により参照と実行評価にとどまる。
- SAC等のoff-policy手法：サンプル効率は良いが、実績と安定性でPPOを優先する。PPOで行き詰まったら再評価する。

## 結果
- 自機3Dモデルの学習には数千万ステップ、1回あたり数時間〜十数時間かかる見込み【推定】。T07 と #40 で実測し、判断ゲート（[設計レビュー](../research/2026-12-design-review.md) §4）で見直す。
- 見直し条件：Playground のライセンスが明示された場合、または将来GPUを使う場合。

## 出典
https://mujoco.readthedocs.io/en/stable/mjx.html , https://stable-baselines3.readthedocs.io/
