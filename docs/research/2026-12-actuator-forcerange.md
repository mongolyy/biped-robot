# 流用元 MJCF の力の上限 ±5.2 N·m の根拠（Issue #41 の一部）

- 日付：2026-12-05
- 対象：`third_party/open_duck_mini`（commit `b23317a485b3cec7d8417f352478778b3475173c`、reuse-register R01、ブランチ `v2` の先端も同じ commit）の `mini_bdx/robots/open_duck_mini_v2/robot.xml`
- 関連：ADR-0009（7.4V 版と部品確定ゲート）、[MJCF 確認](2026-12-open-duck-mjcf-inspection.md)、[自機 MJCF の差分](2026-12-biped-mjcf-diff.md)
- 範囲外：歩行中のトルク・電流の推定（#40 の方策の後。#41 の残作業）
- 凡例：【事実】ファイル・コミット・公開仕様で確認／【事実：計算】式に数値を入れた結果／【推定】そこからの推論／【未確認】記録が見つからなかった

## 結論

**±5.2 N·m を、STS3215 7.4V 版のストール、連続定格、または部品確定ゲートの基準として使わない。** 公開されている同定結果・仕様・コミットメッセージのどれにも、この値の測定・同定・余裕の根拠は無かった【未確認】。

MJCF は変えていない。自機モデルもこの値を上書きしていない。置き換える値の採否は、この文書の提案であり、決定ではない。

ヒンジ関節の position アクチュエータの `forcerange` はトルク [N·m] である（MuJoCo のアクチュエータ属性。スライド関節なら力 [N]）。出典：https://mujoco.readthedocs.io/en/stable/XMLreference.html#actuator-general-forcerange

## 固定 commit での値と、入った経緯【事実】

`robot.xml` の `<default>`（2026-01-31 の `v2` 先端でも同じ）:

```xml
<!-- <joint damping="1.44" frictionloss="0.19" armature="0.012"/>
<position kp="19.6" kv="0.0" forcerange="-3.69 3.69"/> -->
<joint damping="1.0" frictionloss="0.01" armature="0.01"/>
<position kp="9.5" kv="0.0" forcerange="-5.2 5.2"/>
```

有効な ±5.2 は、次の手編集で入った。メッセージに同定手順や測定の説明は無い。

| 日付 | commit | メッセージ | 有効になった値 |
|---|---|---|---|
| 2025-01-06 | `fd275b3194258fce267c87904b968c2454fd1019` | placo walk open loop | kp 19.6、±3.69。同じ箇所に `TODO tune damping, frictionloss and kp` |
| 2025-01-18 | `64c99402768ddfe549ec63b2a37892dcf60dd7c8` | update | 19.6 / ±3.69 をコメントアウト。kp 7、±3 |
| 2025-01-22 | `12123cabaddb3796e6346885343e231b53895a79` | update | kp 7、±3.84 |
| 2025-01-23 | `0bb72fcdfdbc8cf2b9deeb43699ced529c24e86a` | aze | kp 9.5、±5.2、kv 0.3、damping 0 |
| 2025-02-06 | `49b6d7db28ba2f9180a877c3b96d0a750ee23c6e` | update | damping 1.0、kv 0。kp 9.5 と ±5.2 は維持 |

`experiments/v2/identification.py` は位置・負荷・電流を pickle するだけで、MJCF や 5.2 を計算しない。`experiments/v2/test_understand_isaac_mujoco_transfer_motor_control.py` は、既に MJCF にある 9.5 と 5.2 を PD のクリップに渡している。導出元ではない。

`docs/prepare_robot.md` の kp 10、±5.0 は 2024-05-23 の commit `b1e05bfd` からの雛形で、v2 の `<default>` とは別の数値である。

`docs/sim2real.md`（2025-03-23、`fa66f7af349279b5f1367c3b26d5ae2616f2a393`）は、BAM の `to_mujoco` の出力を MJCF に書く、と述べ、パラメータの置き場として `feetech_sts3215_7_4V` を指す。数値は書いていない。

## 現行 BAM の式と、公開 JSON【事実】

確認した BAM は main の `279c4828c466e7e19b631c45203b0e3582be9869`（2026-11-23）。`feetech_sts3215_7_4V` の JSON を追加した commit は `31e5b97b3cabfe2b909850d483c4e84afa9781c4`（2026-08-12、メッセージ "Parameters for st3215 (see #13)"）だけで、±5.2 を入れた 2025-01-23 より後である。この JSON が、その日の MJCF のコピー元だった記録は無い。

