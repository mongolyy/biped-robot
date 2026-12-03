# ADR（Architecture Decision Records）

技術選定と設計判断を記録する。形式は ADR-0001 を参照。

| 番号 | タイトル | 状態 |
|---|---|---|
| 0001 | ADRの運用 | Accepted |
| 0002 | 専門家サブエージェントの段階導入 | Accepted |
| 0003 | シミュレーターと強化学習ライブラリ（MuJoCo + SB3 PPO / CPU） | Proposed（変更提案P7によりフェーズ4の比較で決定） |
| 0004 | Python 3.12 と uv による依存固定 | Proposed |
| 0005 | 自由度構成（12 vs 10） | Proposed（推奨：10自由度、最終承認待ち） |
| 0006 | MCUを周期の主とするUSBシリアル通信 | Proposed（P6承認時は置き換え） |
| 0007 | 実機ホストのOS（Windowsネイティブ） | Proposed（P6承認時は置き換え） |
| 0008 | 安全停止カテゴリと非常停止回路 | Proposed |
| 0009 | サーボ候補（STS3215）と部品確定ゲート | Proposed |
| 0010 | OSS資産の再利用方針 | Accepted（条件付き） |
| 0011 | GitHub中心の開発プロセスとCodeRabbitによる独立レビュー | Proposed |
| 0012 | TAKTによる自律開発基盤の採用 | Proposed（PoC前） |

状態：Proposed → Accepted / Rejected → （置き換え時）Superseded by NNNN
