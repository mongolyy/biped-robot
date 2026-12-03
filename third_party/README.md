# third_party

ADR-0010 に従い、ライセンスを確認した流用元を改変せずに置く。出所・commit・ライセンスの正本は [docs/research/reuse-register.md](../docs/research/reuse-register.md)。

| パス | 取得方法 |
|---|---|
| `open_duck_mini` | git submodule。apirrone/Open_Duck_Mini のブランチ `v2` |

サブモジュールの中は編集しない。改変はパッチか `src/biped/` で行う。

テストと T01 は中身を使わない。必要なときだけ取得する（作業ツリーは約 176MB）。

```bash
git submodule update --init third_party/open_duck_mini
```

ライセンス未確認の Open Duck 関連リポジトリ（Playground、Runtime、reference motion generator）は、作者の確認が終わるまでここに置かない。
