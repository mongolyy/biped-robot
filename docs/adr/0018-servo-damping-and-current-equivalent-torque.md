# ADR-0018 サーボモデルの damping を BAM m6 にそろえ、ゲートのトルクを電流相当で測る

- 状態：Accepted
- 日付：2026-12-13
- 決定者：ユーザー（2026-12-13、#74 の提案 1・2 の案 A を承認。PR のマージで確認）
- 関連：F04、N04、T03、T08、ADR-0009、ADR-0016、ADR-0017、Issue #41・#71・#74・#81、[調査 #74](../research/2026-12-servo-damping-torque-metric.md)、[調査 #71](../research/2026-12-reference-gait-open-loop.md)

## 状況

- 【事実】自機モデルの脚 10 関節は、力の上限だけをストール ±1.912 N·m にし（ADR-0016）、damping は流用元の 1.0 のままだった。
- 【事実】流用元のサーボ定数の出どころである BAM の `to_mujoco` は `forcerange = vin·kt/R`、`damping = friction_viscous + kt²/R` とする。m6（`feetech_sts3215_7_4V`）から計算すると damping は 0.619、kt²/R は 0.591（[力の上限の調査](../research/2026-12-actuator-forcerange.md)）。
- 【推定】この形では、位置アクチュエータの出力 `actuator_force` は「電圧 × kt/R」に当たり、モータの電流（発熱）に相当するのは `actuator_force − (kt²/R)·ω` である。`actuator_force` でゲートを判定すると、関節が動くほど電流を過大に見積もる（#71）。
- 【事実】#74 の比較で、トルクを電流相当で測ると、部品確定ゲート（RMS ≦ ストールの 1/3、ピーク ≦ 70%）を満たす参照歩容が見つかった。`actuator_force` のままでは、damping 1.0・0.619 のどちらでも 0 条件だった。damping 0.619 では、ゲートを満たす条件は 8 → 39 に増え、開ループでの転倒も 12 → 49 に増えた。
- 【推定】damping 1.0 と kt²/R 0.591 を組み合わせると、残る粘性摩擦は 0.41 で、BAM m6 の 0.028 と食い違う。
- 実サーボの kt²/R・粘性摩擦・無負荷速度は未測定（T08）。

## 決定

1. **自機モデルの脚 10 関節の damping を 0.619（BAM m6 の `to_mujoco` の値）にする。** ADR-0016 の「damping は流用元のまま変えない」を改める。kp・frictionloss・armature は流用元のまま。流用元のファイルは編集せず、メモリ上の MjSpec で上書きする。
2. **部品確定ゲートのトルクは電流相当 `actuator_force − K_EMF·ω`（K_EMF = kt²/R = 0.591、BAM m6）で判定する。** `actuator_force` は「出力の飽和」の指標として、ピークとストールに達したかを併記する。ゲートの閾値（ADR-0009）は変えない。
3. どちらも T08（実サーボ 1〜2 個）で確かめるまで暫定とする。

## 代替案

- 案 B：damping を 1.0 のまま T08 を待つ。測り方の前提（BAM の分け方）とモデルが食い違ったまま学習を進めることになるため採らない。
- `actuator_force` のままゲートを判定する：静止時は電流相当と同じだが、動く関節ほど過大になり、参照歩容が一つも基準に入らない（#71・#74）。
- damping を 0.591（粘性摩擦 0）にする：BAM m6 の同定値から外れる。

## 結果

- 実装：`src/biped/model.py`（`SERVO_DAMPING`、`K_EMF_BAM_M6`、`motor_torque`）、`BipedWalk-v0` の info（`motor_torque_sq_mean`・`motor_torque_abs_max`）、`biped-t03`（結果の `motor_torque`）、`biped-torque`（電流相当で判定し、`actuator_force` のピークと飽和を併記。旧形式の結果は `actuator_force` で判定したと表示する）。`gait_playback` の K_EMF も同じ定数を使う。テスト `tests/test_model.py`・`tests/test_t03_torque.py`。
- 学習・評価：これまでの方策（2b〜2e を含む）は damping 1.0 のモデルで学習した。新しいモデルでは評価条件が違うため、比較には学び直す。ADR-0017 の 10M ステップ比較はこのモデルで行う。
- 【推定】damping を下げると関節の最高速度は約 1.9 → 3.1 rad/s になり（カタログ無負荷 5.45 rad/s に近づく）、受動的な減衰が減る。学習の難しさへの影響は未検証。
- 安全性：シミュレーションのモデルと判定量の変更で、実機の安全機能（ADR-0008、指令制限器）の要件は変えない。電流相当が実機の発熱をどの程度表すかは T04 で温度・電流を測って確かめる。
- 見直し条件：T08 で kt²/R・粘性摩擦・無負荷速度の実測が得られたら、その値に置き換える。
- 予算：変更なし。

## 出典

- [サーボモデルの damping とトルクの測り方の影響（#74）](../research/2026-12-servo-damping-torque-metric.md)
- [参照歩容の開ループ再生（#71）](../research/2026-12-reference-gait-open-loop.md)
- [アクチュエータの力の上限の根拠](../research/2026-12-actuator-forcerange.md)
- BAM（Better Actuator Models）：https://github.com/Rhoban/bam
