# 電気

| 見るもの | 左手側 | 右手側 |
|---|---|---|
| 回路図 | [PDF](left_schematic.pdf) | [PDF](right_schematic.pdf) |
| 部品配置 | [PDF](left_placement.pdf) | [PDF](right_placement.pdf) |
| KiCad 10 | [kicad_left/](kicad_left/) | [kicad_right/](kicad_right/) |
| 基板の外形 | 133.35 × 114.75 mm | 161.93 × 114.75 mm |

![左基板の表](images/left-top.png)

- `jlcpcb/`：JLCPCB用のガーバーと、部品表・実装位置。`all` はソケットも工場で実装、`small` は細かい部品だけ。
- `archive/`：Type-Cの向きなどを直す前の、古い部品配置図。

保存してある基板は、KiCadの検査でエラー0、未配線0、回路図との不一致0です。警告は、Type-Cの印刷線が基板の端にかかるもの（各2件）と、フットプリントのライブラリに関するものが残っています。

## 作り直す手順

KiCad 10に付属するPythonで、`left` と `right` をそれぞれ実行します（Windowsのみ確認）。

1. `make_schematic.py`：[キー配置](../mechanical/layout.json)から回路図を作り、検査する
2. `make_pcb.py`：部品を並べる。配線済みの基板を作り直すときだけ `--force`
3. `route_pcb.py`：自動で配線し、検査する
4. `export_fab.py`：発注用データを作る。検査でエラーがあると止まる
5. `export_geom.py`（左右指定なし）：ケース設計用に部品の位置を書き出す

**自動配線の結果は毎回少し変わります。** 右手側ではGNDの接続でエラーが出る回もありました。作り直したら検査結果を見て、エラーが出たら2からやり直してください。
