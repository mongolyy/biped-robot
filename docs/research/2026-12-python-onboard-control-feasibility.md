# Pi Zero 2W 上の Python で実機制御ができるかの調査

- 日付：2026-12-03
- 目的：実機制御のソフトウェアを Python だけで書けるかを確かめる。構成は「Pi Zero 2W＋外付け watchdog 回路」（docs/research/2026-12-p6-control-architecture-effort.md 7章の推奨）
- 位置づけ：机上調査。実機での計測はしていない。最終的な判定は T04（50Hz 周期）で行う
- 凡例：【事実】一次情報または自分で実行した結果／【推定】推論／【未検証】未確認

## 1. 結論

**Python で書ける見込みは高い。ただし実機で確かめるまでは確定しない。**

- 同じ構成（Pi Zero 2W、STS3215、onnxruntime、Python）で、50Hz の制御ループを使って歩いている前例がある（Open Duck Mini v2）【事実：2章】。
- 1周期（20ms）の処理時間の見積もりは 4〜9ms で、余裕は半分以上ある【推定：3章】。
- 未確定なのは、周期のばらつきの最悪値（テール）である。Pi 用の公式なリアルタイムカーネルが見つからないので、標準カーネルで実測して判断する（4章）。
- C++ が要る部分は見つからなかった。Pi が止まったときの保護は外付け回路に任せる（5章）。STS3215 に通信断でトルクを抜く機能があるという記述は見つからなかった。

## 2. 前例：Open Duck Mini Runtime の実装

v2 ブランチのコードを読んで確認した【事実】。コードの複製はしていない（ライセンス未確認。reuse-register の U02）。

| 項目 | 実装 |
|---|---|
| 制御周期 | 50Hz（`control_freq: float = 50`）。1周期の処理時間を測り、残りを `time.sleep` で待つ。超過したら `"Policy control budget exceeded by"` と表示するだけで、回数は記録しない |
| サーボ通信 | `rustypot.feetech(usb_port, 1000000)`。1Mbps、`/dev/ttyACM0`。14関節に対して目標位置の書き込み、位置・速度の読み出しを行う |
| IMU | BNO055、Adafruit のライブラリ、I2C。別スレッドで読み、メインループはキューから最新値を取る |
| 推論 | onnxruntime（CPUExecutionProvider） |
| 起動時の動作 | ゲインを下げてから、**決め打ちの初期姿勢へ動かす**（`turn_on()`） |
| 安全機能 | 通信タイムアウト、watchdog、関節の範囲制限は無い。例外や終了の時にトルクOFFを呼ばない（`turn_off()` は定義されているが、呼ばれていない） |

本プロジェクトにとっての意味:

- 「Python・50Hz・Pi Zero 2W で歩ける」ことの実例になる【事実：このコードで歩く機体が公開されている】。ただし、周期のばらつきの計測値は公開されていない【未検証】。
- 起動時に初期姿勢へ動く動作は、変更提案 P4（起動時はトルクOFF、ARM は人の操作だけ）と**相容れない**【事実】。安全機能もない。参考にするのは構造だけにし、安全まわりは自前で設計する。これは、ランタイムを自前で書く方針（判断ガイド P6）と合っている。

## 3. 1周期あたりの処理時間の見積もり（10関節、50Hz＝20ms）

| 処理 | 見積もり | 根拠 |
|---|---|---|
| 方策の推論 | 0.2〜1ms【推定】 | Open Duck の方策（`BEST_WALK_ONNX_2.onnx`）は全結合 101→512→256→128→14、パラメータ約22万【事実：手元で解析】。クラウドコンテナ（x86）では中央値 19µs、99パーセンタイル 64µs【事実：手元で計測、1スレッド】。Cortex-A53 1GHz は数十倍遅いとみて見積もった |
| サーボの位置・速度の一括読み出し | 2〜4ms【推定】 | 1Mbps で STS3215 5台の SYNC_READ が約1.5ms という報告がある（iory/actuo PR #6）。10台で位置と速度を読む |
| サーボの目標位置の一括書き込み | 0.5〜1ms【推定】 | 約40バイトの1パケットで、応答を待たない |
| IMU の読み出し | 0〜1ms【推定】 | 別スレッドで読めば、メインループへの影響はほぼない |
| 観測の組み立て・安全判定・ログ | 1〜2ms【推定】 | Python と numpy の処理 |
| **合計** | **4〜9ms**【推定】 | 20ms の半分以下 |

