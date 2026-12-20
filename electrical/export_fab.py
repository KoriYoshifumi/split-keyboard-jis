#!/usr/bin/env python3
"""JLCPCBに渡す製造データを作り、読み戻して検査する

使い方: KiCad付属のPythonで export_fab.py left|right
jlcpcb/ に {side}_gerber.zip と、部品表・実装位置を2通り (small=細かい部品だけ, all=ソケットも) 出力する。
"""
import csv
import json
import math
import re
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

import pcbnew

SIDE = sys.argv[1] if len(sys.argv) == 2 else ""
if SIDE not in ("left", "right"):
    sys.exit("使い方: export_fab.py left|right")
HERE = Path(__file__).resolve().parent
CLI = Path(sys.executable).resolve().parent / "kicad-cli.exe"
PCB = HERE / f"kicad_{SIDE}" / f"{SIDE}.kicad_pcb"
OUT = HERE / "jlcpcb"
LAYERS = ["F.Cu", "B.Cu", "F.Mask", "B.Mask", "F.Silkscreen", "B.Silkscreen", "F.Paste", "B.Paste", "Edge.Cuts"]

# JLCPCB側の部品番号と、その部品データ (EasyEDA) の端子位置 [mm, 部品面から見て y下向き]。
# 工場はこの原点と向きを基準に部品を置くので、基板のパッドに重なる位置と回転を計算して渡す
PARTS = {
    "diode": ("1N4148W", "SOD-123", "C81598", {"1": (-1.735, 0), "2": (1.735, 0)}),
    "schottky": ("B5819W", "SOD-123", "C8598", {"1": (-1.7, 0), "2": (1.7, 0)}),
    "r100": ("100R", "0805", "C17408", {"1": (-1, 0), "2": (1, 0)}),
    "usbc": ("TYPE-C-31-M-12", "USB-C-SMD-16P", "C165948",
             {"A5": (-1.25, -2.474), "A6": (-.25, -2.474), "A7": (.25, -2.474), "B5": (1.75, -2.474), "B8": (-1.75, -2.474),
              "A1": (-3.2, -2.474), "A12": (3.2, -2.474)}),
    "socket": ("CPG151101S11-16", "SMD_KEYBOARD-SW", "C41430893", {"1": (-6.725, -1.27), "2": (6.725, 1.27)}),
}
TOL = {"diode": .15, "schottky": .15, "r100": .15, "usbc": .06}   # パッド中心のずれの許容


def kind(ref, value):
    if ref.startswith("SW"):
        return "socket"
    return {"1N4148W": "diode", "B5819W": "schottky", "100": "r100", "TYPE-C-31-M-12": "usbc"}.get(value)


def fit(fp, pads):
    """部品データの端子を基板のパッドに重ねる。戻り値 (x, y, 回転, 最大ずれ)。すべて裏面"""
    here = {}
    for p in fp.Pads():
        if p.GetNumber() in pads:
            c = p.GetPosition()
            here[p.GetNumber()] = (-pcbnew.ToMM(c.x), pcbnew.ToMM(c.y))     # 裏から見た座標
    assert here.keys() == pads.keys(), fp.GetReference()
    best = None
    for rot in (0, 90, 180, 270):
        s, c = math.sin(math.radians(rot)), math.cos(math.radians(rot))
        t = {k: (x * c + y * s, -x * s + y * c) for k, (x, y) in pads.items()}
        ox = sum(here[k][0] - t[k][0] for k in t) / len(t)
        oy = sum(here[k][1] - t[k][1] for k in t) / len(t)
        err = max(math.hypot(here[k][0] - t[k][0] - ox, here[k][1] - t[k][1] - oy) for k in t)
        if best is None or err < best[3] - 1e-6:
            best = (-ox, oy, rot, err)
    return best


