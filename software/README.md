# ソフト

[QMK](https://qmk.fm/) + [Vial](https://get.vial.today/) のファームウェアです。**実物のマイコンではまだ動かしていません。**

## 書き込み方

1. マイコンの `BOOT` ボタンを押したまま、USBでPCにつなぐ（`RPI-RP2` というドライブが出る）
2. 左手側には [split_jis_left.uf2](firmware/split_jis_left.uf2)、右手側には [split_jis_right.uf2](firmware/split_jis_right.uf2) をドライブへコピーする

左右のファイルは別物です。普段PCにつなぐのは左手側だけです。PC側は日本語キーボード（106/109）に設定してください。

組み立て後に書き直すときは、左は `Esc`、右は `BS` を押したままUSBをつなぎます。このとき、Vialで変えたキー割り当ては初期状態に戻ります。先にVialで保存してください。

## 最初のキー割り当て

キーの表示どおりです。希望に合わせた所と、`Fn` を押している間の動きは次のとおりです。

| キー | 動き |
|---|---|
| Aの左 | 半角/全角 |
| 左スペースの左 | Delete |
| ◇ | 左Ctrl（配列にCtrlがないため、仮に割り当て） |
| Fn + ← / → | Home / End |
| Fn + ↑ / ↓ | PageUp / PageDown |
| Fn + K / , | Home / End |
| Fn + L / . | PageUp / PageDown |
| Fn + @ / / / ; / : | ↑ / ↓ / ← / → |
| Fn + 1〜0、-、^ | F1〜F12 |
| Fn + ¥ / BS | Insert / Delete |
| Fn + A / S / D | 音量を下げる / 上げる / 消音 |
| Fn + I / O / P | PrintScreen / ScrollLock / Pause |
| Fn + Tab | CapsLock |

変更は、左手側をつないで[Vial](https://get.vial.today/)の画面から行います。空きの層が2つあります。安全ロックの解除を求められたら、`Esc` と `6` を押し続けます。

## ピン

| 信号 | 左手側 | 右手側 |
|---|---|---|
| 行 ROW0〜4 | GP2〜GP6 | GP2〜GP6 |
| 列 COL0〜6 | GP7〜GP13 | GP7〜GP13 |
| 列 COL7 | なし | GP14 |
| 左右通信 送信 / 受信 | GP0 / GP1 | GP0 / GP1 |

## 作り直す手順

1. `make_config.py`：[キー配置](../mechanical/layout.json)から `keyboard.json` と `vial.json` を作る
2. `build.sh <vial-qmkのフォルダ>`：左右のファイルを組み立てる（Linux / WSL）。[vial-qmk](https://github.com/vial-kb/vial-qmk) の `dd43959`、QMKのツール v15.2.0-1（GCC 15.2.0）で確認
3. `test/check_firmware.py`：KiCad付属のPythonで、基板の配線・キー配置・書き込み用ファイルを照合する
4. `test/scan_test.sh`：QMKのキー読み取り部分をPC上で動かし、基板の配線を模擬して調べる

キー割り当ては [keymap.c](qmk/split_jis/keymaps/vial/keymap.c) にあります。

## ライセンス

`qmk/`、`firmware/`、`test/scan_test.c` は、QMKとVialをもとにしているため [GPL-2.0-or-later](qmk/LICENSE) です。このフォルダのほかのファイルはMITです。
