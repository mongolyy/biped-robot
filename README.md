# biped-robot

下半身型二足歩行ロボットの個人開発プロジェクト。概要と開発ルールは [CLAUDE.md](CLAUDE.md)、計画は [docs/wbs.md](docs/wbs.md) を参照。

## 学習済み方策による二足歩行

[![MuJoCoで調整後のロボットが歩く10秒間の動画。下段に移動軌跡を表示](docs/media/ppo-walk.webp)](docs/media/ppo-walk.mp4)

[調整後の歩行動画を見る（MP4・10秒）](docs/media/ppo-walk.mp4)

追加学習したPPO方策で、10秒間に **35歩で1.765 m** 前進しました。終了時の横ずれは **5.3 cm** で、転倒はありませんでした。

MuJoCoの公称条件（seed 1000）での1試行です。電流相当トルクの推定ピークは1.342 N·mで、実機向けの目安（1.339 N·m）をわずかに超えています。

[歩行から停止するデモの実行方法と検証結果](docs/test/walk-stop.md)（推奨版の重みが必要）

## まず10秒歩かせる（学習済みファイル不要）

[uv](https://docs.astral.sh/uv/getting-started/installation/) を用意し、WSL2 Ubuntu または Linux でこの版のプロジェクト直下から実行します。配布用ZIPには歩行に必要なモデルを同梱しています。Gitで取得した場合だけ、先に `git submodule update --init third_party/open_duck_mini` を実行してください。

```bash
uv sync --locked
uv run biped-walk
uv run biped-walk --render
```

最初の実行は数値のみ。最後のコマンドは追従カメラで表示します（WSLgなどの画面とOpenGLが必要）。実機の接続は不要です。実機用の候補は[購入先・数量・予算](docs/bom/shopping.md)にまとめました。

- Linux CPU、MuJoCo、自機モデル、公称値、固定初期姿勢での1試行で、10秒間に1.760 m前進（平均0.176 m/s）、横ずれ+0.044 m、33歩、支持脚交代32回、転倒なし。歩数はT03の接地力判定。支持脚交代は片足が1 N超、反対が0 Nのサンプルを抜き出し、左右が変わった回数です。
- 自由な胴体と床接触を含む物理計算です。50 Hzで10軸に目標角を与え、左右の位相を半周期ずらします。周期・平均姿勢・正弦波の係数はCMA-ESで前進距離、横ずれ、転倒、電流相当トルクを見ながら調整し、固定値を収録しました。実行時の探索はありません。
- ADR-0018の電流相当トルク推定で全関節中最大のRMSはストール比28.0%、ピーク61.0%。この平地デモでは目安の1/3と70%以内です。外乱に応じた姿勢補正はなく、学習方策の10試行評価（T03）、実機の部品確定、実機歩行はいずれも別途必要です。実機には指令を転用しないでください。

### 頭部の Waveshare 1.54インチ液晶

`uv run biped-walk --render` で固定頭部の正面に静止した顔を表示します。既定では質量分布を維持します。
例えば `uv run biped-walk --render --display-mass-g 15` で、仮に頭部の15 gを液晶位置へ移した場合を比較できます。
[取付イメージと10秒歩行の比較](docs/test/waveshare.md)を参照してください。

### 既存の学習結果を表示する

このリポジトリで学習した信頼できる `model.zip`（展開不要）と同じ実行の `config.json` を `runs/my_walk/` に置きます。任意で `metadata.json` も置けます。評価結果の `eval.json` が更新されるので、元データを残す場合はコピー先で実行します。

```bash
uv run biped-eval runs/my_walk --episodes 1 --render
```

以下のセットアップはGitから取得して開発・学習する場合の説明です。配布用ZIPのモデルはデモ用の抜粋です。Git管理情報や上流全体を参照する試験はGitチェックアウトで行ってください。

## シミュレーション環境のセットアップ（WSL2 Ubuntu）

前提：Windows 11 + WSL2 Ubuntu。GPUは不要。

1. uv をインストールする（未導入の場合）

   公式のインストール手順に従う：https://docs.astral.sh/uv/getting-started/installation/

   インストール後、`uv --version` が表示されることを確認する。

2. リポジトリを取得し、依存関係を uv.lock どおりに導入する（Python 3.12 も uv が自動で用意する）

   ```bash
   git clone https://github.com/mongolyy/biped-robot.git
   cd biped-robot
   uv sync --locked
   ```

   Open Duck Mini の実体（`third_party/open_duck_mini`、約 176MB）はテストと T01 には不要です。使うときだけ `git submodule update --init third_party/open_duck_mini` を実行します。出所とライセンスは [docs/research/reuse-register.md](docs/research/reuse-register.md) です。

3. テストを実行する（T01）

   ```bash
   uv run pytest
   ```

4. 描画なしでシミュレーションを実行し、速度を測る

   ```bash
   uv run biped-sim-check --steps 10000
   ```

5. 画面に表示する（WSLg）

   ```bash
   uv run biped-sim-check --render --steps 2000
   ```

   ランダムな行動を与えているため、Walker2d はすぐに転びます。これは正常な動作です（歩行は学習後に確認します）。
   自機モデルは `--env BipedWalk-v0` を付けます。表示中は制御周期（20 ms）に合わせて実時間で進みます。
   学習済みモデルの動きは `uv run biped-eval runs/<run_id> --render` で表示できます（評価結果も通常どおり保存されます）。

6. 学習・保存・評価する（T02）

   正式な 10 万ステップの判定は NucBox K6（WSL2）で行う。手順と未実施の記録は [docs/test/results/T02.md](docs/test/results/T02.md)。

   ```bash
   uv run biped-train --timesteps 100000 --seed 0
   uv run biped-eval runs/<run_id>
   ```

   結果は `runs/<run_id>/`（Git 管理外）に保存されます。

7. 自機モデルを学習し、仮想歩行（T03-b）と関節トルク（#41）を評価する

   手順は [docs/test/results/T03.md](docs/test/results/T03.md)。

   ```bash
   uv run biped-train --env BipedWalk-v0 --timesteps 50000000 --n-envs 4 --seed 0
   uv run biped-t03 runs/<run_id>
   uv run biped-torque runs/<run_id>/t03_nominal.json
   ```

## 構成

| パス | 内容 |
|---|---|
| src/biped/sim_check.py | シミュレーションの動作確認（T01） |
| src/biped/train.py・evaluate.py・runmeta.py | PPO 学習、独立評価、run メタデータ（T02） |
| src/biped/t03.py・torque.py | 仮想歩行の評価（T03-b）、関節トルクとゲートの比較（#41） |
| tests/ | pytest |
| docs/ | 要件・設計・ADR・調査・試験・WBS |
| third_party/open_duck_mini | Open Duck Mini の submodule（ADR-0010）。記録は docs/research/reuse-register.md |

## 日本語会話の試作

[Muse Spark と会話し、画面で二足モデルの動作を確認する](scripts/muse/README.md)（実機未接続、初期設定は定型応答）
