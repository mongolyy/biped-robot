# ADR-0010: GitHub中心の開発プロセスとCodeRabbitによる独立レビュー

- 状態: 提案
- 日付: 2026-12-03
- 決定者:
- 関連要件・設計: N05、F08、基本設計書 4章「開発プロセス」、CLAUDE.md「開発ルール」
- 関連Issue・PR:

## 背景

- 事実: タスク管理ツール、レビュー体制、CIが未整備。docs/wbs.md（版0.1）がタスクごとのチェックボックスと見積を持っている。
- 事実: ユーザーの方針として、タスク管理は GitHub Issues / Milestones / Projects、レビューは CodeRabbit を採用し、Linear は当面導入しない。
- 事実: 基本設計書 4章は Issue 単位の実装、PR での確認、実機動作許可を人間が行うことを定めている。
- 事実: このリポジトリには CodeRabbit がインストール済みで、PR に要約を投稿している（mongolyy/biped-robot#1 で確認）。
- 推測: 個人開発では、ツールを増やすほど記録の二重化と保守負担が増える。
- 未検証: CodeRabbit のプランで使える機能（pre-merge checks 等）。GitHub Projects の自動化の挙動。

## 選択肢

1. GitHub に集約（Issues / Milestones / Projects + CodeRabbit + Actions）: 情報がコードと同じ場所に残り、gh CLI で操作できる。Projects の一部操作は GraphQL が必要。
2. Linear でタスク管理し GitHub はコードのみ: 計画機能は強いが、Issue と WBS の二重管理になりやすく、ツールが増える。
3. docs/wbs.md だけで管理: 最も軽いが、PR との紐付けや進捗の可視化ができない。

## 決定

選択肢1を採用する。詳細は docs/development_process.md に定める。要点は次のとおり。

- タスクの正本は GitHub Issues。docs/wbs.md は作業分解の構造、フェーズの完了条件、フェーズ単位の参考見積、Issue 番号を持ち、タスクごとの状態・見積は持たない。
- 開発フェーズは Milestone、進捗は GitHub Projects で管理する。
- 原則として Issue 単位でブランチと PR を作成する。
- 役割分担: Claude Code が設計・実装・テスト・PR作成、CodeRabbit が独立レビュー、人間が最終承認とマージ。
- CodeRabbit の指摘は Claude Code が評価し、妥当なものは修正、採用しないものは理由を PR に記録する。
- CodeRabbit にはコードを書き換えさせず、自動承認もさせない。
- GitHub Actions で ruff（静的解析）と pytest（自動テスト）を実行する。
- 実機の駆動試験は人間の承認を必須とする。

## 理由

- 要件・設計・ADR・試験結果と同じリポジトリでタスクとレビュー記録を管理でき、F08（再現性）の紐付けがしやすい。
- 実装者（Claude Code）とレビュー者（CodeRabbit）を分けることで、同じモデルの自己レビューより見落としを減らせる見込み（推測）。
- 選択肢2はツールが増え、二重管理を避けるという方針に反する。選択肢3は PR・CI との連携がない。

## 影響

- CLAUDE.md に開発プロセスを追記する。
- docs/wbs.md のタスク行は、Issue 登録時に Issue 番号への参照に置き換える。
- `.coderabbit.yaml`、`.github/workflows/ci.yml`、Issue・PR テンプレートを追加する。
- ラベル・マイルストーン・Projects・ブランチ保護の作成は、ユーザーの承認後に実施する（本ADRの承認とは別）。
- GitHub CLI を優先する。GitHub MCP Server は、gh で足りない操作が繰り返し必要になった時点で導入を検討する。

## 検証方法と結果

- 本PRで CodeRabbit が `.coderabbit.yaml` を読み込むこと: PR 上で `@coderabbitai configuration` を実行し、各値の出所が `Repository YAML` であることを確認する（未検証）。
- CI: 本PR で CI が起動し、pyproject.toml がない状態で Python ジョブが省略されること（未検証）。
- 4週間運用した時点で、手間に見合っているかを振り返り、必要なら本ADRを更新する。

## 失敗事例・メモ

- CodeRabbit 設定スキーマ V3 は GitHub Cloud 向けのオプトイン方式。V2 で不足が出た時点で移行を検討する。
