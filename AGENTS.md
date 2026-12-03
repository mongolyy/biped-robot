# Codex 向けガイド

## 参照

作業前に次の文書を確認する。

- [CLAUDE.md](CLAUDE.md): 開発ルールとプロジェクトの制約
- [要件定義書](docs/requirements/biped_requirements.md)
- [基本設計書](docs/design/biped_basic_design.md)
- [開発プロセス](docs/development_process.md)

## 行わないこと

- PR のマージやレビュースレッドの解決を行わない。人間が行う。
- 実機の駆動試験や電源操作を行わない。実機の駆動試験はユーザーの承認と立会いのもと人間が実施する。無人実機試験は行わない。
- 部品購入や認証情報の変更を自動化しない。API 従量課金へ無断で切り替えない。
- 秘密情報を Git 管理に含めない。検証していない結果を成功として扱わない。

## コミット前のチェック

```sh
uv run ruff check
uv run ruff format --check
uv run pytest
```
