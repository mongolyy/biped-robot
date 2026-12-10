# 流用資産台帳（Reuse Register）

ADR-0010 に基づき、流用・参照した外部資産を記録する。取り込み時には必ず commit ID を記入する。

- 確認日: 2026-12-03
- この確認でファイルを取り込んだのは R01 だけである。R02〜R04 は commit を記録し、コードはコピーしていない。
- 2026-12-04 追記：R03 の `v2_rl_walk_mujoco.py` を観測の並びの確認のため読み取り専用で参照した（Issue #17）。ファイルは取り込んでおらず、取得日は「—」のままである。
- 印の意味: 【事実】は確認した一次情報、【推定】はそこからの推論、【未検証】は未実施の確認。実行評価（シミュレーションでの動作確認）は未実施であり、成功とは扱わない。

## 台帳

| ID | 資産 | URL | ブランチ/タグ | commit | 取得日 | ライセンス | 用途 | 取り込み先 | 改変 | 状態 |
|---|---|---|---|---|---|---|---|---|---|---|
| R01 | Open_Duck_Mini | https://github.com/apirrone/Open_Duck_Mini | v2 | b23317a485b3cec7d8417f352478778b3475173c | 2026-12-03 | Apache-2.0 | CAD/STL、MJCF、ONNX方策 | third_party/open_duck_mini（git submodule） | 上流は無改変。`src/biped/model.py` がメモリ上で頭部系の関節を除き、`configs/joint_limits.yaml` の可動域を脚へ書き、自由関節を付ける（#39） | 取り込み済み（実行評価は未実施） |
| R02 | Open_Duck_Playground | https://github.com/apirrone/Open_Duck_Playground | main | b9be205ac64488c23504ca42e5ec790337adeec3 | — | 未確認（5ファイルのみ Apache-2.0） | 学習環境・報酬 | 未取得（参照のみ） | — | 調査済み |
| R03 | Open_Duck_Mini_Runtime | https://github.com/apirrone/Open_Duck_Mini_Runtime | v2 | 1d6ccf61859c3ff3f06a2d26e1456ad1404cdbce | — | 未確認 | 実機ランタイム | 未取得（参照のみ） | — | 調査済み |
| R04 | Open_Duck_reference_motion_generator | https://github.com/apirrone/Open_Duck_reference_motion_generator | main | 3d7bc6fd80e6c35587b2a5279314d946cf63456b | — | 未確認 | 参照モーション | 未取得（参照のみ） | — | 調査済み |

commit の確認日はいずれも 2026-12-03。取得日は、このリポジトリへファイルを取り込んだ日だけを書く。

上流 commit の committer 日付【事実、GitHub API】:

