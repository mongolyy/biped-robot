# ADR-0004 Python 3.12 と uv による依存固定

- 状態：Accepted（運用実績に基づく。2026-12-13 の ADR 整理の PR のマージで確認）
- 日付：2026-12-03
- 決定者：ユーザー（ADR 整理の PR #86 のマージで確認）
- 関連：F01、F08、N05、ADR-0015

## 決定
- Python 3.12 を `uv python pin` で固定し、`uv.lock` をコミットする。PC では `uv sync --locked` で環境を再構築する。
- 適用範囲は、学習・シミュレーション・評価・PC 側のツールと、Pi 上の実機ランタイム（ADR-0015）。
- 依存は最小限にする。実行時の依存は `[project] dependencies`、開発用は `dev` グループに置く。Pi のランタイム用の依存は別のグループに分け、学習用の依存（mujoco、torch など）を Pi に入れない（ADR-0015 決定 4）。
- 【未整備】Pi 用の依存グループと同期コマンドはまだ無い。現在の `uv sync --locked` は学習用の依存（mujoco、torch）も入れるため、Pi では使わない。Pi 用の手順は依存グループを作るときに定める。

## 代替案
- conda：環境が重く、uv.lock のような厳密な再現手段が弱い。
- pip + requirements.txt：ロックの厳密さが劣る。

## 結果
- T01（uv sync 後の Walker2d 起動）と CI（ruff・pytest）がこの環境で動いている。
