#!/usr/bin/env python3
"""キー配置 (../mechanical/layout.json) から、QMKの keyboard.json と Vialの vial.json を作る

行・列の番号は ../electrical/make_schematic.py と同じ決め方 (各行を左から COL0, COL1, ...)。
QMKでは右手側の行を左手側の続き (5〜9) として扱う。
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KB = HERE / "qmk/split_jis"
ROWS = [f"GP{n}" for n in range(2, 7)]
COLS = [f"GP{n}" for n in range(7, 15)]
SPLIT_GAP = 1                      # 画面上で左右を離して見せる幅 [u]


def keys():
    data = json.loads((HERE.parent / "mechanical/layout.json").read_text(encoding="utf-8"))
    out = []
    for hand, side in enumerate(("left", "right")):
        for r in range(5):
            row = sorted((k for k in data[side] if k["y"] == r), key=lambda k: k["x"])
            out += [dict(k, hand=hand, matrix=[r + 5 * hand, c]) for c, k in enumerate(row)]
    return sorted(out, key=lambda k: (k["y"], k["x"]))


def main():
    ks = keys()
    layout = []
    for k in ks:
        e = dict(label=k["label"], matrix=k["matrix"], x=k["x"] + SPLIT_GAP * k["hand"], y=k["y"])
        e |= {n: k[n] for n in ("w", "h") if k[n] != 1}
        layout.append(e)
    info = dict(
        manufacturer="DIY", keyboard_name="Split JIS 70", maintainer="KoriYoshifumi",
        url="https://github.com/KoriYoshifumi/split-keyboard-jis",
        processor="RP2040", bootloader="rp2040", diode_direction="ROW2COL",
        usb=dict(vid="0xFEED", pid="0x7030", device_version="0.1.0"),
        features=dict(bootmagic=True, extrakey=True, mousekey=True, nkro=True),
        matrix_pins=dict(rows=ROWS, cols=COLS[:7] + [None]),         # 左手側は7列
        split=dict(enabled=True, matrix_pins=dict(right=dict(rows=ROWS, cols=COLS)),
                   bootmagic=dict(matrix=[5, 7]),                    # 右手側は BS
                   serial=dict(driver="vendor"),
                   usb_detect=dict(enabled=True), transport=dict(watchdog=True)),
        bootmagic=dict(matrix=[0, 0]),                               # 左手側は Esc
        layouts=dict(LAYOUT=dict(layout=layout)))
    text = json.dumps(info, ensure_ascii=False, indent=4)
    (KB / "keyboard.json").write_text(text + "\n", encoding="utf-8", newline="\n")

    rows = []
    for y in range(5):
        row, x = [], 0
        for e in (e for e in layout if e["y"] == y):
            p = {}
            if e["x"] != x:
                p["x"] = e["x"] - x
            if e.get("w", 1) != 1:
                p["w"] = e["w"]
            if e.get("h", 1) != 1:
                p |= dict(h=2, w2=1.5, h2=1, x2=-.25)                # ISO Enter の形
            row += ([p] if p else []) + ["{},{}".format(*e["matrix"])]
            x = e["x"] + e.get("w", 1)
        rows.append(row)
    vial = dict(name="Split JIS 70", matrix=dict(rows=10, cols=8), layouts=dict(keymap=rows))
    (KB / "keymaps/vial/vial.json").write_text(json.dumps(vial, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("キー数", len(ks))


if __name__ == "__main__":
    main()
