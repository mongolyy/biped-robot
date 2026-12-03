# 流用資産台帳（Reuse Register）

ADR-0009 に基づき、流用・参照した外部資産を記録する。取り込み時には必ず commit ID を記入する。

| ID | 資産 | URL | ブランチ/タグ | commit | 取得日 | ライセンス | 用途 | 取り込み先 | 改変 | 状態 |
|---|---|---|---|---|---|---|---|---|---|---|
| R01 | Open_Duck_Mini | https://github.com/apirrone/Open_Duck_Mini | v2 | 未取得 | — | Apache-2.0 | CAD/STL、MJCF、ONNX方策 | third_party/open_duck_mini（予定） | — | 調査済み |
| R02 | Open_Duck_Playground | https://github.com/apirrone/Open_Duck_Playground | main | 未取得 | — | 未確認 | 学習環境・報酬 | 参照のみ（ライセンス確認まで） | — | 調査済み |
| R03 | Open_Duck_Mini_Runtime | https://github.com/apirrone/Open_Duck_Mini_Runtime | v2 | 未取得 | — | 未確認 | 実機ランタイム | 参照のみ（同上） | — | 調査済み |
| R04 | Open_Duck_reference_motion_generator | https://github.com/apirrone/Open_Duck_reference_motion_generator | — | 未取得 | — | 未確認 | 参照モーション | 参照のみ（同上） | — | 未調査 |

## 記録ルール
- 状態は「調査済み → 評価中（実行確認） → 採用 → 取り込み済み」の順に更新する。
- 「改変」欄には、パッチファイル名または改変内容の要約を書く。
- 安全性評価の結果は docs/test/ の試験記録へのリンクで示す。