## 4. 周期のばらつき（最大のリスク）

| 項目 | 内容 |
|---|---|
| 標準カーネルの起床遅延 | Zero 2W で最悪 0.5〜2ms という表がある。ただし測定方法が書かれていない【未検証】（siliconwit） |
| PREEMPT_RT の場合 | 1ms 周期の SCHED_FIFO スレッドで、最悪の周期誤差 38〜46µs という Zero 2W の実測例がある（ninjaLinux）【事実：報告値】 |
| 公式の RT カーネル | Linux 6.12 で PREEMPT_RT は本体に統合された。ただし Raspberry Pi OS 用の RT ビルドは見つからず、自分でビルドする例しか見つからなかった【事実：調査の範囲】 |
| Python 固有の要因 | ガベージコレクション（GC）による停止。ループ中は `gc.disable()` か `gc.freeze()` を使い、メモリの確保を減らすことで抑えられる【推定】 |

判断:

- 50Hz（20ms）に対して、標準カーネルの最悪値 2ms は10%にあたる。歩行の制御としては許容できる見込み【推定】。Open Duck も標準の OS イメージで動いている。
- まず標準カーネルに、SCHED_FIFO・CPU の固定・GC の制御を組み合わせて試す。T04 で不合格なら、RT カーネルのビルドを検討する。それでも駄目なら、周期を作る部分だけを MicroPython の ESP32 に移す。ただしこれは P6 の承認の範囲を超えるので、P6・M6・ADR-0006/0007 をユーザーが判断し直す（判断ガイドの P6 の条件④）。
- T04 で測る項目（案）：周期の誤差の最大値と99.9パーセンタイル、2周期以上の欠落の回数、負荷（Wi-Fi でのログ送信）がある場合とない場合の比較。

## 5. 安全機能を Python で書く場合の注意

| 項目 | 内容 |
|---|---|
| サーボ側の保護 | 温度上限（アドレス13）、電圧の上下限（14・15）、過電流保護（28）、過負荷の検出と保護時間（34〜36）、トルクを解放する条件（19、既定値は温度・電流・過負荷）、トルク有効（40）がある【事実：第三者のレジスタ表、ファームウェア 3.10 の実機の値】。N04（定格内の維持）にはこれを使える |
| 通信断でトルクを抜く機能 | 第三者のレジスタ表には**無い**。Feetech の公式資料では確かめていない【未検証】。そのため、Pi が止まったときの保護は外付け回路が要る、という前提を維持する |
| 電源投入時 | トルク有効は RAM なので、電源投入時はトルクOFFと推定する【推定：表から推論】。T09 で確認する |
| Pi の watchdog | Linux の `/dev/watchdog` は Python から使えるが、再起動に数十秒かかる【推定】。そのため、保護の主役は外付け回路にする |
| 外付け回路への心拍 | Pi が GPIO を一定周期で反転する（`gpiozero` や `lgpio` で Python から扱える）。周期処理が止まれば反転も止まり、回路がサーボ電源を切る。心拍はメインループの中で出す。別スレッドで出すと、メインループが止まっても心拍が続いてしまう |

## 6. ライブラリとライセンス

| 用途 | 候補 | ライセンス | 備考 |
|---|---|---|---|
| サーボ通信 | rustypot（`pip install rustypot`、`Sts3215PyController`） | Apache-2.0【事実：reuse-register の調査】 | Rust 製で Python から使える。SYNC_READ と SYNC_WRITE に対応。aarch64 の wheel があるかは【未検証】（無ければ Rust のビルドが要る） |
| サーボ通信（代替） | feetech-servo-sdk（Feetech 公式のコードとされる `scservo_sdk`） | libraries.io では Unlicense と表示【未検証：一次情報で未確認】 | 純粋な Python。依存が少ない |
| 使わない | pypot（feetech ブランチ） | GPL-3.0【事実】 | Open Duck Runtime の依存。本プロジェクトでは使わない |
| 推論 | onnxruntime | MIT【推定：一般に知られている】 | aarch64 の wheel あり【事実：Zero 2W に入れた例がある】 |
| IMU | BNO055 の場合は Adafruit のライブラリ | 【未検証】 | 下記の注意あり |

