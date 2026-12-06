# 開発プロセス

状態: 提案（ADR-0011）｜2026年12月3日

個人開発向けの軽量な運用とする。手間に見合わない管理は追加しない。

## 1. 管理対象と置き場所

| 対象 | 置き場所 | 備考 |
|------|----------|------|
| 要件定義書・設計書・ADR・試験結果 | リポジトリ内 Markdown（docs/） | 正本 |
| 実行タスク | GitHub Issues | タスクの正本 |
| 開発フェーズ | GitHub Milestones | フェーズ1〜9 |
| 進捗 | GitHub Projects | Issue と PR を一覧する |
| 作業分解（WBS） | docs/wbs.md | 構造、フェーズの完了条件、フェーズ単位の参考見積、Issue 番号。タスクごとの状態・見積は書かない |

二重管理を避けるため、タスクごとの状態・見積・依存関係は Issue だけに書く。docs/wbs.md の各タスク行は Issue 番号への参照とし、チェックボックスや工数は Issue 側で管理する。フェーズ全体の参考見積と完了条件は計画の前提として docs/wbs.md に残す。

## 2. 役割分担

| 担当 | 役割 | 行わないこと |
|------|------|--------------|
| ユーザー | 優先順位と設計判断の承認、PR の最終承認・マージ、実機の駆動試験・電源操作 | — |
| Claude Code | 設計・実装・テスト・PR作成、CodeRabbit 指摘の評価と修正、ADR 草案 | マージ、実機駆動、電源操作、重要な設計変更の独断 |
| CodeRabbit | PR の独立レビュー、静的解析ツールの実行 | コードの書き換え、承認（`.coderabbit.yaml` で無効化） |
| GitHub Actions | ruff（静的解析）と pytest（自動テスト）。`runtime/`（Rust、ADR-0013）を作った時点で cargo fmt・clippy・test を追加する | 長時間の学習、実機を使うテスト |

## 3. 作業の流れ

1. Issue を作成する（テンプレート「タスク」）。Milestone と `exec:*` ラベルを付け、Projects に追加する。
2. Issue 単位でブランチを作成する。名前は `<Issue番号>-<短い英語名>`（例 `7-walker2d-smoke-test`）。
   Claude Code のクラウドセッションなどブランチ名が指定される場合はそれに従い、PR 本文で Issue を参照する。
3. Claude Code が実装とテストを作成し、PR を作成する（本文に `Closes #番号`）。
4. CI と CodeRabbit のレビューが自動で走る。
5. Claude Code が CodeRabbit の指摘を評価する（4章）。
6. ユーザーが内容・CI・指摘への対応を確認し、承認してマージする。

PR 本文は簡潔に書く。概要は結論と未達を先頭に、詳細は docs や ADR へのリンクで示す。基準は `.github/pull_request_template.md` の注釈に従う。

軽微な変更（誤字、テンプレートの文言など）は Issue を省略して PR だけでよい。

## 4. CodeRabbit の指摘への対応

- 各指摘を、要件定義書・基本設計書・ADR・実装の事実に照らして評価する。CodeRabbit の指摘も推測を含むため、採否は根拠で判断する。
- 採用: 修正コミットを積み、スレッドに対応内容を返信する。
- 不採用: スレッドに理由を返信し、PR 本文「CodeRabbit の指摘への対応」に要約を残す。
- 判断できない、または設計変更を伴う指摘: ユーザーに判断を仰ぐ。重要な設計変更は ADR に記録する。
- スレッドの解決（resolve）はユーザーが行う。

## 5. 実機作業の扱い

- `exec:hardware` の Issue では、Claude Code は手順書・試験仕様・コードの作成までを行う。
- 駆動試験の実施はユーザーの承認と立会いを必須とし、承認者・日時を PR または docs/test の試験記録に残す。
- 安全停止・電源・通信断・可動域・試験手順に関わる変更は safety-reviewer（ADR-0002）でもレビューする。

## 6. GitHub Projects の構成

Project 名: `biped-robot`（ユーザー個人の Project、リポジトリにリンク）

