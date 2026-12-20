#!/usr/bin/env python3
"""回路図のネットリストから基板を作り、部品を配置する (配線はまだしない)

使い方: KiCad付属のPythonで make_pcb.py left|right [--force]
既に配線した .kicad_pcb を壊さないよう、トラックがある基板は --force なしでは上書きしない。
"""
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pcbnew

FORCE = "--force" in sys.argv
SIDE = sys.argv[1] if len(sys.argv) > 1 else ""
if SIDE not in ("left", "right"):
    sys.exit("使い方: make_pcb.py left|right")
HERE = Path(__file__).resolve().parent
KICAD = Path(sys.executable).resolve().parent.parent
CLI = KICAD / "bin/kicad-cli.exe"
STD = KICAD / "share/kicad/footprints"
DIR = HERE / f"kicad_{SIDE}"
LIB = DIR / "split_kbd.pretty"

# ---- 設計値 (mm) --------------------------------------------------------
U = 19.05
STRIP = 19.5                       # キー領域の奥に足す帯 (マイコンとジャック用)
X_MIN, W_U = (0, 7) if SIDE == "left" else (6.5, 8.5)
W, H = W_U * U, 5 * U
MCU = (11.75, -9.75, 90) if SIDE == "left" else (W - 11.75, -9.75, 270)   # USBは外側の側面へ
JACK_X = 115.25 if SIDE == "left" else 18.0   # 内側寄り。端子が0.25mm格子に乗る位置
# ネジ穴。キーの行の境目 (u単位、各基板の左上キー基準) と帯の両端
HOLES_U = [(1.25, 1), (5.75, 1), (1, 3), (3.5, 3), (2.5, 4), (6, 4)] if SIDE == "left" else \
          [(1.25, 1), (7, 1), (.5, 3), (4.25, 3), (8.1, 3), (2.4, 4), (6.25, 4)]
HOLES = [(28, -15.5) if SIDE == "left" else (4, -15.5), (W - 4, -15.5) if SIDE == "left" else (W - 28, -15.5)] + [(x * U, y * U) for x, y in HOLES_U]
DIODE_DY = 5.6                     # スイッチ中心からダイオードまで (手前側)
OX, OY = 50.0, 60.0                # 用紙上の原点
# -------------------------------------------------------------------------


def pad(num, kind, shape, x, y, sx, sy, layers, drill=None):
    d = f" (drill {drill})" if drill else ""
    return (f'(pad "{num}" {kind} {shape} (at {x:g} {y:g}) (size {sx:g} {sy:g}){d} '
            f'(layers {" ".join(json.dumps(l) for l in layers)}))')


def hole(x, y, d):
    return pad("", "np_thru_hole", "circle", x, y, d, d, ["*.Cu", "*.Mask"], d)


def rect(x0, y0, x1, y1, layer, w):
    return (f'(fp_rect (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (stroke (width {w}) (type solid)) '
            f'(fill no) (layer "{layer}"))')


def footprint(name, descr, attr, ref_at, body):
    f = "(effects (font (size 1 1) (thickness 0.15)))"
    return (f'(footprint "{name}" (version 20250610) (generator "make_pcb") (layer "F.Cu") (descr "{descr}")\n'
            f'(property "Reference" "REF**" (at {ref_at[0]} {ref_at[1]} 0) (layer "F.SilkS") {f})\n'
            f'(property "Value" "{name}" (at 0 8 0) (layer "F.Fab") {f})\n(attr {attr})\n'
            + "\n".join(body) + "\n)\n")