電圧制御サーボの `bam.to_mujoco`（`bam/to_mujoco.py`）は、位置アクチュエータへの一次近似で、文書上は非推奨である。負荷依存の摩擦は再現しない。力の上限は次式で、電流制限は掛けない。

```text
forcerange = vin * kt / R
kp = error_gain * kp_firmware * vin * max_pwm * kt / R
damping = friction_viscous + kt^2 / R
frictionloss = friction_base
```

`bam/feetech/actuator.py` の `STS3215Actuator` の既定は vin 7.4、firmware kp 32、error_gain 0.166、max_pwm 0.97。コメントは、error_gain と max_pwm をオシロスコープで決めたと書き、kt の初期値 0.784532 を "docs says 8 kg.cm / A" としている（8 × 0.0980665 = 0.784532）。同定後の kt は JSON 側にある。`compute_control` は JSON の `error_gain_ratio` を kp に掛けるが、`to_mujoco` は掛けない。

m6（`bam/params/feetech_sts3215_7_4V/m6.json`）にクラス既定の vin・kp・error_gain・max_pwm を入れた計算【事実：計算。CLI の実行ログではない。CLI は引数の kp と vin でクラス既定を上書きする】:

| 項目 | m6 から計算 | 流用元 MJCF の有効値 |
|---|---|---|
| forcerange | 7.4 × 1.2753202369175398 / 2.753421214375944 = 3.428 N·m | ±5.2 |
| kp（式どおり、max_pwm 0.97） | 17.66 | 9.5 |
| kp（max_pwm を 1 とした場合） | 18.21 | 9.5 |
| damping | 0.619 | 1.0 |
| frictionloss | 0.0533 | 0.01 |
| armature | 0.0216 | 0.01 |

m1〜m5 の `vin * kt / R` も 3.43〜3.82 N·m で、5.2 にはならない。したがって、**いま公開されている `feetech_sts3215_7_4V` の `to_mujoco` は ±5.2 ではない**。

コメントアウトされた kp 19.6 と ±3.69 は、現行の error_gain 0.166 と firmware kp 32 に対し `0.166 × 32 × 3.69 = 19.601` で、表示桁では一致する【事実：計算】。3.69 自体を出す kt と R のファイルは、見た範囲の BAM には無い【未確認】。damping 1.44、frictionloss 0.19、armature 0.012 も m6 とは一致しない。

## 公開仕様との比較【事実】

ADR-0009 が出典にする Waveshare の ST3215 の表（https://docs.waveshare.com/ST3215_Servo 、2026-12-05 に取得）:

| 項目 | 7.4V 版 | 12V 版 |
|---|---|---|
| ストールトルク | 19.5 kg·cm | 30 kg·cm |
| 定格負荷 | 5 kg·cm | 10 kg·cm |
| ストール電流 | 2.5 A | 2.7 A |
| 定格電流 | 650 mA | 900 mA |
| Kt | 7.8 kg·cm/A | 11 kg·cm/A |
| 無負荷速度 | 0.192 s/60°（52 RPM） | 0.222 s/60°（45 RPM） |
| 減速比 | 1/345（表では両列に共通） | 同左 |

7.8 kg·cm/A × 2.5 A = 19.5 kg·cm で、7.4V 列の Kt・ストール電流・ストールトルクは互いに一致する【事実：計算】。換算は 1 kg·cm = 9.80665/100 = 0.0980665 N·m。

| 量 | 値 |
|---|---|
| 7.4V ストール | 19.5 × 0.0980665 = 1.912 N·m |
| 7.4V 定格負荷 | 5 × 0.0980665 = 0.490 N·m |
| 12V ストール | 30 × 0.0980665 = 2.942 N·m |
| ±5.2 N·m | 5.2 / 0.0980665 = 53.0 kg·cm（ストールの 2.72 倍） |

Servo Database の Feetech STS3215（https://servodatabase.com/servo/feetech/sts3215 、ページの更新表示は 2026-10-14）は、7.4V で 19.53 kg·cm、1.9 N·m（表示は丸め）、減速比 345:1 と書く。ストール電流は電圧別に分かれず 2〜2.7 A である。電圧別の 2.5 A は Waveshare の表を使う。