| フィールド | 種類 | 値 |
|------------|------|----|
| Status | 単一選択（既定） | Todo / In Progress / In Review / Blocked / Done |
| Priority | 単一選択 | P0（今すぐ） / P1（今のフェーズ） / P2（後で） |
| Milestone・Labels・Linked PR | 既定フィールド | Issue から自動反映 |

ビュー:

| ビュー | 形式 | 用途 |
|--------|------|------|
| Board | ボード（Status 列） | 日々の進捗 |
| フェーズ別 | 表（Milestone でグループ化） | フェーズの残作業 |
| 人間の作業 | 表（`exec:human`・`exec:hardware` で絞り込み） | ユーザーが手を動かす作業の一覧 |

自動化（Projects の組み込みワークフロー）: Issue 追加時 Todo、PR マージ・Issue クローズ時 Done。
見積工数は Issue 本文に書き、Projects には数値フィールドを作らない（二重管理を避ける）。集計が必要になったら追加を検討する。

## 7. ラベル体系

| ラベル | 意味 |
|--------|------|
| `type:task` | 実装・文書・試験などの作業（テンプレート「タスク」で自動付与） |
| `type:bug` | 不具合（テンプレート「不具合」で自動付与） |
| `type:research` | 技術調査（成果物は docs/research） |
| `area:sim` | MJCF・Gymnasium 環境・物理シミュレーション |
| `area:rl` | 学習・評価・再現性 |
| `area:control` | 実機ホスト（推論・通信・指令制限） |
| `area:firmware` | MCU（周期処理・watchdog・安全状態機械） |
| `area:hardware` | 機構・電気・部品・組立 |
| `area:infra` | 開発環境・CI・ツール |
| `area:docs` | 要件・設計・プロセス文書 |
| `exec:ai` | AI完結。Claude Code が実装・テスト・PR作成まで行い、人間はレビューとマージのみ |
| `exec:human` | 人間の判断・作業が必要（設計判断、発注、見積、手元PCでの計測など） |
| `exec:hardware` | 実機作業（組立・通電・駆動試験）。人間の承認と立会いが必須 |
| `safety` | 安全に関わる。safety-reviewer のレビュー対象 |

既定ラベル（bug、documentation、enhancement など）は上記と重複するため削除する。

## 8. 見積工数

Issue 本文に次の3つを分けて書く。人間が拘束される時間と、待つだけの時間を区別するためである。

- 人間の作業: レビュー、判断、手元PCや実機での作業
- AIの自動実行: Claude Code の作業時間
- 計算機の実行: 学習・評価ジョブなど人間が拘束されない計算時間

## 9. マイルストーン

CLAUDE.md の開発フェーズに対応させる。docs/wbs.md の方針（納期は固定せず、完了条件を満たしてから次へ進む）に合わせ、期限は設定しない。フェーズ10（F07b）は別途承認のため作成しない。

各フェーズの完了条件は docs/wbs.md を正とし、ここには書き写さない（二重管理による食い違いを防ぐため）。

- 1. 要件定義・基本設計のレビュー
- 2. 詳細設計・開発計画
- 3. MuJoCo環境構築
- 4. 既存モデルによる強化学習
- 5. 独自ロボットのシミュレーション
- 6. 機構・電気設計
- 7. 実機製作
- 8. Sim-to-Real
- 9. 総合試験

## 10. ブランチ保護（main）

- PR を必須とし、main への直接 push を禁止する。
- CI（`Python (ruff / pytest)`）の成功を必須とする。
- 承認数は必須にしない。Claude Code の PR はユーザーのアカウントで作成されるため、作成者本人は GitHub 上で承認できない。人間の最終承認はユーザーによるマージで表す。
- CodeRabbit のレビュー完了は必須にしない（レート制限やプランの影響でマージが止まるのを避ける）。

## 11. ツール

- GitHub の操作は GitHub CLI（gh）を優先する。
- Projects（v2）の API は GraphQL のみ。Claude Code のクラウドセッションでは GraphQL を使えないため、Projects の作成・設定はユーザーが Web UI または手元の gh で行う。Issue・ラベル・マイルストーンは REST で操作できる。
- GitHub MCP Server は、gh で足りない操作が繰り返し必要になった時点で導入を検討する。