def make_library():
    """座標は表から見た向き。ソケットは裏面にはんだ付けする"""
    def switch(stabs):
        return [hole(0, 0, 4), hole(-5.08, 0, 1.75), hole(5.08, 0, 1.75),
                hole(-3.81, -2.54, 3), hole(2.54, -5.08, 3),
                pad("1", "smd", "rect", -7.085, -2.54, 2.55, 2.5, ["B.Cu", "B.Paste", "B.Mask"]),
                pad("2", "smd", "rect", 5.842, -5.08, 2.55, 2.5, ["B.Cu", "B.Paste", "B.Mask"]),
                rect(-7, -7, 7, 7, "F.Fab", .1), rect(-7, -7, 7, 7, "F.CrtYd", .05),
                rect(-8.6, -7.1, 7.4, -.6, "B.CrtYd", .05), rect(-6.1, -6.9, 4.9, -.9, "B.Fab", .1),
                ] + [hole(x, y, d) for x, y, d in stabs]
    s = 11.90625
    variants = {
        "MX_Hotswap_1u": [],
        "MX_Hotswap_2u_Stab": [(x, y, d) for x in (-s, s) for y, d in ((-6.985, 3.048), (8.255, 3.9878))],
        # ISO Enterは縦長なのでスタビライザーを90度回した穴にする
        "MX_Hotswap_ISOEnter_Stab": [(x, y, d) for y in (-s, s) for x, d in ((-6.985, 3.048), (8.255, 3.9878))],
    }
    LIB.mkdir(parents=True, exist_ok=True)
    for name, st in variants.items():
        (LIB / f"{name}.kicad_mod").write_text(
            footprint(name, "Cherry MX + Kailh CPG151101S11 hotswap socket", "smd", (0, 4.2), switch(st)), encoding="utf-8")

    th = []
    for k in range(1, 24):
        if k <= 9:
            x, y = -7.62, -10.16 + 2.54 * (k - 1)
        elif k <= 14:
            x, y = -5.08 + 2.54 * (k - 10), 10.16
        else:
            x, y = 7.62, 10.16 - 2.54 * (k - 15)
        th.append(pad(k, "thru_hole", "rect" if k == 1 else "circle", x, y, 1.6, 1.6, ["*.Cu", "*.Mask"], 1))
    th += [rect(-9, -11.75, 9, 11.75, "F.Fab", .1), rect(-9, -11.4, 9, 11.75, "F.SilkS", .12),
           rect(-4.6, -12.95, 4.6, -5.6, "F.Fab", .1), rect(-9.25, -13.2, 9.25, 12, "F.CrtYd", .05)]
    (LIB / "RP2040-Zero.kicad_mod").write_text(
        footprint("RP2040-Zero", "Waveshare RP2040-Zero, pin headers, USB toward -Y", "through_hole", (0, 0), th), encoding="utf-8")
    (DIR / "fp-lib-table").write_text(
        '(fp_lib_table (version 7)\n(lib (name "split_kbd")(type "KiCad")'
        '(uri "${KIPRJMOD}/split_kbd.pretty")(options "")(descr ""))\n)\n', encoding="utf-8")


def mm(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))