無負荷 52 RPM は 5.45 rad/s である【事実：計算。(π/3) / 0.192】。損失の無い直流モータなら無負荷速度は V/kt で、仕様の Kt 0.7649 N·m/A なら 7.4 / 0.7649 = 9.67 rad/s（92 RPM）になる。表の無負荷速度と Kt は、この式のもとでは一致しない【事実：計算】。どちらが実測に近いかは、この調査では測っていない【未確認】。ゲートに使うのは表のストールトルクであり、無負荷速度ではない。

5.2 は 5.45 rad/s にも、後述の 5.24 rad/s にも近い。ただし MJCF に単位を取り違えたと書く記録は無く、±5.2 を入れた commit は kp も同時に変えている。単位の取り違えだったとは判断しない【未確認】。

## 学習側の MJCF は別の値【事実】

R02（Open_Duck_Playground、main `b9be205ac64488c23504ca42e5ec790337adeec3`）はコピーしていない。ファイルを読んだだけである。

学習用 `playground/open_duck_mini_v2/xmls/open_duck_mini_v2.xml` の、アクチュエータが使う class `sts3215` の有効値は、kp 13.37、forcerange ±3.23、damping 0.56、frictionloss 0.068、armature 0.027。一つ前の kp 17.12、±3.23 はコメントアウトされている。`forcerange="-5.2"` はこのリポジトリの XML 履歴に無い。

同じ commit の `joints_properties.xml` は kp 17.8、±3.35 のままで、上記 XML にインラインされた class とは一致しない。モデルが使っているのはインライン側である（`<position class="sts3215">`）。

| 日付 | commit | メッセージ | 学習用 class の値 |
|---|---|---|---|
| 2025-03-13 | `5cad04ddb550f5d2428d12d6be43066b1777ad09` | new mjcf | kp 17.8、±3.35 |
| 2025-03-20 | `07c1f5ce3688a9c167f5ef959eaf0d999f3b8249` | motor velocity limit test | kp 17.12、±3.23。同じ commit が `max_motor_velocity=5.24  # rad/s` を追加 |
| 2025-03-23 | `f6988368da959156d94fcd53b76864724dc52860` | upate | kp だけ 13.37。forcerange は ±3.23 のまま |

5.24 rad/s は速度制限として 2025-03-20 に追加された。±5.2 N·m はそれより前の 2025-01-23 に別リポジトリへ入っている。5.24 をトルク欄へ写した記録ではない。

`0.166 × 32 × 3.35 = 17.795` で、kp 17.8 と ±3.35 はこの積と表示桁で一致する【事実：計算】。有効値の 13.37 と ±3.23 は一致しない（同じ積なら 17.16）。2025-03-04 の commit メッセージは "half the kp" と "kp 32 again" で、kp を forcerange と別に動かしている。

2025-02-27 の `open_duck_mini_v2_no_head.xml`（commit `1872c882f0487ede0a0c691c0baa085384b506e9`）には、次のコメントがある。

```text
6.55 is equivalent to 32 firmware kp, 4.0 is equivalent to 20 firmware kp
```

隣のコメントアウトされた forcerange は ±3.57。`0.001 × (180/π) × 32 × 3.57 = 6.545`【事実：計算】。現行 `actuator.py` は `0.001 * np.rad2deg(1.0)` をコメントアウトし、error_gain 0.166 を使っている。コメントがこの古い係数を指す、とファイル自身は書いていない【推定】。

流用元の有効な kp 9.5 は、`0.001 × (180/π) × 32 × 5.2 = 9.534` を小数第 1 位で丸めると 9.5 になる【事実：計算】。現行の 0.166 を使うと 27.62 になり、9.5 にはならない。commit メッセージは kp の決め方を書いていないので、9.5 をこの古い係数で置いたと断定しない【推定】。いずれにしても、この比は forcerange が 5.2 であることを説明しない。

ONNX 方策が 13.37 / ±3.23 で学習されたかは、学習ログを見ていない【未確認】。再生試験の結果は [ONNX 再生](2026-12-open-duck-onnx-playback.md) のままである。

## 部品確定ゲートへの影響

ゲートの式は ADR-0009 の暫定のまま変えない。基準は決定済みの 7.4V 版ストール 19.5 kg·cm（1.912 N·m）である。12V 版の 30 kg·cm は使わない。

| 基準 | 計算 | 値 |
|---|---|---|
| RMS（ストールの 1/3） | 19.5 / 3 = 6.5 kg·cm | 0.637 N·m |
| ピーク（ストールの 70%） | 0.7 × 19.5 = 13.65 kg·cm | 1.339 N·m |
| 仕様の定格負荷（ゲートの式ではない） | 5 kg·cm | 0.490 N·m |

