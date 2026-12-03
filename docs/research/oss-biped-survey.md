# オープンソース二足ロボット調査

- 日付：2026-12-03
- 目的：既存成果のうち、ハードウェア・モデル・学習・実機ランタイムで再利用できるものを評価する
- 注意：一次ソース（GitHubの本家リポジトリ）の一部は未確認で、ミラーや解説記事から得た情報を含む。流用前にライセンスと最新の内容を本家で確認すること【未検証】

## 比較表

| プロジェクト | 規模・構成【事実】 | 費用 | ライセンス | 再利用性 |
|---|---|---|---|---|
| Open Duck Mini v2 | 高さ約42cm。Feetech STS3215、Raspberry Pi Zero 2W、IMU | 本プロジェクトと同水準【推定】 | Apache-2.0（本家READMEで要確認） | **高** |
| ToddlerBot | 全身3Dプリント、市販モーター、学習基盤つき | 6,000ドル未満 | MIT | 中（手法） |
| Berkeley Humanoid Lite | 約1m・16kg、BLDC＋3Dプリントのサイクロイド減速機 | 5,000ドル未満 | OSS（要確認） | 低〜中（手法） |
| MuJoCo Menagerie / Playground | MJCFモデル集、MJXベースの学習タスク | 無償 | Apache-2.0等（モデルごと） | 中（中間題材） |

## 個別評価

### Open Duck Mini v2
- 構成：Onshape → onshape-to-robot → URDF → MJCF。RL学習は Open_Duck_Playground（MuJoCo Playground / MJX）、平地で3億ステップ。実機ランタイムは Open_Duck_Mini_Runtime（Pi Zero 2W）【事実】
- 再利用候補：
  - STS3215 のアクチュエータモデルと同定手法
  - 参照モーション生成と、観測・行動の設計
  - 実機ランタイムの構成（推論ループ、IMU処理）
  - 脚の機構寸法（出発点として）
- 制約：学習コードはGPU（JAX/MJX）前提で、本プロジェクトのCPU+SB3環境へは移植が要る。脚は片脚5自由度（股ヨー・ロール・ピッチ、膝、足首ピッチ）＋頭部と推定【未検証：本家で確認】。12自由度要件との差は ADR-0004 で扱う。

### ToddlerBot（Stanford, CoRL 2025）
- 再利用候補：モーターsysIDの手順、CADとMJCFの同期手法、ソフトウェア構成。
- 制約：ハード費用が予算の約8倍。使用モーターの型番は論文本文で確認していない【未検証】。

### Berkeley Humanoid Lite
- 再利用候補：学習とデプロイのパイプライン設計、3Dプリント部品の強度設計の考え方。
- 制約：規模・費用とも対象外。

### MuJoCo Menagerie / Playground
- フェーズ4で、Walker2d（2D）と独自3Dモデルの間に挟む中間題材として、既存の小型ヒューマノイドMJCF（例：Robotis OP3）が使える可能性がある【推定：収録状況は要確認】。

### Feetech SDK / LeRobot の motors 実装
- STS3215用のPythonドライバー実装。実機ホストの通信層の参考になる【推定：要確認】。ただし本設計ではサーボバスはMCU側が扱うため、主にプロトコル理解とsysID試験に使う。

## 推奨

1. ハードウェアの独自性はリンク長と外装にとどめ、Open Duck Mini の脚構成とアクチュエータモデルを出発点にする。
2. 学習は本プロジェクトの方針（MuJoCo + SB3 PPO / CPU）を維持し、Open Duck の観測・報酬設計を参考に移植する。
3. 流用するファイルにはライセンス表記（NOTICE）を残し、出典を記録する（ADR-0009）。

## 出典
- https://awesome.ecosyste.ms/projects/github.com%2Fapirrone%2FOpen_Duck_Mini
- https://gitee.com/ncnynl/Open_Duck_Playground
- https://dev.to/frankfu/understanding-reinforcement-learning-through-openduck-1if0
- https://hackaday.com/2025/04/05/disneys-bipedal-bdx-series-droid-gets-the-diy-treatment
- https://arxiv.org/abs/2502.00893 , https://toddlerbot.github.io
- https://arxiv.org/html/2504.17249v1
- https://arxiv.org/html/2502.08844v1