| ID | committer 日付 | 先頭行 |
|---|---|---|
| R01 | 2026-01-31 | Update README.md |
| R02 | 2025-08-05 | fix onnx export (by Skelmir) |
| R03 | 2026-11-29 | Update image docs: link to the current Supercharged image release (#46) |
| R04 | 2025-04-03 | readme |

## 記録ルール

- 状態は「調査済み → 評価中（実行確認） → 採用 → 取り込み済み」の順に更新する。
- 評価より先に取得する場合（フェーズ3.3）は「取り込み済み（実行評価は未実施）」と書き、未評価を成功として扱わない。
- ライセンスがリポジトリ単位で明示されていない資産はコピーしない（ADR-0010）。commit の記録はコピーではない。
- 「改変」欄には、パッチファイル名または改変内容の要約を書く。上流ツリーは編集せず、改変はパッチまたは `src/biped/` で行う。
- 安全性評価の結果は docs/test/ の試験記録へのリンクで示す。
- 取得日が「—」の行は、commit を照合しただけでファイルは置いていない。

## R01 の取得方法

Open_Duck_Mini は `third_party/open_duck_mini` の git submodule として固定した。URL は https://github.com/apirrone/Open_Duck_Mini.git 、追跡ブランチは `v2`、gitlink は上表の commit である。`.gitmodules` に同じ URL・path・branch を書いてある。

サブモジュールにした理由:

- ADR-0010 は、取り込む場合に `third_party/<name>/` へ改変せず置く、と定めている。Issue #13 は submodule または `third_party/` のいずれかを許している。path を `third_party/open_duck_mini` にした submodule は両方を満たす。
- この commit の blob 合計は 182,833,632 bytes で、作業ツリーは約 176MB だった【事実、`git trees` API と取得後の `du`】。最大ファイルは `print/mods/v2_Jaimes_Mods/Mini BDX V2 Jaimes Mods.step`（63,876,418 bytes）で、GitHub が警告する 50MB を超える。履歴に実体をコピーすると、本リポジトリが恒久的にその容量を抱える。
- 下記 U04〜U08 は、親リポジトリが Apache-2.0 でも個別資産への適用が未確認である。未確認の実体は本リポジトリの git オブジェクトにしていない。submodule は上流の commit を指し、本リポジトリのオブジェクトとしては gitlink だけを持つ。

初期化:

```bash
git submodule update --init third_party/open_duck_mini
```

`tests/test_inspect_mjcf.py` と `tests/test_model.py` のモデル試験は、このサブモジュールの MJCF を読む。未初期化のときは skip され、pytest が成功しても F03（自機モデルの読み込み、10自由度、質量、関節制限、接触）は確認されていない。`tests/test_model.py` の可動域ファイルの検査（非有限値の拒否）と、T01（Walker2d）のテストはサブモジュールを使わない。

CI（`.github/workflows/ci.yml`）は `actions/checkout` の既定のまま submodule を取得しない。そのため CI の pytest 成功は F03 の確認を含まない。`uv run ruff` は `third_party/` を除外する（サブモジュールを初期化しても上流の Python を検査しない）。

この commit に含まれる主なパス【事実】:

| パス | 内容 |
|---|---|
| `LICENSE` | Apache License 2.0 の条文。NOTICE ファイルは無い |
| `mini_bdx/robots/open_duck_mini_v2/` | `robot.xml`、`robot_motors.xml`、`scene.xml`、`scene_position.xml`、`robot.urdf` と STL |
| `mini_bdx/robots/bdx/` | 別モデルの URDF / MJCF / STL |
| `BEST_WALK_ONNX.onnx`、`BEST_WALK_ONNX_2.onnx` | 追跡されている学習済み方策。`.gitignore` に `*.onnx` があるため、これ以降の追加は無視される |
| `print/` | 印刷用 STL とコミュニティ改変（`print/mods/`） |
| `experiments/` | README が「文書化されていない古い実験」と書いているスクリプト |
| README の Onshape URL | CAD 原本。git には含まれない |

上流ファイルは変更していない。

## ライセンスと NOTICE

### R01 Open_Duck_Mini

【事実】

- GitHub の license API は、このリポジトリを `Apache-2.0` と返す（2026-12-03）。
- リポジトリ直下の `LICENSE` は Apache License Version 2.0 の標準条文である。付録の著作権行は `Copyright [yyyy] [name of copyright owner]` のテンプレートのままで、年と著作権者名は埋まっていない。
- `NOTICE`、`COPYING`、`COPYRIGHT` という名前のファイルは無い。`thanks.md` は関係者の氏名一覧であり、Apache-2.0 の NOTICE ファイルではない。
- ソース・MJCF・URDF に、ファイル単位の Apache 定型文や SPDX は無い。`LICENSE` を除く作業ツリーを、大文字小文字を無視した ASCII で `copyright`、`license`、`apache`、`SPDX`、`all rights reserved` について検索し、該当は 0 件だった。UTF-16 など他の符号化は【未検証】。
- `setup.cfg` の author は Antoine Pirrone である。GitHub ユーザー `apirrone` の表示名も Antoine Pirrone である。

NOTICE の扱い: Apache-2.0 第4条(d)の NOTICE 同梱義務は、NOTICE ファイルが存在しないため、この commit には適用されない【事実: ファイルが無い】。再配布や抜粋をするときは `LICENSE` を残す。ファイル単位の著作権表示は、検索した範囲では `LICENSE` 以外に無かった。`thanks.md` と `print/mods/` の README にある氏名は、NOTICE ではなくクレジットの依頼として残す（submodule はそれらを改変しない）。

`LICENSE` の付録が空欄でも、リポジトリ直下に Apache-2.0 の条文がある、という ADR-0010 の判断は維持する。著作権者の正式表記は空欄のままである（U08）。

### R02 Open_Duck_Playground

【事実】この commit のファイル一覧に `LICENSE`、`NOTICE`、`COPYING` は無い。GitHub license API は null。README と `pyproject.toml` にライセンス条項は無い。

作業ツリー 93 ファイルを同じ ASCII 検索したところ、Apache-2.0 の定型ヘッダがあるのは次の 5 ファイルだけだった。いずれも先頭が次の2行である。

```text
# Copyright 2025 DeepMind Technologies Limited
# Copyright 2025 Antoine Pirrone - Steve Nguyen
```

- `playground/common/randomize.py`
- `playground/open_duck_mini_v2/base.py`
- `playground/open_duck_mini_v2/constants.py`
- `playground/open_duck_mini_v2/joystick.py`
- `playground/open_duck_mini_v2/standing.py`

ヘッダは Apache-2.0 の標準定型文で、条文の URL は http://www.apache.org/licenses/LICENSE-2.0 を指す。`joystick.py` の docstring は "based on Berkeley Humanoid" と書き、`rewards.py` の docstring は https://github.com/google-deepmind/mujoco_playground の joystick 例を指す。README は https://github.com/kscalelabs/mujoco_playground に "Inspired from" と書く。

【事実、GitHub license API、2026-12-03】`google-deepmind/mujoco_playground` は Apache-2.0、`kscalelabs/mujoco_playground` は MIT。どの範囲がどちらの複製かは【未検証】（差分は取っていない）。

5 ファイル以外（報酬、推論、MJCF、`xmls/assets` の STL、`polynomial_coefficients.pkl` を含む）にライセンス表記は無かった。STL 28 個は Git LFS ではなく実ファイルで、先頭は `COLOR=` だった。リポジトリ単位のライセンスは未確認なので、5 ファイルも含めてコピーしていない。

### R03 Open_Duck_Mini_Runtime

【事実】この commit に `LICENSE`、`NOTICE`、`COPYING` は無い。GitHub license API は null。テキストと wav を含む 54 ファイルを同じ ASCII 検索し、該当は 0 件だった。wav のタグを専用パーサでは読んでいない【未検証】。

追跡されている非コード資産【事実、git trees】:

| パス | サイズ（bytes） |
|---|---|
| `scripts/polynomial_coefficients.pkl` | 3107886 |
| `mini_bdx_runtime/assets/lamp.wav` | 525954 |
| `mini_bdx_runtime/assets/lamp2.wav` | 525954 |
| `mini_bdx_runtime/assets/lamp3.wav` | 525954 |
| `mini_bdx_runtime/assets/happy1.wav` | 500074 |
| `mini_bdx_runtime/assets/happy3.wav` | 485144 |
| `mini_bdx_runtime/assets/beep2.wav` | 227864 |
| `mini_bdx_runtime/assets/happy2.wav` | 120594 |

`setup.cfg` の依存【事実】:

- `pypot @ git+https://github.com/pollen-robotics/pypot@support-feetech-sts3215`
- `rustypot==0.1.0`。https://github.com/pollen-robotics/rustypot の license API は Apache-2.0

`pypot` のブランチ `support-feetech-sts3215`（commit `f6d305e70e1640f66188b256dfd1dcfeb8ab8a59`）の `LICENSE.txt` は GNU GPL v3 の条文である【事実】。`pollen-robotics/pypot` の既定ブランチの license API も GPL-3.0 である。Runtime 自体にライセンスが無いため、GPL の依存を import したときの扱いをこの台帳では判断しない。コピーしていない。

README は、配布イメージがこのリポジトリのコードそのものではなく、MaxMakesStuff のフォーク上の "OpenDuck Supercharged" だと書く。イメージのライセンスは未確認。URL: https://github.com/maxmakesstuff/Open_Duck_Mini_Runtime/releases

2026-12-04（Issue #17）：`scripts/v2_rl_walk_mujoco.py` と `mini_bdx_runtime/rl_utils.py` を GitHub から読み取り専用で参照し、ONNX 方策の観測 101 次元の並びだけを確認した。コードはコピーしておらず、`src/biped/play_onnx.py` は本リポジトリで書いた。`polynomial_coefficients.pkl` は取得していない。状態は「参照のみ」のまま。

### R04 Open_Duck_reference_motion_generator

【事実】この commit に `LICENSE`、`NOTICE`、`COPYING` は無い。GitHub license API は null。README と `pyproject.toml` にライセンス条項は無い。`.gitattributes` は `*.stl` と `*.part` を Git LFS にしている。LFS の実体はダウンロードしていない（ポインタ 110 STL + 45 part を確認）。ポインタとテキストを含む 185 ファイルの ASCII 検索で、ライセンス語の該当は 0 件だった。LFS 実体の中身は【未検証】。

README は Rhoban の Placo を使うと書く。https://github.com/Rhoban/placo の license API は MIT【事実】。どこまでが Placo のコードかは【未検証】。コピーしていない。

## ライセンス未確認の資産

ライセンスが個別に未確認のものは `third_party/` や `src/` へコピーしない。R01 の submodule は上流を指すだけで、U04〜U08 の個別の許諾にはならない。

| ID | 資産 | 区分 | 確認したこと | 未確認の点 |
|---|---|---|---|---|
| U01 | Open_Duck_Playground 一式（R02 の commit） | リポジトリに LICENSE が無い | 上記 R02。5 ファイルだけ Apache-2.0 ヘッダがある | 残りのコード、MJCF、STL、pkl のライセンス。DeepMind 版・kscale 版のどちらをどの範囲で複製したか |
| U02 | Open_Duck_Mini_Runtime 一式（R03 の commit） | リポジトリに LICENSE が無い | 上記 R03。ASCII 検索は 0 件 | コード、wav、pkl、Supercharged イメージのライセンス。GPL-3.0 の pypot を依存にしたときの扱い |
| U03 | Open_Duck_reference_motion_generator 一式（R04 の commit） | リポジトリに LICENSE が無い | 上記 R04。LFS 実体は未取得 | コードと LFS メッシュのライセンス。Placo（MIT）由来の範囲 |
| U04 | Onshape の CAD 原本 | 親は Apache-2.0。原本は git 外 | README の URL のみ。個別のライセンス文はリポジトリ内に無い | Apache-2.0 が Onshape 文書に及ぶか。URL: https://cad.onshape.com/documents/64074dfcfa379b37d8a47762/w/3650ab4221e215a4f65eb7fe/e/0505c262d882183a25049d05 |
| U05 | R01 内の STL / メッシュ | 親は Apache-2.0。メッシュ個別の LICENSE は無い | `mini_bdx/robots/` と `print/`。ASCII 検索ではライセンス語が無い。`robot.xml` の model 名は `onshape` | 次のファイル名の形状が出所の異なる部品 CAD かどうか、および Apache-2.0 が及ぶか。`raspberrypizerow.stl`、`rasp_spacer.stl`、`bno055.stl`、`usb_c_charger.stl`、`micro_usb_2_0_connector__ab_rec.prt.stl`、`wj-wk00-0122topcabinetcase_95.stl`、`wj-wk00-0123middlecase_56.stl`、`wj-wk00-0124bottomcase_45.stl`。ファイル名から部品を推測しているだけで、出自の照合は【未検証】 |
| U06 | ONNX 方策 `BEST_WALK_ONNX.onnx`、`BEST_WALK_ONNX_2.onnx` | 親は Apache-2.0。方策個別の LICENSE は無い | 両方とも R01 の commit で追跡されている。ASCII 検索ではライセンス語が無い | 学習済み重みにリポジトリの Apache-2.0 が及ぶか |
| U07 | `print/mods/` のコミュニティ改変 | 親は Apache-2.0。改変者の SPDX は無い | `print/mods/Justins_Park_Head_Mod/README.md` は作者を Justin Andrews（Codezombie23）とし、利用・remix 時のクレジットを求めている。`print/mods/v2_Jaimes_Mods/README.md` は作者を Jaime Machuca（jmachuca77）とし、同様にクレジットを求めている。GitHub ユーザー `Codezombie23` と `jmachuca77`（表示名 Jaime Machuca）は存在する。`Codezombie23` の表示名は null で、README の氏名との一致は【未検証】 | 改変部分がリポジトリの Apache-2.0 に含まれるか、別条件か |
| U08 | R01 の著作権者表記と NOTICE の不在 | ライセンス種別は Apache-2.0。権利者表記が空 | `LICENSE` 付録はテンプレートのまま。NOTICE ファイルは無い。`thanks.md` は氏名一覧 | 著作権者として書くべき氏名。`thanks.md` を NOTICE として残す必要があるか |

## 出典

- 各リポジトリの当該 commit（上表の URL と SHA）。2026-12-03 に GitHub API と、ライセンス文言の検索用の shallow clone で確認した。shallow clone は本リポジトリには含めていない。
- R01 は submodule として取得し、`LICENSE` の実体と ASCII 検索を作業ツリーで再確認した。
- GitHub license API: Open_Duck_Mini は Apache-2.0。R02〜R04 は null。
- google-deepmind/mujoco_playground（Apache-2.0）、kscalelabs/mujoco_playground（MIT）、Rhoban/placo（MIT）、pollen-robotics/rustypot（Apache-2.0）、pollen-robotics/pypot の `support-feetech-sts3215` の `LICENSE.txt`（GPL-3.0 の条文）。
- ADR-0010
