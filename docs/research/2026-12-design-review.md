# 設計レビュー記録（要件定義書・基本設計書 初版案）

- 日付：2026-12-03
- 対象：docs/requirements/biped_requirements.md（初版案）、docs/design/biped_basic_design.md（初版案）
- 状態：レビュー済み・指摘の反映待ち（反映案は docs/requirements/change_proposal_v0.2.md）
- 凡例：【事実】出典・文書で確認済み／【推定】計算・経験則による見積もり／【未検証】実測・見積取得が必要

数値の多くは推定値です。フェーズ3〜4の実測（T07）と部品見積で置き換えてください。

---

## 1. 整合性レビュー（要件 ⇔ 基本設計 ⇔ CLAUDE.md）

| # | 区分 | 指摘 | 提案 |
|---|---|---|---|
| C1 | 矛盾 | 安全停止の定義が決まっていない。F06は「100msで安全停止処理を開始」、基本設計は「非常停止で駆動電源を遮断→脚が崩れる」。ソフトウェアによる安全停止がトルクOFF（崩れる）なのか、現在位置の保持なのか、ゆっくりしゃがむのかが書かれていない | 停止カテゴリを分ける（Cat0＝電源遮断、Cat1＝制御停止後にトルクOFF、Cat2＝姿勢保持）。それぞれに使う異常を対応づける |
| C2 | 矛盾 | 電源の扱いが一致しない。要件の予算には「電源・バッテリー」があるが、基本設計ではバッテリーは後工程。F07がテザー給電でもよいかが決まっていない | F07はテザー給電・USB有線で可、と明記する（推奨） |
| C3 | 不整合 | フェーズの体系が3つある（CLAUDE.mdの9フェーズ、要件の4段階/12週、基本設計の手順）。対応関係がない | 9フェーズに統一し、要件の段階はマイルストーンとして対応づける（§6） |
| C4 | 不整合 | 文書の置き場所がCLAUDE.mdの定め（docs/requirements, docs/design）と違っていた | **対応済み**：git mv で移動し、CLAUDE.mdの参照を更新 |
| C5 | 不整合 | 基本設計の「uv init biped-robot」は新しいディレクトリを作ってしまう。リポジトリは既にある | リポジトリのルートで `uv init --package` を実行する形に直す |
| C6 | 受入基準 | F04「前進1m」の測定方法、F07「支持具非荷重」の判定方法、「歩」の定義、試行の初期条件がない | 試験仕様書で測定方法・判定者・記録方法を定義する |
| C7 | 受入基準 | F04（10秒・1m）とF07（5歩）では指標の単位が違い、シミュレーションと実機を比べにくい | F04にも歩数・平均速度・横ずれを併記する |
| C8 | 不足 | 起動時の挙動を定めていない（電源投入時にサーボが保存位置へ飛ぶ、トルクONのまま、など） | 「電源投入時トルクOFF、ARM操作でのみ駆動」を要件に追加する |
| C9 | 不足 | 状態機械に ESTOP と CALIBRATION がない。FAULTからの復帰手順も未定義 | 遷移表を詳細設計に入れる |
| C10 | 設計 | 観測45次元に歩容の位相がない。小型二足のRLでは一般に使われる（Open Duck Mini は参照モーションを使う【事実】） | 位相 sin/cos（2次元）を入れるかどうかを ADR で判断する |
| C11 | 設計 | 関節角速度は、STS3215では値が粗くノイズが大きい【推定】 | シミュレーションで同じ量子化とノイズを加える |
| C12 | 設計 | 50Hzの実機ループで、周期を誰が握るかが書かれていない（Windowsのジッタ・USB遅延が入る） | MCUを周期の主にする（ADR-0006） |
| C13 | 設計 | アクチュエータモデル（サーボのPゲイン、バックラッシュ、速度上限、トルク-速度特性）の同定工程がない | サーボ同定（sysID）を工程に加える（ToddlerBot・Open Duck Mini も実施【事実】） |
| C14 | 体裁 | 版数の表記（要件v0.1 ⇔ 初版案）が揃っていない | 版数と改訂履歴の表を追加する |

## 2. 技術的実現可能性

**結論【推定】**：シミュレーション（F01〜F04）は既存PCで実現できる見込みが高い。実機歩行（F07）は、高さ35〜40cm・質量2.5kg以下に抑えればSTS3215級で前例があり実現可能。ただしトルクの余裕は小さく、予算にも余裕がない。

- **前例【事実】**：Open Duck Mini v2 は高さ約42cm、Feetech STS3215 とRaspberry Pi Zero 2Wで構成され、RL歩行を実機で達成している [5][6]。
- **トルクの概算【推定】**：機体3.0kg、片脚支持、膝のモーメントアームを5cmとすると、3.0×9.81×0.05 ≈ 1.5Nm（≈15kg·cm）。STS3215（12V版）はストールトルク30kg·cm ≈ 2.9Nm、ストール電流2.7A [7]。連続使用の目安をストールの1/3〜1/2とすると1.0〜1.5Nmで、**静的にほぼ限界、動的には不足し得る**。
  - 対策：質量2.5kg以下を目標にする、膝を深く曲げない歩容にする、片脚試験で温度と電流を確認する。
