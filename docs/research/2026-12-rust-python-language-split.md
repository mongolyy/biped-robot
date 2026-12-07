# 学習と実機の言語構成（Python・Rust・C++）の調査

- 日付：2026-12-06
- 目的：学習（PC）と実機ランタイム（Pi Zero 2W）の言語の分担を決める材料を集める。ユーザーが「Rust の方が速そう、組み込みと相性がよさそう」として Rust 中心を検討したことがきっかけ。
- 位置づけ：机上調査（researcher サブエージェントの調査を統合）。実測はしていない。
- 凡例：【事実】一次情報で確認／【推定】推論／【未検証】未確認
- 結論の扱い：本調査をもとに ADR-0015 を作成した（2026-12-07、ユーザー承認）。

## 1. 結論

- **速さは言語を変える理由にならない。** 学習の重い処理は MuJoCo（C）と PyTorch（C++）の中で動く【事実】。PyO3 の呼び出しの追加コストは数十 ns【事実：古い版の計測】。SB3 PPO を CPU で回すときのボトルネックは PyTorch の更新と VecEnv と見ている【推定。#40 で測る】。
- **実機側でも速さは決め手にならない。** STS3215 は位置を内部で制御し、Pi は 50Hz で目標位置を送る。Python で 1 周期 4〜9ms と見積もっている【推定】（docs/research/2026-12-python-onboard-control-feasibility.md）。
- **言語を分けると、観測・行動の計算が二重になり、ずれが起きる。** 原因は言語の違いではなく二重実装である。
- 比べた案と評価：

| 案 | 内容 | 評価 |
|---|---|---|
| ① Python に統一 | 学習も実機も Python。共通のモジュールを両方で使う | 前例あり（Open Duck Mini v2）。ずれが起きない。手間が最も少ない。弱点は型で安全機能の誤りを防ぎにくいこと、GC |
| ② 学習 Python・実機 Rust（ADR-0013） | 二重実装を golden file で照合 | 型で安全機能を守れる。二重実装とビルドの手間が残る |
| ③ 共通部品を Rust、PyO3 で学習側から使う | 物理は Python の MuJoCo。観測・行動・報酬・終了・制限器を Rust | 実現できる。成熟した事例は見つからず、ビルドが最も複雑 |
| ③' ③に加えて MuJoCo も Rust から呼ぶ | mujoco-rs | MuJoCo の版がずれる（後述）。勧めない |
| ④ Rust に統一 | 学習も Rust | 実績のある PPO が無い。勧めない |
| ⑤ 学習 Python・実機 C++ | 大型の脚ロボットで多い【推定：一般的な傾向】 | 1kHz 級のトルク制御が要らない本構成では利点が小さい。ユーザーがレビューできない |

## 2. MuJoCo の Rust バインディング（確認日 2026-12-06）

| 候補 | 対応 MuJoCo | 最新・活動 | 備考 |
|---|---|---|---|
| mujoco-rs（davidhozic） | 3.17.0 | 7.2.0+mj-3.17.0（2026-11-29）、最終コミット 2026-11-30 | 本体に 1〜2 か月遅れで追随【事実】。モデル読込、step、qpos・sensordata、ビューア。aarch64・WSL2 の記載は見つからず |
| rusty_mujoco | 3.10.0 | 0.4.0（2026-07-16） | 低レベルのラッパー |

- 【事実】MuJoCo 本体は 4.0.0（2026-11-06）、4.1.0（2026-12-01）。本プロジェクトの uv.lock は mujoco 4.1.0。mujoco-rs は 4.x に未対応。
- 【推定】Python の mujoco と同じプロセスに別の版の libmujoco を読み込むと、シンボルの衝突や挙動の差が起き得る。
- 出典：https://github.com/davidhozic/mujoco-rs 、https://crates.io/api/v1/crates/mujoco-rs 、https://github.com/rust-control/rusty_mujoco 、https://github.com/google-deepmind/mujoco/releases

## 3. PyO3 で RL 環境を作った事例

- 【事実】gymnasium_rs（Rust の環境を Python の Gymnasium から使う）は 0.1 前のプレリリース。https://github.com/AndrejOrsula/gymnasium_rs
- 【事実】MuJoCo＋SB3 と組み合わせた成熟した事例は見つからなかった。
- 【事実】rust-numpy で numpy 配列を ndarray のビューとして借用できる。https://github.com/PyO3/rust-numpy
- 【事実】MuJoCo の Python バインディングは内部のメモリをコピーせずに numpy 配列として見せ、`mj_step` 中は GIL を解放する。`mujoco.batch.Batch` は複数のシミュレーションをスレッドプールで並列に動かす。https://raw.githubusercontent.com/google-deepmind/mujoco/main/doc/python.rst
- 【事実】EnvPool（C++ のベクトル化環境）でも 12 コアでは gym の約 3 倍（作者の計測）。https://arxiv.org/abs/2206.10558v1

## 4. Rust の強化学習ライブラリ

| 候補 | 基盤 | 最新 | 状況 |
|---|---|---|---|
| thrust-rl | burn | 0.4.0（2026-07-10） | 小規模。以降の更新なし |
| ModuRL | candle | 0.1.0（2026-08-25） | 「開発初期」と明記 |
| border | tch・candle | 0.0.8（2025-05-17） | 約 1 年半更新なし |
| tch-rs の例 | libtorch | tch 0.27.0（2026-11-10） | 環境は Python の gym を呼ぶ |

- 【事実】MuJoCo の歩行タスクで再現性を確かめた Rust の PPO は見つからなかった。

## 5. Rust での ONNX 推論（aarch64）

- 【事実】tract-onnx 0.23.11（2026-11-27）。ARMv6〜8 に対応し、Cortex-A7〜A55 でベンチマークを回している。https://github.com/sonos/tract
- 【事実】ort は 2.0.0-rc.15（2026-10-19）、安定版なし。https://crates.io/api/v1/crates/ort
- 【事実】Pi Zero 2W で Python の onnxruntime を動かした例はある。Rust から Pi Zero 2W で推論した報告は見つからなかった。

## 6. 未検証事項

- 自機の環境で、SB3 PPO の 1 ステップのうち環境側が占める割合（#40 で測る）。
- Pi Zero 2W で Python＋numpy＋onnxruntime＋サーボ通信のメモリ、GC の停止、周期のばらつき（ADR-0015 決定 34 の試作）。
- 調査時のネットワーク設定で docs.rs、pyo3.rs、mujoco.readthedocs.io などに接続できず、一部の公式ドキュメントは読めていない。
