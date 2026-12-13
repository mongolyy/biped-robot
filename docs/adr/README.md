# ADR（Architecture Decision Records）

技術選定と設計判断を記録する。形式は ADR-0001 を参照。

| 番号 | タイトル | 状態 |
|---|---|---|
| 0001 | ADRの運用 | Accepted |
| 0002 | 専門家サブエージェントの段階導入 | Accepted |
| 0003 | シミュレーターと強化学習ライブラリ（MuJoCo + SB3 PPO / CPU） | Accepted（2026-12-05、AI 判断・ユーザー委任。P7 の比較は A を保留して簡略化） |
| 0004 | Python 3.12 と uv による依存固定 | Proposed（適用範囲は学習・シミュレーション側と Pi のランタイム。ADR-0015） |
| 0005 | 自由度構成（12 vs 10） | Accepted（P3 承認、2026-12-04） |
| 0006 | MCUを周期の主とするUSBシリアル通信 | Proposed（P6条件付き承認済み。置き換え予定、T04・T05で確定） |
| 0007 | 実機ホストのOS（Windowsネイティブ） | Proposed（P6条件付き承認済み。置き換え予定、T04・T05で確定） |
| 0008 | 安全停止カテゴリと非常停止回路 | Accepted（P1 承認、2026-12-04） |
| 0009 | サーボ候補（STS3215）と部品確定ゲート | Proposed（M7 承認済み。電圧版は 7.4V 版に決定〔2026-12-04〕） |
| 0010 | OSS資産の再利用方針 | Accepted（条件付き） |
| 0011 | GitHub中心の開発プロセスとCodeRabbitによる独立レビュー | Proposed |
| 0012 | TAKTによる自律開発基盤の採用 | Proposed（PoC前） |
| 0013 | Pi 上の実機ランタイムを Rust で実装する | Superseded by 0015（2026-12-07） |
| 0014 | watchdog の遮断時間 W2 の決め方とサーボ電源の電圧入力 | Accepted（2026-12-06、ユーザー承認） |
| 0015 | Pi 上の実機ランタイムを Python で実装する（ADR-0013 の置き換え） | Accepted（2026-12-07、ユーザー承認） |
| 0016 | 自機モデルのサーボの力の上限を 7.4V 版ストールにする | Accepted（2026-12-12、ユーザー承認） |
| 0017 | 歩行の学習に参照モーションと模倣報酬を導入する | Accepted（2026-12-13、ユーザー承認） |

状態：Proposed → Accepted / Rejected → （置き換え時）Superseded by NNNN
