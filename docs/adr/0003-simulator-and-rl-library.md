# ADR-0003 シミュレーターと強化学習ライブラリ

- 状態：Accepted（2026-12-05、AI 判断。ユーザーが「AI 向けのプロセスの判断」として委任。PR のマージで確認）
- 日付：2026-12-03（決定：2026-12-05）
- 決定者：Claude Code（上記の委任による）
- 関連：P7、Issue #18、判断材料 [docs/research/2026-12-learning-platform-decision.md](../research/2026-12-learning-platform-decision.md)

## 状況
NVIDIA GPUがなく、CPU（Ryzen 7 7840HS、8C16T）だけで学習する。

## 決定
MuJoCo（CPU）＋ Gymnasium ＋ Stable-Baselines3 PPO を使い、SubprocVecEnv で8〜12並列にする。

## 代替案
- Isaac Lab / Isaac Gym：NVIDIA GPUが必須のため不採用。
- MJX / MuJoCo Playground（Open Duck Playground を含む）：GPU/TPU向け。CPUで速いという根拠がない【事実：公式の対象はGPU/TPU/Apple Silicon】。Open Duck Playground（R02）はライセンスが未確認で、ユーザーの判断により作者への確認も行わないため、ADR-0010 の範囲（参照と実行評価）にとどまり、本番の学習基盤にできない。再検討するのは、ライセンスが明示された場合、または将来GPUを使う場合に限る。
- SAC等のoff-policy手法：サンプル効率は良いが、PPOのほうが実績・安定性で有利。PPOで行き詰まったら再評価する。

## P7（実測比較）の扱い

P7 は、Playground の CPU 実行と SB3 移植の実測比較を求めていた。比較の相手（A）が本番に使えないため、比較は行わず、A を保留とした（判断材料の資料の案2）。B の実測は Walker2d で行う（#15 は T02、#16 は T07）。自機の 3D 二足環境の速度は、その環境で学習する #40 の実行時に測って記録し、判断ゲートで見直す（#40 の完了条件に速度の記録はまだ無い。追加は Issue 編集になるため、ユーザーの承認を得てから行う）。

Issue #18 の完了条件は「両案の実測値が記録されている」だったが、A を保留としたため、ユーザーの承認を得て「SB3 側の実測値（Walker2d）の記録と、A を保留とする判断の記録」に変更した（2026-12-05）。A の実測は後続作業にしない（再検討の条件は上の「不採用」の節）。環境の観測・報酬は、Playground の実装を写さず、基本設計 §2 の方針に基づいて自前で設計する。

## 結果
- 独自3Dモデルの学習には数千万ステップが必要になる見込みで、1回あたり数時間〜十数時間かかる【推定】。T07で実測し、判断ゲート（レビュー§4）で見直す。

## 出典
https://mujoco.readthedocs.io/en/stable/mjx.html , https://stable-baselines3.readthedocs.io/

## P7 の判断条件

変更提案 P7 は両案の実測比較を求めていたが、2026-12-05 に SB3 PPO を採用し Playground を保留とした（上の「P7（実測比較」の節）。比較は行わない。[測定手順と結果欄](../test/learning-platform.md)には SB3 の NucBox 実測値（Walker2d）だけを記録する。Playground を再検討する条件（ライセンスの明示、将来の GPU 利用）が満たされた場合に、このADRを見直す。