**IMU の注意**：Pi の I2C は、BNO055 のクロックストレッチを正しく扱えず、通信が乱れるという報告が多い。対策は、I2C の速度を下げる、ソフトウェア I2C を使う、BNO055 を UART モードで使う、のいずれか【事実：Adafruit・Bosch コミュニティの記述。効果は報告によって異なる】。IMU の型番を選ぶとき（#11、BOM）に、この点を判断材料に入れる。

## 7. 判断への影響

- 「ソフトウェアは Python のみ」という推奨（P6 の条件付き承認）は維持できる。
- P6 の条件③（50Hz の確認）は、本書4章の測定項目で具体化できる。部品確定ゲート前の事前計測と、フェーズ7の正式な T04 の両方で同じ項目を測る。
- 部品を本発注する前に、Pi Zero 2W とサーボ1〜2個で周期を計測しておくとよい。フェーズ6のサーボ先行購入（T08）と同じ時期にできる【推定：追加の費用は Pi 約3〜4千円】。実機の通電・駆動はユーザーの承認のもとで人が行う。

## 8. 調べられなかったこと

- Waveshare の ST3215 Wiki とメモリマップ、および Robo9 の試験記事は、このセッションのネットワーク設定で接続できなかった（DNS エラー）。STS3215 の通信タイムアウト機能の有無は、Feetech の公式資料か実機（#14、T08）で確認する。
- Open Duck の実機での周期ばらつきの計測値。
- rustypot の aarch64 wheel の有無。

## 出典

- Open_Duck_Mini_Runtime v2：`scripts/v2_rl_walk_mujoco.py`、`mini_bdx_runtime/mini_bdx_runtime/rustypot_position_hwi.py`、`raw_imu.py`、`onnx_infer.py`（https://github.com/apirrone/Open_Duck_Mini_Runtime/tree/v2 ）
- 方策ファイル：https://github.com/apirrone/Open_Duck_Mini （commit b23317a、`BEST_WALK_ONNX_2.onnx`）。手元で解析・計測（ファイルは本リポジトリに含めていない）
- STS3215 のレジスタ表（第三者）：https://github.com/commanderfun/STS3215/blob/main/REGISTER_REFERENCE.md
- SYNC_READ の時間：https://github.com/iory/feetech-cli/pull/3 、https://github.com/iory/actuo/pull/6
- rustypot：https://docs.rs/crate/rustypot/latest 、https://github.com/pollen-robotics/rustypot
- feetech-servo-sdk：https://pypi.org/project/feetech-servo-sdk/ 、https://libraries.io/pypi/feetech-servo-sdk
- Zero 2W のリアルタイム性：https://siliconwit.com/learn/embedded-linux-rpi/system-services-process-management/ 、https://github.com/atrex66/ninjaLinux-zero2w-zero-disp-7a 、https://www.mdpi.com/2073-431X/10/5/64
- PREEMPT_RT と Raspberry Pi カーネル：https://itsfoss.com/news/linux-kernel-6-12/ 、https://www.raspberrypi.com/documentation/linux/kernel/building.html 、https://www.forum.linuxcnc.org/9-installing-linuxcnc/54969-rpi-5-with-6-12-preempt-rt-using-posix-non-realtime?start=10
- BNO055 と Pi の I2C：https://learn.adafruit.com/raspberry-pi-i2c-clock-stretching-fixes?view=all 、https://softsolder.com/2018/09/04/raspberry-pi-i2c-bus-timing-vs-bno055-clock-stretching/ 、https://www.bosch-sensortec.com/media/boschsensortec/downloads/application_notes_1/bst-bno055-an012.pdf
- onnxruntime の Zero 2W への導入例：https://www.hackster.io/boundless-expanse/object-recognition-on-raspberry-pi-zero2w-df3277
