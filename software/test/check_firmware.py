#!/usr/bin/env python3
"""配線済みの基板と、ファームウェアの設定・書き込み用ファイルを照合する

使い方: KiCad付属のPythonで check_firmware.py [模擬試験用の配線データの出力先 .h]
"""
import json
import re
import struct
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent.parent
KB = HERE / "qmk/split_jis"
CTRL, SHIFT, ALT, GUI, RCTRL, RSHIFT, RALT = 0xE0, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6
MO1 = 0x5221
# キーの表示 → USBのキー番号 (HID Usage Tables、日本語106/109キー)。QMKの定義は使わず、別に書いて突き合わせる
HID = {c: 4 + i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}
HID |= {c: 30 + i for i, c in enumerate("1234567890")}
HID |= {"Esc": 41, "BS": 42, "Tab": 43, "Space": 44, "Enter": 40, "-": 45, "^": 46, "@": 47, "[": 48, "]": 50, ";": 51,
        ":": 52, "半/全": 53, ",": 54, ".": 55, "/": 56, "→": 79, "←": 80, "↓": 81, "↑": 82, "Del": 76,
        "_": 0x87, "かな": 0x88, "¥": 0x89, "変換": 0x8A, "Win": GUI, "◇": CTRL, "Fn": MO1}


def board(side):
    """基板の銅箔のつながりから、各キーの表示・行ピン・列ピン・位置を読む"""
    b = pcbnew.LoadBoard(str(HERE.parent / f"electrical/kicad_{side}/{side}.kicad_pcb"))
    fps = {f.GetReference(): f for f in b.GetFootprints()}
    pads = lambda ref: {p.GetNumber(): p.GetNetname() for p in fps[ref].Pads() if p.GetNumber()}
    sym = (HERE.parent / f"electrical/kicad_{side}/split_kbd.kicad_sym").read_text(encoding="utf-8")
    name = {num: n for n, num in re.findall(r'\(name "([^"]+)".*?\(number "(\d+)"', sym, re.S)}
    assert len(name) == 23
    gpio = {net: int(name[num][2:]) for num, net in pads("U1").items() if name[num].startswith("GP")}
    diodes = [pads(r) for r in fps if r.startswith("D")]
    out = []
    for ref, f in fps.items():
        if not ref.startswith("SW"):
            continue
        sw = pads(ref)
        row, mid = (sw["1"], sw["2"]) if sw["1"] in gpio else (sw["2"], sw["1"])
        (d,) = [d for d in diodes if mid in d.values()]
        assert d["2"] == mid, f"{ref} のダイオードが逆向き"        # 2 = アノード (スイッチ側)
        pos = f.GetPosition()
        out.append(dict(label=f.GetValue(), row=gpio[row], col=gpio[d["1"]],
                        x=pcbnew.ToMM(pos.x) - 50, y=pcbnew.ToMM(pos.y) - 60))
    link = {n: g for n, g in gpio.items() if n in ("/TX", "/RX")}
    r = {n: pads(n) for n in ("R1", "R2", "J1")}
    wire = {}                                                     # Type-Cの端子 → マイコンのピン
    for res in ("R1", "R2"):
        for pin in ("A6", "A7"):
            if r["J1"][pin] == r[res]["1"]:
                wire[pin] = link[r[res]["2"]]
    return out, wire


def flash(path):
    d, mem = path.read_bytes(), {}
    for i in range(0, len(d), 512):
        m0, m1, _, addr, size, _, _, fam = struct.unpack("<8I", d[i:i + 32])
        assert (m0, m1, fam) == (0x0A324655, 0x9E5D5157, 0xE48BFF56), "RP2040用のUF2ではない"
        mem[addr] = d[i + 32:i + 32 + size]
    assert min(mem) == 0x10000000
    return b"".join(mem[a] for a in sorted(mem))


def main():
    info = json.loads((KB / "keyboard.json").read_text(encoding="utf-8"))
    pins = (info["matrix_pins"], info["split"]["matrix_pins"]["right"])
    place = {tuple(k["matrix"]): k for k in info["layouts"]["LAYOUT"]["layout"]}
    vial = json.loads((KB / "keymaps/vial/vial.json").read_text(encoding="utf-8"))
    vial_keys = [e for r in vial["layouts"]["keymap"] for e in r if isinstance(e, str)]
    assert sorted(vial_keys) == sorted("{},{}".format(*m) for m in place), "Vialの画面のキーが合わない"

    want, boards, wires = [0] * 80, [], []
    for hand, side in enumerate(("left", "right")):
        keys, wire = board(side)
        offs = set()
        for k in keys:
            r = pins[hand]["rows"].index(f"GP{k['row']}")
            c = pins[hand]["cols"].index(f"GP{k['col']}")
            p = place.pop((r + 5 * hand, c))
            assert p["label"] == k["label"], (p, k)
            offs.add((round(k["x"] / 19.05 - p["x"] - p.get("w", 1) / 2, 2), round(k["y"] / 19.05 - p["y"] - p.get("h", 1) / 2, 2)))
            code = {("Shift", 0): SHIFT, ("Shift", 1): RSHIFT, ("Alt", 0): ALT, ("Alt", 1): RALT}.get((k["label"], hand))
            want[(r + 5 * hand) * 8 + c] = code or HID[k["label"]]
        assert len(offs) == 1, f"{side}: キーの位置が設定とずれている {offs}"
        boards.append(keys)
        wires.append(wire)
        print(f"{side}: {len(keys)}キーの行・列・向き・位置が基板と一致")
    assert not place, "基板にないキーが設定にある"
    for pin in ("A6", "A7"):
        assert {wires[0][pin], wires[1][pin]} == {0, 1}, "左右の送信と受信がつながっていない"
    print("左右通信: 片方のGP0(送信)が、もう片方のGP1(受信)につながる")

    key = struct.pack("<80H", *want)
    images = [flash(HERE / f"firmware/split_jis_{s}.uf2") for s in ("left", "right")]
    for s, im in zip(("left", "right"), images):
        assert im.count(key) == 1, f"{s}: 書き込み用ファイルの中のキー割り当てが合わない"
    assert images[0] != images[1], "左用と右用が同じ"
    print("書き込み用ファイル: 70キーの割り当てが、キーの表示どおり入っている")

    if len(sys.argv) > 1:
        rows = [f"{{{h}, {k['row']}, {k['col']}, {r}, {c}}}," for h, keys in enumerate(boards) for k in keys
                for r in [pins[h]["rows"].index(f"GP{k['row']}")] for c in [pins[h]["cols"].index(f"GP{k['col']}")]]
        Path(sys.argv[1]).write_text("// hand, row GPIO, col GPIO, row, col\n" + "\n".join(rows) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
