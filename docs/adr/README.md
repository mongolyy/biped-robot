# ADR（Architecture Decision Records）

技術選定と設計判断を記録する。運用は ADR-0001、書式は `0000-template.md` に従う。

- 各 ADR の本文には現在有効な決定だけを書く。経緯は git の履歴と PR を参照する。
- 下の表の「現行の決定」の列を読めば、現在の前提が分かるようにする。

| 番号 | タイトル | 状態 | 現行の決定 |
|---|---|---|---|
| 0001 | ADRの運用 | Accepted | 1判断1ファイル。本文は現行の決定だけ。判断が変われば新ADRで置き換える |
| 0002 | 専門家サブエージェントの段階導入 | Accepted | 現在は safety-reviewer と researcher。他はフェーズに合わせて追加 |
| 0003 | シミュレーターと強化学習ライブラリ | Accepted | MuJoCo（CPU）＋ Gymnasium ＋ SB3 PPO、自前環境。Playground は保留 |
| 0004 | Python 3.12 と uv による依存固定 | Accepted | Python 3.12、uv.lock で固定。Pi のランタイムも同じ |
| 0005 | 自由度構成（12 vs 10） | Accepted | 左右各5自由度の10自由度（Open Duck Mini v2 の脚構成） |
| 0006 | MCUを周期の主とするUSBシリアル通信 | Superseded（P6） | （Pi が周期の主。ESP32 は採用しない。T04・T05 で確定し、50Hz が不合格なら新しい ADR で判断し直す） |
| 0007 | 実機ホストのOS（Windowsネイティブ） | Superseded（P6） | （実機ホストはオンボードの Pi Zero 2W。T04・T05 で確定） |
| 0008 | 安全停止カテゴリと非常停止回路 | Accepted | Cat0 電源遮断／Cat1 0.5秒以内にトルクOFF／Cat2 姿勢保持。起動時は DISARMED |
| 0009 | サーボ候補（STS3215 7.4V 版）と部品確定ゲート | Proposed | STS3215 7.4V 版。トルク RMS ≦ ストールの1/3（暫定）、ピーク ≦ 70% などのゲートで確定 |
| 0010 | OSS資産の再利用方針 | Accepted（条件付き） | Open Duck の資産を優先。ライセンス未確認のものは参照と実行評価のみ |
| 0011 | GitHub中心の開発プロセスとCodeRabbitによる独立レビュー | Accepted | Issues／Milestones／Projects、CodeRabbit レビュー、マージは人間 |
| 0012 | （欠番。TAKT による自律開発基盤の提案。未着手のため削除） | — | — |
| 0013 | Pi 上の実機ランタイムを Rust で実装する | Superseded by 0015 | — |
| 0014 | watchdog の遮断時間 W2 の決め方とサーボ電源の電圧入力 | Accepted | W2 は試験前の決定測定で確定（上限 暫定200 ms）。サーボ電源の電圧を直接読む入力を設ける |
| 0015 | Pi 上の実機ランタイムを Python で実装する | Accepted | Python、安全監督と制御の2プロセス、学習と共通のモジュール、mypy strict |
| 0016 | 自機モデルのサーボの力の上限を 7.4V 版ストールにする | Accepted | 脚の position アクチュエータの力の上限を ±1.912 N·m に上書き |
| 0017 | 歩行の学習に参照モーションと模倣報酬を導入する | Accepted | 自前の歩容生成器の参照＋模倣報酬。残差行動は比較して決める |
| 0018 | サーボモデルの damping を BAM m6 にそろえ、ゲートのトルクを電流相当で測る | Accepted | 脚の damping を 0.619 に上書き。ゲートは電流相当 `actuator_force − 0.591·ω` で判定。T08 まで暫定 |
| 0019 | [会話と動作のプレビューを PC に限定する](0019-muse-preview.md) | Proposed | Muse Spark の提案は確認後に画面上でのみ再生 |
| 0020 | [固定頭部に会話モニターを組み込む](0020-head-display.md) | Proposed | 正面に表示専用の液晶を固定し、脚の10自由度を維持 |

状態：Proposed → Accepted / Rejected（ファイルは削除し欠番にする） → （置き換え時）Superseded by NNNN。ADR 以外の承認（変更提案）で置き換えた場合は Superseded（提案ID）（ADR-0001 の例外）
