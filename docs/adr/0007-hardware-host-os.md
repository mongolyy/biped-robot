# ADR-0007 実機ホストのOS

- 状態：Superseded（変更提案 P6〔条件付き承認、2026-12-04〕で実機ホストはオンボードの Pi Zero 2W になり、PC は監視・ログ取得だけを行う。T04・T05 で確定。ランタイムの構成は ADR-0015）
- 日付：2026-12-03

## 決定（案）
実機ホスト（推論・通信・ログ）はWindowsネイティブのPython（uvで同じロックを使う）を第一候補にする。学習はWSL2で行う。

## 理由
- WSL2のUSB接続は usbipd-win を経由し、デバイスのリセットや再接続で接続が切れ得る【事実：Microsoft/Espressifの文書】。
- MCUリセット時に接続が切れると、安全監視の切れ目になり得る。

## 代替案
- WSL2＋usbipd：T04で遅延と再接続挙動を比較し、問題がなければ許容する。

## 出典
https://learn.microsoft.com/en-us/windows/wsl/connect-usb , https://developer.espressif.com/blog/espressif-devkits-with-wsl2/