- **電流【推定】**：最悪値（全軸ストール）は12×2.7A ≈ 32A、通常歩行は5〜10A程度。初期は12V/10A級の電流制限付き安定化電源とし、ヒューズを入れる。
- **通信【推定・未検証】**：1Mbpsのバスで12軸に一括書き込み（sync write）するのは1ms未満。位置の読み出しを個別に行うと12×約0.5〜1ms。sync read が使えるかどうかはファームウェアの版による【未検証】。20ms周期には収まる見込み（T04で実測）。
- **方策の推論【推定】**：MLP（45→256→256→12）はPC上で1ms未満。

## 3. 不足要件・リスク

### 不足している要件
- 目標の機体質量・寸法・重心高さ
- 目標歩行速度と旋回の要否
- 床材と試験区域の広さ
- 連続運転時間
- サーボ温度の上限（数値）
- 試験時の関節速度・トルク制限
- ログの周期と容量
- 作業者の安全手順（チェックリスト）
- 1週あたりの作業時間（スケジュールの前提）
- OSS資産のライセンス方針

### リスク

| リスク | 影響 | 確度 | 対策 |
|---|---|---|---|
| サーボの連続トルク・熱が不足 | 高 | 中〜高 | 質量バジェットの管理、片脚の熱試験、10自由度化の検討、予備サーボ |
| Sim-to-Realの差（サーボの応答・バックラッシュ・遅延） | 高 | 高 | sysID、遅延とPゲインのランダム化、参照モーション |
| CPU学習のサンプル効率 | 中 | 中 | §4の判断ゲート |
| 予算超過（電源・治具・送料・予備品の見落とし） | 中 | 高 | BOMを先に作り見積を取る |
| WSL2のUSB接続の不安定さ（usbipdは再接続で切断され得る）【事実】[10] | 中 | 中 | 実機ホストはWindowsネイティブを第一候補にする（ADR-0007） |
| 12週スケジュールが楽観的 | 中 | 高 | 作業時間を前提にWBSを引き直す |
| 転倒・挟み込み・発熱による事故 | 高 | 低〜中 | 物理非常停止、電流制限電源、支持ガントリー、無人試験禁止 |

### 予算の見直し【推定・未検証、要見積】
現行の予算表には次の項目が明示されていない。

| 項目 | 概算 |
|---|---|
| バス変換基板 | 約1.5〜2千円 |
| IMU（BNO085等） | 約3〜4千円 |
| 安定化電源（12V10A） | 約5〜8千円 |
| 非常停止スイッチ・コンタクタ・ヒューズ | 約3千円 |
| 予備サーボ2個 | 約7千円 |
| 支持ガントリーの材料、送料 | 未見積 |

サーボ36,000円は12個×3,000円の前提で、国内価格では足りない可能性がある。**予備費22,000円の大半はここで消える見込み。**

## 4. 現PCスペック（7840HS 8C16T / 16GB / GPUなし）で可能な範囲

| 項目 | 評価 |
|---|---|
| Walker2d PPO 100万ステップ | 【推定】8並列で1〜3k steps/s、10〜20分程度。T07で実測する |
| 独自3D二足＋ドメインランダム化 | 【推定】数千万〜1億ステップ（Open Duck はGPUで3億ステップ【事実】[5]）。CPUで2〜5k steps/sなら、5千万ステップで3〜7時間。夜間バッチで実行できるが、報酬調整の試行回数は限られる |
| RAM 16GB | 【推定】12並列以下なら十分。WSL2のメモリ上限（.wslconfig）は要調整 |
| MJX on CPU | 【事実】公式に挙がっている対象はGPU/TPU/Apple Silicon。MuJoCo WarpはNVIDIA GPU向け [8][9]。CPUで速いという根拠がないため採用しない |
| 対象外 | Isaac Lab、数千環境の並列、視覚入力、大規模な地形カリキュラム |

**判断ゲート**：フェーズ5で独自モデルが5千万ステップ（または24時間）以内に「10秒間転倒しない」水準に届かない場合、次の順に検討する。
1. 参照モーション・模倣報酬の導入
2. 自由度の削減
3. クラウドGPUの一時利用（別途承認・費用発生）

## 5. 推奨システムアーキテクチャ

```
[WSL2] 学習: MJCF → biped.envs (Gymnasium) → SB3 PPO(CPU, SubprocVecEnv N=8〜12) → policy + config + run_meta
                                   ↑ actuator model (sysID結果: Kp, 遅延, バックラッシュ, 速度上限)
[Windows native] 実機ホスト: policy推論 → control(単位変換・制限・フィルタ) → hardware(シリアル・CRC・ログ)
                                   ↕ USB serial (MCUが50Hz周期の主)
[ESP32-S3] firmware: 50Hzタイマー → STATE送信 → CMD受信/鮮度判定 → 指令制限 → サーボバス
                     watchdog / 状態機械(DISARMED→READY→ACTIVE→FAULT, ESTOP) / IMU読み出し
[HW] 12V電流制限電源 → ヒューズ → 物理E-stop(コンタクタ) → サーボ電源。MCU/IMUは別系統
```

