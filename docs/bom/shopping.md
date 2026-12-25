# 10関節の下半身ロボットを作るための購入候補

初期目標は外部電源での試験（F07a）。PC は既存機、造形は外注。シミュレーションだけなら購入不要。以下は[初期BOM](bom.md)を補う見積用リスト。発注・実機検証は未実施。価格と在庫は作業時の販売サイト表示で、送料は含まない。

## 少数で適合を確かめる部品

|製品・購入先|初回 → 全体の数量|表示価格と確認点|
|---|---|---|
|[FEETECH STS3215 6～7.4 V・SKU 7489](https://www.switch-science.com/products/7489)|2～3個 → 左右各5個＋予備1個|3,245円/個、在庫表示あり。12 V版との混同に注意。サブ型番、7.4 V時の定格・停動電流、ホーンと取付穴を販売元に確認|
|[FEETECH FE-URT2-C001・SKU 11186](https://www.switch-science.com/products/11186)|1枚|1,540円、在庫表示あり。旧URT1の後継。STS3215の3線TTL半二重、Linux、外部給電範囲、逆給電防止、遮断時の挙動は要確認。販売ページのUSB端子記載がType-CとMiniで混在するため現品確認後にケーブルを選ぶ|

2個と基板で **8,030円**、3個なら **11,275円**。これは部品の一部で、通電試験一式の金額ではない。初回分は全体数に含む。2～3個で単体・部分機構を評価し、片脚全体には5個必要。残りの一括購入は[部品確定条件](../adr/0009-servo-candidate-and-gate.md)の確認後に判断する。

## 制御系と機構

|製品・購入先|数量|確認点|
|---|---|---|
|[Raspberry Pi Zero 2 W](https://www.switch-science.com/products/7600)・[公式販売店検索](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/)|1台|3,520円、確認時に国内リンクは在庫なし。国内向け技適対応品。50 Hz処理の実測が必要|
|[Conta BNO085](https://www.switch-science.com/products/9372)・[別基板の候補 Adafruit 4754](https://www.adafruit.com/product/4754)|いずれか1枚|Contaは4,950円、在庫なし。I²Cの相性、通信周期、電圧、固定方向を確認。別基板は端子と寸法が異なる|
|[秋月電子](https://akizukidenshi.com/catalog/)・[スイッチサイエンス](https://www.switch-science.com/)|各1|microSD 32 GB、Pi用5 V安定化電源と給電線、micro USB OTG変換、USBデータ線、GPIOヘッダ、IMU接続線|
|[DMM.make 3Dプリント](https://make.dmm.com/print/)|左右脚・足裏・胴体・基板固定具一式|CAD確定後にナイロン造形を見積。モデルでは頭部が固定質量として残るため、実機の重心と慣性を再確認。シミュレーション用メッシュの直接発注は避ける|
|[ミスミ](https://jp.misumi-ec.com/)・[モノタロウ](https://www.monotaro.com/)|一式|ホーン、軸受、ねじ、ナット、スペーサ、足裏ゴム。付属品を差し引き、軸径・ねじ長さ・個数は組立図から確定|

## 通電前に揃える電源・安全部品

|調達先|数量|選定条件（型番未確定）|
|---|---|---|
|[モノタロウ](https://www.monotaro.com/)・[RS](https://jp.rs-online.com/)|1台|電流制限付き直流安定化電源。6～7.4 Vを設定できるもの。単体と全機の必要電流を分けて見積もる|
|[オムロン A22NE 系](https://www.monotaro.com/s/q-A22NE/)・[RS](https://jp.rs-online.com/)|各1式|保持式非常停止スイッチ、補助接点付きDC接触器、手動復帰回路。駆動電流のDC遮断定格を確認|
|[秋月電子](https://akizukidenshi.com/catalog/)・[DigiKey](https://www.digikey.jp/)|各1式|独立watchdog、サーボ電源の電圧検出、分岐配電、ヒューズとホルダ、電線、3線ハーネス、コネクタ。電流容量と遮断試験条件の確定が先|
|[ミスミ](https://jp.misumi-ec.com/)・[モノタロウ](https://www.monotaro.com/)|各1式|転倒防止用フレーム、吊り具、単体固定治具、ダミー負荷、電流・電圧・温度の測定器。手持ち分を除く|

**7.4 Vサーボへの12 V直結は禁止。** 旧BOMの12 Vアダプターは今回の購入候補から除外。販売元による6 V時の停動電流は1個2 A。10個同時なら単純計算で20 Aになり、7.4 Vの電源選定には別途仕様確認が必要。USBや変換基板だけで全軸を給電できる前提を置かない。[安全設計](../design/safety_comms_design.md)に沿って電源遮断・支持具を人がレビューし、無人駆動は行わない。

## 頭部前面の会話モニター（[固定方法の案](../adr/0020-head-display.md)）

**今回の購入対象は Waveshare 1.54inch LCD Module（SKU 18079、SPI、ST7789）1枚。未発注。** 頭部の正面中央に固定し、会話の状態や表情を表示する。Adafruit の2製品は価格比較用で購入数は0。

|製品・購入先|画面と解像度（横×縦）|表示面の概算|参考単価（米ドル）|円換算例|
|---|---|---|---:|---:|
|[Waveshare 1.54inch LCD Module](https://www.waveshare.com/1.54inch-lcd-module.htm)|正方形 240×240|28×28 mm|[9.49](https://github.com/katfishkatfishing/Circadia/blob/ebe5a640aacc18d8649eebb718d11291608640a0/README.md)|約1,420円|
|[Adafruit 1.54インチ #3787](https://www.adafruit.com/product/3787)|正方形 240×240|28×28 mm|[17.50](https://github.com/ZeroQLi/winterlings/blob/f1cfbffebfb521fd4db62a34c5ef46570206a1fd/src/project/LucasHT22.md)|約2,630円|
|[Adafruit 2.8インチ #1770](https://www.adafruit.com/product/1770)|横長 320×240、タッチ付き|57×43 mm|[29.95](https://github.com/ZeroQLi/winterlings/blob/f1cfbffebfb521fd4db62a34c5ef46570206a1fd/src/project/geschmit.md)|約4,490円|

単価はリンク先の公開部品表にある参考例。仮に1ドル150円とし10円単位に丸めた。送料、税、為替手数料、取付部材は含まない。現在の販売価格・在庫と国内調達総額は未確認。
表示面は公称対角と画面比から概算。正方形でも基板は長方形の場合がある。[基板寸法の調査例](https://github.com/John-ODell/pocket-chance/blob/b5b2f10f5e4c0911bb3244c91a37bd0961c03390/pcb/reviews/AUDIT-3.md)では Waveshare は約50×35 mm、Adafruit #3787 は約44×42 mm。取付穴とコネクタを含めた外形を製品図面と頭部CADで照合する。

固定枠、ねじ、スペーサー、配線と抜け止めも各1式見積もる。質量、電源・信号電圧、消費電流と表示用制御基板の要否を確認する。
部品表 #12 に液晶、#13 に取付部材を記載。初回のサーボと変換基板の小計に液晶の参考額を加えると、サーボ2個で約9,450円、3個で約12,695円。電源・安全部品・支持具の費用を優先し、総額10万円の枠内で選ぶ。

## 初期予算10万円との差

サーボ11個35,695円＋変換基板1,540円＋Pi 3,520円＋Conta 4,950円の45,705円に、Waveshare 1枚の参考額1,420円を加えた概算は **47,125円**。予備費を引く前の残り **52,875円** に造形、電源、保護回路、支持具、液晶の取付部材、周辺部品、送料等が収まるかは見積待ち。バッテリー、保護回路と充電器を使う自立電源化は後続のF07bで別途検討する。

[見積依頼リストと費用試算](quotes.md)では、暫定の予備費22,000円を確保した場合の残額30,875円を基準にする。
