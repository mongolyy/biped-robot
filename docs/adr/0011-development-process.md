# ADR-0011 GitHub中心の開発プロセスとCodeRabbitによる独立レビュー

- 状態：Accepted（運用実績に基づく。2026-12-13 の ADR 整理の PR のマージで確認）
- 日付：2026-12-03
- 関連：N05、F08、基本設計書 4章「開発プロセス」、CLAUDE.md「開発プロセス」、[docs/development_process.md](../development_process.md)、ADR-0002、#5

## 状況
- 【事実】タスク管理、レビュー体制、CIを整える必要があった。
- 【事実】ユーザーの方針として、タスク管理は GitHub Issues / Milestones / Projects、レビューは CodeRabbit を使い、Linear は当面導入しない。
- 【推定】個人開発では、ツールを増やすほど記録の二重化と保守負担が増える。

## 決定
GitHub に集約する（Issues / Milestones / Projects + CodeRabbit + Actions）。詳細は docs/development_process.md に定める。要点：

- タスクの正本は GitHub Issues。docs/wbs.md は作業分解の構造、フェーズの完了条件、フェーズ単位の参考見積、Issue 番号を持ち、タスクごとの状態・見積は持たない。
- 開発フェーズは Milestone、進捗は GitHub Projects で管理する。
- 原則として Issue 単位でブランチと PR を作成する。
- 役割分担：Claude Code が設計・実装・テスト・PR作成、CodeRabbit が独立レビュー、人間が最終承認とマージ。
- CodeRabbit の指摘は Claude Code が評価し、妥当なものは修正、採用しないものは理由を PR に記録する。CodeRabbit にはコードを書き換えさせず、自動承認もさせない。
- GitHub Actions で ruff と pytest を実行する。Pi のランタイムのディレクトリを作る PR で mypy を加える（ADR-0015）。
- 実機の駆動試験は人間の承認を必須とする。
- GitHub の操作は gh CLI を優先する。ラベル・マイルストーン・Projects・ブランチ保護の変更は、ユーザーの承認後に行う。

理由：
- 要件・設計・ADR・試験結果と同じリポジトリでタスクとレビュー記録を管理でき、F08（再現性）の紐付けがしやすい。
- 実装者とレビュー者を分けることで、同じモデルの自己レビューより見落としを減らせる見込み【推定】。

## 代替案
- Linear でタスク管理し GitHub はコードのみ：Issue と WBS の二重管理になりやすく、ツールが増える。
- docs/wbs.md だけで管理：PR との紐付けや進捗の可視化ができない。

## 結果
- `.coderabbit.yaml`、`.github/workflows/ci.yml`、Issue・PR テンプレートを置いている。CodeRabbit がリポジトリの設定を読むこと（#5）、CI が main で成功することを確認した。
- 未検証：CodeRabbit のプランで使える機能（pre-merge checks 等）、GitHub Projects の自動化の挙動。
- 見直し条件：運用の手間が見合わなくなった場合。CodeRabbit 設定スキーマ V2 で不足が出た場合は V3 への移行を検討する。

## 出典
- https://docs.coderabbit.ai/configuration/file
- https://docs.coderabbit.ai/reference/configuration