1. MCUを周期の主にする。CMDの欠落が100ms続いたらFAULTに入り、Cat1停止する。
2. シミュレーションと実機で同じ `RobotInterface`（observe/act）を使い、ログ再生による回帰テストを可能にする。
3. アクチュエータモデル層を置き、sysIDで求めたパラメータを設定ファイルで渡す。
4. 実機ホストはWindowsネイティブを第一候補にする。WSLとの比較はT04で実測する。
5. 依存関係は gymnasium[mujoco], stable-baselines3, tensorboard, pyserial, pytest に限る。

## 6. フェーズ別の成果物・完了条件

| # | フェーズ | 主な成果物 | 完了条件 | 要件の段階との対応 |
|---|---|---|---|---|
| 1 | 要件・基本設計レビュー | 本書、要件v0.2・基本設計v0.2、ADR | C1〜C14が処理済み、承認 | — |
| 2 | 詳細設計・計画 | 詳細設計書、WBS、試験仕様書、BOMと見積 | 各試験に判定基準がある、BOM≤10万円（見積根拠つき）、承認 | — |
| 3 | MuJoCo環境構築 | uvプロジェクト、Walker2dのreset/step、pytest | T01合格 | 段階1 |
| 4 | 既存モデルでの強化学習 | train/evaluate、run_meta、PC性能測定 | T02・T07合格 | 段階1 |
| 5 | 独自ロボットのシミュレーション | 独自MJCF、トルク・電流の推定 | T03合格、関節トルクが定格の内側、§4のゲート | 段階2 |
| 6 | 機構・電気設計 | CAD、配線図、非常停止回路、ファーム設計、サーボsysID | 部品確定ゲート合格、承認後に発注 | 段階2〜3 |
| 7 | 実機製作 | 片脚→両脚、ファーム、ホスト | T04・T05合格 | 段階3〜4 |
| 8 | Sim-to-Real | sysIDを反映したモデル、支持具上での試験記録 | 吊り下げ状態でsimと実機の関節軌跡の誤差が基準内 | 段階4 |
| 9 | 総合試験 | T06記録、費用集計、振り返り | F07判定 | 段階4 |

## 7. 文書整備計画

| 文書 | パス | 時期 |
|---|---|---|
| 設計レビュー記録（本書） | docs/research/2026-12-design-review.md | 作成済み |
| OSS調査 | docs/research/oss-biped-survey.md | 作成済み |
| 要件・基本設計の変更提案 | docs/requirements/change_proposal_v0.2.md | 作成済み（承認待ち） |
| ADR 0001・0003〜0010 | docs/adr/ | 草案作成済み（0001以外は Proposed）。番号は 2026-12-03 の繰り下げ後 |
| 詳細設計書（sim_rl / control_comm / safety / data） | docs/design/ | フェーズ2 |
| WBS | docs/wbs.md | フェーズ2（週あたり作業時間の回答後） |
| 試験仕様書（T01〜T10） | docs/test/test_spec.md | フェーズ2 |
| BOM | docs/bom/bom.md | フェーズ2 |

## 8. ユーザーの判断待ち事項

1. 自由度：12を維持するか、10自由度（Open Duck型）と比較するか（ADR-0005）
2. F07をテザー給電・USB有線で合格としてよいか
3. 1週あたりの作業時間
4. Open Duck Mini（Apache-2.0）の資産の流用可否（ADR-0010）

## 出典

1. MuJoCo Playground: https://arxiv.org/html/2502.08844v1
2. ToddlerBot: https://arxiv.org/abs/2502.00893 , https://toddlerbot.github.io
3. ToddlerBot (PMLR 305): https://proceedings.mlr.press/v305/shi25a.html
4. Berkeley Humanoid Lite: https://arxiv.org/html/2504.17249v1
5. Open Duck Mini: https://awesome.ecosyste.ms/projects/github.com%2Fapirrone%2FOpen_Duck_Mini , https://gitee.com/ncnynl/Open_Duck_Playground , https://hackaday.com/2025/04/05/disneys-bipedal-bdx-series-droid-gets-the-diy-treatment
6. https://dev.to/frankfu/understanding-reinforcement-learning-through-openduck-1if0
7. STS3215: https://docs.waveshare.com/ST3215_Servo , https://servodatabase.com/servo/feetech/sts3215
8. MJX: https://mujoco.readthedocs.io/en/stable/mjx.html
9. MuJoCo Warp: https://mujoco.readthedocs.io/en/stable/mjwarp
10. WSL USB: https://learn.microsoft.com/en-us/windows/wsl/connect-usb , https://developer.espressif.com/blog/espressif-devkits-with-wsl2/
11. HumanoidBench: https://arxiv.org/pdf/2403.10506