def usbc_center(fp):
    """Type-Cは外枠の足4本が穴に入って位置が決まるので、信号端子ではなく足の穴に合わせる (回転180)"""
    sh = [p.GetPosition() for p in fp.Pads() if p.GetNumber() == "SH"]
    assert len(sh) == 4
    return (sum(pcbnew.ToMM(p.x) for p in sh) / 4, sum(pcbnew.ToMM(p.y) for p in sh) / 4 + (2.474 - 1.706) / 2)


def socket_center(fp):
    """ソケットは穴 (3mm x 2) の中点が原点。パッドではなく穴で決まるので穴に合わせる"""
    h = sorted((pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in fp.Pads()
               if abs(pcbnew.ToMM(p.GetDrillSize().x) - 3) < .001)
    assert len(h) >= 2
    c = fp.GetPosition(); cx, cy = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
    h = [p for p in h if math.hypot(p[0] - cx, p[1] - cy) < 6]
    assert len(h) == 2
    # 裏から見て左の穴が上、右の穴が下 (部品データの回転0と同じ並び)
    (xa, ya), (xb, yb) = h          # xa < xb : 裏から見ると xb が左
    assert abs(xb - xa - 6.35) < .001 and abs(ya - yb - 2.54) < .001, (fp.GetReference(), h)
    return (xa + xb) / 2, (ya + yb) / 2


def run(*a):
    r = subprocess.run([str(CLI), *map(str, a)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


def natural(r):
    return re.sub(r"\d+", "", r), int(re.sub(r"\D", "", r))


def write_parts(board):
    rows, worst = [], Counter()
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        k = kind(ref, fp.GetValue())
        if k is None:
            assert ref == "U1" or ref.startswith("H"), f"扱いの決まっていない部品 {ref}"
            continue
        x, y, rot, err = fit(fp, PARTS[k][3]) if k != "socket" else (*socket_center(fp), 0, 0)
        if k == "socket":   # 端子がパッドの内側に載るか (部品データの端子中心で確認)
            for px, py in PARTS[k][3].values():
                pt = pcbnew.VECTOR2I(pcbnew.FromMM(x - px), pcbnew.FromMM(y + py))
                assert any(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.HitTest(pt) for p in fp.Pads()), f"{ref} 端子がパッドの外"
                d = min(math.hypot(pcbnew.ToMM(p.GetPosition().x - pt.x), pcbnew.ToMM(p.GetPosition().y - pt.y))
                        for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD)
                err = max(err, d)
        else:
            assert err <= TOL[k], f"{ref} 部品と基板のパッドが {err:.3f}mm ずれている"
        worst[k] = max(worst[k], err)
        if k == "usbc":
            assert rot == 180
            x, y = usbc_center(fp)
        rows.append((ref, k, x, -y, rot))
    rows.sort(key=lambda r: natural(r[0]))
    for name, kinds in (("small", set(PARTS) - {"socket"}), ("all", set(PARTS))):
        use = [r for r in rows if r[1] in kinds]
        with open(OUT / f"{SIDE}_bom_{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Comment", "Designator", "Footprint", "JLCPCB Part #"])
            for k, (comment, package, num, _) in PARTS.items():
                refs = [r[0] for r in use if r[1] == k]
                if refs:
                    w.writerow([comment, ",".join(refs), package, num])
        with open(OUT / f"{SIDE}_cpl_{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
            for ref, _, x, y, rot in use:
                w.writerow([ref, f"{x:.4f}mm", f"{y:.4f}mm", "Bottom", rot])
    print("  部品数:", dict(Counter(r[1] for r in rows)), " 向き:", {k: sorted({r[4] for r in rows if r[1] == k}) for k in PARTS})
    print("  パッドとのずれ最大(mm):", {k: round(v, 3) for k, v in worst.items()})


def gerbers(board, tmp):
    run("pcb", "export", "gerbers", "-o", tmp, "-l", ",".join(LAYERS), "--subtract-soldermask", PCB)
    run("pcb", "export", "drill", "-o", str(tmp) + "/", "--excellon-separate-th", "--excellon-oval-format", "route", PCB)
    files = sorted(p for p in tmp.iterdir() if p.suffix != ".gbrjob")
    z = OUT / f"{SIDE}_gerber.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for p in files:
            f.write(p, p.name)
    return z


def verify(board, z):
    """zipを読み戻し、基板データと突き合わせる"""
    with zipfile.ZipFile(z) as f:
        text = {n: f.read(n).decode("utf-8") for n in f.namelist()}
    gbr = {n: t for n, t in text.items() if not n.endswith(".drl")}
    assert len(gbr) == len(LAYERS), list(gbr)
    for n, t in gbr.items():
        assert t.rstrip().endswith("M02*"), n
        draws = len(re.findall(r"D0[13]\*", t))
        if not n.endswith("F_Paste.gtp"):
            assert draws, f"{n} が空"
    edge = next(t for n, t in gbr.items() if "Edge_Cuts" in n)
    assert "%MOMM*%" in edge and "%FSLAX46Y46*%" in edge
    pts = [(int(a) / 1e6, int(b) / 1e6) for a, b in re.findall(r"X(-?\d+)Y(-?\d+)D0[12]\*", edge)]
    w = max(p[0] for p in pts) - min(p[0] for p in pts)
    h = max(p[1] for p in pts) - min(p[1] for p in pts)
    bb = board.GetBoardEdgesBoundingBox()
    assert abs(w - pcbnew.ToMM(bb.GetWidth())) < .11 and abs(h - pcbnew.ToMM(bb.GetHeight())) < .11

    def drills(name):
        tools, cur, hits, slots = {}, None, Counter(), Counter()
        body = next(t for n, t in text.items() if n.endswith(f"-{name}.drl"))
        for l in body.splitlines():
            if m := re.match(r"T(\d+)C([\d.]+)", l):
                tools[m[1]] = float(m[2])
            elif m := re.match(r"T(\d+)$", l):
                cur = tools.get(m[1])
            elif l.startswith("G00"):
                slots[cur] += 1
            elif re.match(r"X-?[\d.]+Y", l):
                hits[cur] += 1
        return hits, slots
    want = {"PTH": (Counter(), Counter()), "NPTH": (Counter(), Counter())}
    for fp in board.GetFootprints():
        for p in fp.Pads():
            s = p.GetDrillSize()
            if s.x:
                a, b = round(pcbnew.ToMM(min(s.x, s.y)), 3), s.x != s.y
                want["NPTH" if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH else "PTH"][b][a] += 1
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            want["PTH"][0][round(pcbnew.ToMM(t.GetDrillValue()), 3)] += 1
    for n, (hits, slots) in want.items():
        got = [Counter({round(k, 2): v for k, v in c.items()}) for c in drills(n)]
        exp = [Counter() for _ in range(2)]
        for e, c in zip(exp, (hits, slots)):
            for k, v in c.items():
                e[round(k, 2)] += v
        assert got == exp, f"{n} 穴が一致しない {got} / {exp}"
        print(f"  {n}: 穴 {dict(got[0])} 長穴 {dict(got[1])}")
    print(f"  外形 {w:.2f} x {h:.2f} mm ({w * h / 100:.0f} cm2), レイヤー {len(gbr)}, 最小線幅 "
          f"{min(pcbnew.ToMM(t.GetWidth()) for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T):.2f} mm")


def main():
    OUT.mkdir(exist_ok=True)
    board = pcbnew.LoadBoard(str(PCB))
    assert board.GetTracks(), "未配線です"
    print(f"[{SIDE}]")
    with tempfile.TemporaryDirectory() as t:
        drc = Path(t) / "drc.json"
        run("pcb", "drc", "--schematic-parity", "--severity-error", "--format", "json", "-o", drc, PCB)
        d = json.loads(drc.read_text(encoding="utf-8"))
        assert not (d["violations"] or d["unconnected_items"] or d["schematic_parity"]), "DRCエラーがあるので出力しない"
    with tempfile.TemporaryDirectory() as t:
        verify(board, gerbers(board, Path(t)))
    write_parts(board)


if __name__ == "__main__":
    main()
