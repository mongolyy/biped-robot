# ADR-0016 自機モデルのサーボの力の上限を 7.4V 版ストールにする

- 状態：Accepted
- 日付：2026-12-12
- 決定者：ユーザー（2026-12-12、再設計の方針として承認）
- 関連：F03、F04、N04、T03、ADR-0009、Issue #40・#41・#67、PR #66

## 状況

- 【事実】#40 の本学習（50M ステップ）は T03-b の基準未達（nominal・randomized とも 0/10、前進 0.2〜0.3 m）で、判断ゲートに達した（docs/test/results/T03.md）。
- 【事実】自機モデルは流用元 MJCF のサーボ定数をそのまま使い、脚の position アクチュエータの力の上限は ±5.2 N·m。STS3215 7.4V 版のストール 19.5 kg·cm（1.912 N·m）の 2.72 倍で、根拠は公開記録に見つからない（docs/research/2026-12-actuator-forcerange.md）。
- 【事実】最終モデルの評価では、関節トルクのピークが 5.2 N·m に達し、10 関節中 6 関節で RMS がストールを超えた。
- 【推定】実サーボの出せないトルクを前提に学習しているため、得た動きは実機に移せない。歩けない原因の一部かは未検証。

## 決定

自機モデル（`biped.model`）の脚 10 関節の position アクチュエータの力の上限を、±1.912 N·m（7.4V 版のカタログストール 19.5 kg·cm × 0.0980665）に上書きする。

- kp（9.5）、damping、frictionloss、armature は流用元のまま変えない。（2026-12-13 追記：damping は ADR-0018 で BAM m6 の 0.619 に改めた）
- 流用元のファイル（`third_party/open_duck_mini`）は編集しない。メモリ上の MjSpec で上書きする。
- ストールは電圧制限時の上限であり、連続定格でもゲートの閾値でもない。ゲート（RMS 0.637 N·m、ピーク 1.339 N·m）は ADR-0009 のまま別に判定する。

## 代替案

- ±5.2 N·m のまま報酬だけ見直す：実サーボで出せないトルクを使う動きを学び続けるため採らない。
- BAM m6 の `to_mujoco` の ±3.428 N·m、または Playground の ±3.23 N·m：どちらもカタログのストールを超える。同定値の採否は実サーボの検証（T08）で決める。
- ゲートのピーク閾値 1.339 N·m を上限にする：ゲートの判定に使う量そのものをシミュレーションで切ることになり、不足の有無が見えなくなるため採らない。
- kp も同時に変える：原因の切り分けのため、今回は力の上限だけを変える。

## 結果

- 実装：`src/biped/model.py`（`SERVO_FORCERANGE_NM`）、テスト `tests/test_model.py`。
- 以前の学習済み方策（±5.2 N·m）は、このモデルでは評価条件が違う。比較には同じモデルで学習し直す。
- 見直し条件：T08（実サーボ 1〜2 個の検証）でストールや電流制限の実測が得られたら、その値に置き換える。12V 版を再検討する場合は 2.942 N·m とする。
- 検証：Issue #67 の 10M ステップの学習で、旧モデルの同じステップ数と比べる（結果は T03.md）。

## 出典

- docs/research/2026-12-actuator-forcerange.md
- Waveshare ST3215：https://docs.waveshare.com/ST3215_Servo
- MuJoCo `forcerange`：https://mujoco.readthedocs.io/en/stable/XMLreference.html#actuator-general-forcerange