def run(*a):
    r = subprocess.run([str(CLI), *map(str, a)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


def load(fpid):
    lib, name = fpid.split(":")
    fp = pcbnew.FootprintLoad(str(LIB if lib == "split_kbd" else STD / f"{lib}.pretty"), name)
    assert fp, fpid
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


def line(board, p, q, layer, w):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(mm(*p)); s.SetEnd(mm(*q))
    s.SetLayer(layer); s.SetWidth(pcbnew.FromMM(w))
    board.Add(s)


def build(tmp):
    xml = tmp / "net.xml"
    run("sch", "export", "netlist", "--format", "kicadxml", "-o", xml, DIR / f"{SIDE}.kicad_sch")
    root = ET.parse(xml)
    keys = json.loads((HERE.parent / "mechanical/layout.json").read_text(encoding="utf-8"))[SIDE]
    # 回路図と同じ順 (行ごとに左から) でSW番号が付いている
    keys = sorted(keys, key=lambda k: (k["y"], k["x"]))

    board = pcbnew.CreateEmptyBoard()
    nets = {}
    pin_net = {}
    for n in root.iter("net"):
        item = pcbnew.NETINFO_ITEM(board, n.get("name"))
        board.Add(item)
        for x in n:
            pin_net[x.get("ref"), x.get("pin")] = item

    pos = {}   # ref -> (x, y, 回転, 裏面か)
    for i, k in enumerate(keys, 1):
        cx, cy = (k["x"] + k["w"] / 2 - X_MIN) * U, (k["y"] + k["h"] / 2) * U
        pos[f"SW{i}"] = (cx, cy, 0, False)
        pos[f"D{i}"] = (cx, cy + DIODE_DY, 0, True)
    pos["U1"] = (*MCU, False)
    pos["J1"] = (JACK_X, 3.65 - STRIP, 0, True)   # 裏面、差し込み口は基板端とそろえる
    side = -1 if SIDE == "left" else 1         # ジャックから見てマイコンのある側
    px = JACK_X + side * 13
    pos["R1"] = (px, -12.5, 0, True)
    pos["R2"] = (px, -9, 0, True)
    pos[f"D{len(keys) + 1}"] = (px, -5.5, 0, True)

    for c in root.iter("comp"):
        ref, fpid = c.get("ref"), c.findtext("footprint")
        fp = load(fpid)
        fp.SetReference(ref)
        fp.SetValue(c.findtext("value"))
        fp.SetPath(pcbnew.KIID_PATH("/" + c.findtext("tstamps")))
        board.Add(fp)
        x, y, rot, back = pos.pop(ref)
        fp.SetPosition(mm(x, y))
        if back:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(rot)
        for p in fp.Pads():
            if (ref, p.GetNumber()) in pin_net:
                p.SetNet(pin_net[ref, p.GetNumber()])
        if ref.startswith("D"):
            # アノード(2)を右へ: スイッチ側の端子が右上にあるため
            px_ = {p.GetNumber(): p.GetPosition().x for p in fp.Pads()}
            if px_["2"] < px_["1"]:
                fp.SetOrientationDegrees(rot + 180)
    u1 = {p.GetNumber(): p.GetPosition().x for p in board.FindFootprintByReference("U1").Pads()}
    assert (u1["1"] < u1["9"]) == (SIDE == "left"), "マイコンのUSBが内側を向いている"
    j1 = board.FindFootprintByReference("J1")
    assert all(p.GetPosition().y > j1.GetPosition().y for p in j1.Pads() if p.GetNumber()[:1] in "AB" and p.GetNumber()), "Type-Cの口が内側を向いている"
    for txt, x, y, layer in [("LINK ONLY - NOT USB", JACK_X, -7.2, pcbnew.F_SilkS), ("LINK ONLY - NOT USB", JACK_X, -3.2, pcbnew.B_SilkS),
                             (f"SPLIT HHKB JIS {SIDE.upper()} v0.1", W / 2, -15.5, pcbnew.F_SilkS)]:
        t = pcbnew.PCB_TEXT(board)
        t.SetText(txt); t.SetPosition(mm(x, y)); t.SetLayer(layer); t.SetMirrored(layer == pcbnew.B_SilkS)
        board.Add(t)
    assert not {r for r in pos if r != f"D{len(keys) + 1}"}, f"未配置: {pos}"

    for i, (x, y) in enumerate(HOLES, 1):
        fp = load("MountingHole:MountingHole_2.2mm_M2")
        fp.SetReference(f"H{i}")
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        board.Add(fp)
        fp.SetPosition(mm(x, y))

    # 外形
    c = [(0, -STRIP), (W, -STRIP), (W, H), (0, H)]
    for p, q in zip(c, c[1:] + c[:1]):
        line(board, p, q, pcbnew.Edge_Cuts, .1)
    # キーキャップの輪郭とキー名 (製造には使わない図)
    for k in keys:
        x, y = (k["x"] - X_MIN) * U, k["y"] * U
        x1, y1 = x + k["w"] * U, y + k["h"] * U
        g = .5
        if k["label"] == "Enter":
            xl = x - .25 * U
            pts = [(xl + g, y + g), (x1 - g, y + g), (x1 - g, y1 - g), (x + g, y1 - g), (x + g, y + U - g), (xl + g, y + U - g)]
        else:
            pts = [(x + g, y + g), (x1 - g, y + g), (x1 - g, y1 - g), (x + g, y1 - g)]
        for p, q in zip(pts, pts[1:] + pts[:1]):
            line(board, p, q, pcbnew.Dwgs_User, .15)
        t = pcbnew.PCB_TEXT(board)
        t.SetText(k["label"]); t.SetPosition(mm((x + x1) / 2, (y + y1) / 2)); t.SetLayer(pcbnew.Dwgs_User)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(2.2), pcbnew.FromMM(2.2))); t.SetTextThickness(pcbnew.FromMM(.25))
        board.Add(t)
    return board


def main():
    out = DIR / f"{SIDE}.kicad_pcb"
    if not FORCE and out.exists() and "(segment" in out.read_text(encoding="utf-8"):
        sys.exit(f"{out.name} は配線済みなので上書きしません")
    make_library()
    pro = DIR / f"{SIDE}.kicad_pro"
    saved = pro.read_bytes()
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        board = build(t)
        pcbnew.SaveBoard(str(out), board)
        pro.write_bytes(saved)      # 回路図側の設定を保つ
        drc = t / "drc.json"
        run("pcb", "drc", "--schematic-parity", "--severity-all", "--format", "json", "-o", drc, out)
        r = json.loads(drc.read_text(encoding="utf-8"))
    print(f"[{SIDE}] 基板 {W:.2f} x {H + STRIP:.2f} mm, 部品 {len(board.GetFootprints())} (ネジ穴 {len(HOLES)})")
    print("  未配線:", len(r["unconnected_items"]), " 回路図との不一致:", len(r["schematic_parity"]))
    for v in r["schematic_parity"][:5]:
        print("   ", v["type"], v["description"], [i["description"] for i in v["items"]][:2])
    print("  違反:", dict(Counter((v["severity"], v["type"]) for v in r["violations"])))
    seen = Counter()
    for v in r["violations"]:
        seen[v["type"]] += 1
        if seen[v["type"]] <= 4:
            print("   ", v["type"], "|", v["description"], "|", " / ".join(i["description"] for i in v["items"]))


if __name__ == "__main__":
    main()
