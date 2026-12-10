# ADR-0004 Python 3.12 と uv による依存固定

- 状態：Proposed
- 日付：2026-12-03
- 適用範囲：学習・シミュレーション・評価・PC 側のツールと、Pi 上の実機ランタイム（ADR-0015、2026-12-07 追記。2026-12-05 に ADR-0013 で Pi を Rust にして範囲を限っていたが、ADR-0015 で Python に戻した）。Pi に入れる依存は ADR-0015 決定 4 のグループで分ける

## 決定（案）
- Python 3.12 を `uv python pin` で固定し、`uv.lock` をコミットする。
- 依存は gymnasium[mujoco]、stable-baselines3、tensorboard、pytest に限る（実機段階で、Pi のランタイム用の依存〔onnxruntime、pyserial など〕を ADR-0015 決定 4・5 に従って別のグループとして追加する）。
- 互換性の確認（T01）が終わるまで 3.12 は暫定とする。

## 代替案
- conda：環境が重くなり、uv.lock のような厳密な再現手段が弱いため不採用。
- pip + requirements.txt：ロックの厳密さが劣るため不採用。
