
# 二足歩行ロボット開発プロジェクト

## プロジェクトの目的

個人開発で下半身型の二足歩行ロボットを製作し、
強化学習による自律歩行を実現する。

## 設計書

- 要件定義書: @docs/requirements/biped_requirements.md
- 基本設計書: @docs/design/biped_basic_design.md

## 開発環境

- PC: GMKtec NucBox K6
- CPU: Ryzen 7 7840HS
- RAM: 16GB
- SSD: 1TB
- OS: Windows 11 / WSL2 Ubuntu
- NVIDIA GPUなし
- Python / uv（学習・シミュレーション）
- Rust / cargo（Pi 上の実機ランタイム。ADR-0013）
- MuJoCo / Gymnasium
- Stable-Baselines3 / PPO

## 制約条件

- 初期開発予算は10万円以内とする。
- 当面はPCへの追加投資を行わない。
- CPUによる強化学習を前提とする。
- 3Dプリントは外注を前提とする。
- 安全性を優先する。

## 開発ルール

- 実装前に要件定義書と基本設計書を確認する。
- 設計書と実装の整合性を維持する。
- 不明点や設計上の矛盾は指摘する。
- 重要な設計変更はユーザーの承認を得る。
- 技術選定や設計判断はADRとして記録する。
- 実装とテストをセットで作成する。
- 検証していない結果を成功として扱わない。
- 過剰な設計や不要な依存関係を避ける。
- 実機の駆動試験はユーザーの承認を得て実施する。

## 開発フェーズ

1. 要件定義・基本設計のレビュー
2. 詳細設計・開発計画の作成
3. MuJoCoの環境構築
4. 既存モデルによる強化学習
5. 独自ロボットのシミュレーション
6. 機構・電気設計
7. 実機製作
8. Sim-to-Real
9. 総合試験

## ドキュメント管理

- docs/requirements/biped_requirements.md・docs/design/biped_basic_design.md: 要件定義書・基本設計書（最上位文書）
- docs/requirements: 要件管理（要件の詳細化・変更履歴）
- docs/design: 詳細設計
- docs/adr: 設計判断記録。`0000-template.md` を複製し、連番で作成する
- docs/research: 技術調査
- docs/test: 試験仕様・結果
- docs/bom: 部品・費用管理
- docs/wbs.md: 作業分解（構造、フェーズの完了条件、フェーズ単位の参考見積、Issue番号。タスクごとの状態・見積はIssueで管理）
- docs/development_process.md: 開発プロセス（Issue・PR・レビュー・ラベル・マイルストーン）
- .claude/agents: 専門家サブエージェント定義
- AGENTS.md: Codex など CLAUDE.md を読まないエージェント向けの入口。本書を参照させ、内容は複製しない

ディレクトリは必要になった時点で作成する。

## サブエージェント

- 導入方針は ADR-0002 に従い、開発フェーズに合わせて段階的に追加する。
- 現在: safety-reviewer（安全レビュー）、researcher（技術調査）。
- 安全停止・電源・通信断・可動域・試験手順に関わる変更は safety-reviewer でレビューする。
- サブエージェントの出力は参考意見とし、メインのエージェントが統合する。重要な判断はユーザーの承認を得てADRに記録する。
- 実機駆動の許可・電源操作はサブエージェントに委任しない。
- 定型の手順はサブエージェントではなく skills として作成する。

## 開発プロセス

詳細は docs/development_process.md と ADR-0011 に従う。

- タスクは GitHub Issues、開発フェーズは Milestones、進捗は GitHub Projects で管理する。WBSと二重管理しない。
- 原則として Issue 単位でブランチと PR を作成し、PR 本文に `Closes #番号` を書く。
- Issue には目的、関連要件ID、関連ADR、実施内容、完了条件、依存関係、見積工数（人間・AI・計算機）を書く。
- 実行区分をラベルで示す: `exec:ai`（AI完結）、`exec:human`（人間の判断・作業）、`exec:hardware`（実機作業）。
- PR 作成前にローカルで `uv run ruff check`、`uv run ruff format --check`、`uv run pytest` を通す（Python プロジェクト作成後）。`runtime/`（Rust）を変更した場合は、`runtime/` で `cargo fmt --check`、`cargo clippy -- -D warnings`、`cargo test` も通す。
- PR 本文は簡潔に書く（書き方は .github/pull_request_template.md の注釈に従う）。
- CodeRabbit の指摘は根拠に照らして評価する。妥当なものは修正してスレッドに返信し、採用しないものはスレッドで理由を返信して PR 本文に要約を残す。設計変更を伴う指摘はユーザーに判断を仰ぐ。
- PR のマージ、レビュースレッドの解決、実機の駆動試験、電源操作、Raspberry Pi へのデプロイ（ssh・scp を含む）とランタイムの起動は行わない。人間が行う（ADR-0013）。
- `exec:hardware` の作業では手順書・試験仕様・コードの作成までを行い、駆動試験はユーザーの承認後に人間が実施する。
- GitHub の操作は gh CLI を優先する。ラベル・マイルストーン・Projects・ブランチ保護の変更と Issue の一括登録は、事前にユーザーの承認を得る。

## コミュニケーション

- ドキュメントと説明は日本語とする。
- ソースコードの識別子は英語とする。
- 事実、推測、未検証事項を区別する。
