# ADR-0004 Python 3.12 と uv による依存固定

- 状態：Proposed
- 日付：2026-12-03
- 適用範囲：学習・シミュレーション・評価・PC 側のツール。Pi 上の実機ランタイムは Rust で実装する（ADR-0013、2026-12-05 追記）

## 決定（案）
- Python 3.12 を `uv python pin` で固定し、`uv.lock` をコミットする。
- 依存は gymnasium[mujoco]、stable-baselines3、tensorboard、pytest に限る（実機段階で pyserial を追加。ADR-0013 により Pi のランタイムは Rust になったため、PC 側で必要になった場合に限る）。
- 互換性の確認（T01）が終わるまで 3.12 は暫定とする。

## 代替案
- conda：環境が重くなり、uv.lock のような厳密な再現手段が弱いため不採用。
- pip + requirements.txt：ロックの厳密さが劣るため不採用。