±5.2 N·m はピーク基準の 3.88 倍、RMS 基準の 8.16 倍である【事実：計算】。位置アクチュエータは、位置誤差が大きいときこの上限までトルクを出せる。7.4V 版の仕様ストールは 1.912 N·m なので、同じ位置誤差でもシミュレーションの方が大きいトルクを出せる。歩行の時系列は今回計算していない。この上限のまま得たトルクは、ゲートの合否の根拠にしない。

仕様の定格負荷 0.490 N·m は、暫定の RMS 基準 0.637 N·m より小さい。RMS がストールの 1/3 以下でも、定格負荷は超えうる。表の「定格負荷」が、熱的な連続定格と同じ定義かは未確認である【未確認】。ゲートの式は変えない。部品確定のときに、この差を一緒に見る。

学習用 XML の ±3.23 N·m（仕様ストールの 1.69 倍）と、現行 BAM m6 の 3.428 N·m（1.79 倍）も、ピーク基準 1.339 N·m より大きい。こちらに取り替えても、シミュレーションがゲートのピークを超えるトルクを出せることは残る。`to_mujoco` は電流制限を掛けない。

## 提案（この PR では適用しない）

**2026-12-12 追記**：#40 の本学習（±5.2 N·m のまま）でトルクのピークが上限に張り付いたため、ユーザー承認のうえ ADR-0016 で、提案 3 の候補（仕様ストール ±1.912 N·m）を自機モデルに適用した。kp などは提案 4 のとおり変えていない。流用元のファイルも変えていない。以下は 2026-12-05 時点の提案のまま残す。

1. `robot.xml` と自機 MJCF の forcerange・kp・damping・frictionloss・armature は、いま変えない。
2. ±5.2 N·m をストール、連続定格、ゲートの閾値に使わない。ゲートの閾値は上表の 0.637 N·m と 1.339 N·m のままとする。
3. 力の上限を後で変える場合、ゲートの基準と揃える候補は仕様ストールの ±1.912 N·m である。これはストールであり、ピーク閾値 1.339 N·m でも定格負荷 0.490 N·m でもない。シミュレーションがストールまでトルクを出しても、ゲートの RMS とピークは別に判定する。BAM m6 の ±3.428 N·m と、学習用 XML の ±3.23 N·m は、どちらもこのストールを超える。採用するなら、ゲートの入力に使う前に、超えた分をどう扱うかを別に決める。
4. kp 9.5 は、コメントアウトされた 19.6 とも、学習用 XML の 13.37 とも、m6 の `to_mujoco`（17.66）とも違う。力の上限と一緒に変えるかどうかは、上限の採否と同時の判断にする。今回は変えない。

## 出典

- 流用元 `robot.xml` と履歴：https://github.com/apirrone/Open_Duck_Mini/blob/b23317a485b3cec7d8417f352478778b3475173c/mini_bdx/robots/open_duck_mini_v2/robot.xml （`v2` の先端は 2026-12-05 に GitHub API で同じ SHA だった）
- `docs/sim2real.md`（同じ commit）、`docs/prepare_robot.md`（`b1e05bfd`、2024-05-23）
- BAM `to_mujoco.py`、`bam/feetech/actuator.py`、`bam/params/feetech_sts3215_7_4V/m6.json`：https://github.com/Rhoban/bam/tree/279c4828c466e7e19b631c45203b0e3582be9869
- JSON 追加 commit：https://github.com/Rhoban/bam/commit/31e5b97b3cabfe2b909850d483c4e84afa9781c4
- 理論（電圧制限時のストールと、電流制限が別であること）：https://github.com/Rhoban/bam/blob/279c4828c466e7e19b631c45203b0e3582be9869/docs/theory/dc_motor.rst
- Playground `open_duck_mini_v2.xml` と `joystick.py`：https://github.com/apirrone/Open_Duck_Playground/tree/b9be205ac64488c23504ca42e5ec790337adeec3
- firmware kp のコメント：https://github.com/apirrone/Open_Duck_Playground/blob/1872c882f0487ede0a0c691c0baa085384b506e9/playground/open_duck_mini_v2/xmls/open_duck_mini_v2_no_head.xml
- Waveshare ST3215：https://docs.waveshare.com/ST3215_Servo
- Feetech STS3215：https://servodatabase.com/servo/feetech/sts3215
- MuJoCo `forcerange`：https://mujoco.readthedocs.io/en/stable/XMLreference.html#actuator-general-forcerange
