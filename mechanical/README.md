# メカ

![左手側の分解図](case/exploded_left.png)

片側は、プレート・奥のカバー・底の3部品です。M2×12mmの皿ネジを上から通し、底にはめたナットで締めます。テンティング台は載せるだけです。

| 場所 | 内容 |
|---|---|
| [layout_check/](layout_check/) | 最初に印刷するもの。`fit_test.stl` はスイッチ穴の確認用（左から13.9 / 14.0 / 14.1 / 14.2 mm）、`plate_*.stl` はキー配置の確認用 |
| [case/](case/) | ケースのSTL（印刷する向き）、組立状態のSTEP、図 |
| [jig/](jig/) | マイコンのはんだ付け用の台。`solder_jig_all.stl` に5個まとまっている。支えなしで印刷できる |
| [layout.json](layout.json) | キー配置。回路図と基板もこれを使う |

スイッチ穴は、`fit_test.stl` を印刷して14.0mmに決めました。**プリンタによって仕上がりが変わるので、ケースの前に `fit_test.stl` を印刷して確かめてください。** 変えるときは `make_case.py` の `SW_HOLE` を直して作り直します。

データ上では、基板・スイッチ・マイコンなどとの干渉は0件です。印刷と実物での確認はまだです。

## 作り直す手順

- `make_plate.py`：キー配置と `layout_check/` を作る。追加のライブラリは不要
- `make_case.py left|right`：ケースを作り、干渉と形状を検査する。`pip install -r requirements.txt` が必要（Python 3.11で確認）
- `make_jig.py left|right`：はんだ付け用の台を作り、干渉を検査する
- `render_case.py`：図を描く。先に `make_case.py left <中間フォルダ>` と `right` を実行する

基板を変えたときは、先に [export_geom.py](../electrical/export_geom.py) を実行します。
