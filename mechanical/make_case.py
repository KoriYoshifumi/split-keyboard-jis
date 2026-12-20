#!/usr/bin/env python3
"""左右分割キーボードのケースを作る (CadQuery)

使い方: make_case.py left|right   (先に ../electrical/export_geom.py で board_geom.json を作る)
座標: x=右, y=奥 (基板データのyを反転), z=上。基板の上面が z=0。単位mm。
出力: case/{side}_plate, _cover, _bottom, _tent5, _tent10 の .stl (印刷姿勢) と {side}_case.step (組立状態)
"""
import json
import sys
from pathlib import Path
import cadquery as cq
import trimesh

SIDE = sys.argv[1]
assert SIDE in ("left", "right")
HERE = Path(__file__).resolve().parent
OUT = HERE / "case"
OUT.mkdir(exist_ok=True)
G = json.loads((HERE / "board_geom.json").read_text(encoding="utf-8"))[SIDE]
KEYS = json.loads((HERE / "layout.json").read_text(encoding="utf-8"))[SIDE]
U = 19.05
X_MIN = 0 if SIDE == "left" else 6.5

# ---- 変えることがありそうな寸法 -----------------------------------------
SW_HOLE = 14.0        # スイッチ穴。fit_test で選んだ値にする
BOLT_L = 12.0         # 皿ネジ M2 の全長
HEAD_D = 4.2          # 皿頭の穴径
HEAD_SINK = 0.3       # 頭を板の面より沈める量
NUT_AF = 4.15         # M2ナットの二面幅 + すき間
BOLT_D = 2.4
TENTS = (5, 10)       # テンティング台の角度
# ---- 高さ ----------------------------------------------------------------
PCB_T = 1.6
PLATE_TOP, PLATE_T = 5.0, 1.5      # MXは基板上面からプレート上面まで5.0
GAP_UNDER = 3.8                    # 基板の下 (Type-C 約3.3mm、ソケット約1.9mm)
FLOOR_T = 2.4
COVER_TOP, COVER_T = 10.0, 2.0
Z_FLOOR = -PCB_T - GAP_UNDER
Z_BOTTOM = Z_FLOOR - FLOOR_T
# ---- 平面 ----------------------------------------------------------------
CLR, WALL = 0.4, 2.0
POST_D = 4.9                       # スイッチ間で取れる上限が約5.0
X0, YT, X1, YB = G["outline"]      # 基板外形 (y下向き)
A = CLR + WALL
PORT_W, PORT_H = 13.0, 7.2         # ケーブルの樹脂部が入る大きさ
USB_Z = 2.54 + 1.0 + 1.6           # ピンヘッダで浮かせたマイコンのType-C中心
LINK_Z = -PCB_T - 1.6


def box(x0, y0, x1, y1, z0, z1):
    """基板データと同じy下向きの座標で直方体を作る"""
    return cq.Workplane("XY", origin=((x0 + x1) / 2, -(y0 + y1) / 2, z0)).box(
        x1 - x0, y1 - y0, z1 - z0, centered=(True, True, False))


def cyl(x, y, d, z0, z1):
    return cq.Workplane("XY", origin=(x, -y, z0)).circle(d / 2).extrude(z1 - z0)


def union(items):
    items = list(items)
    r = items[0]
    for i in items[1:]:
        r = r.union(i)
    return r


parts = {p["ref"]: p for p in G["parts"]}
HOLES = sorted((p["x"], p["y"]) for r, p in parts.items() if r[0] == "H")
KEY_HOLES = [h for h in HOLES if h[1] > 0]
COVER_HOLES = [h for h in HOLES if h[1] < 0]
assert len(COVER_HOLES) == 2
U1, J1 = parts["U1"], parts["J1"]
MCU = (U1["x"] - 11.75, U1["y"] - 9, U1["x"] + 11.75, U1["y"] + 9)
OUTER = "left" if SIDE == "left" else "right"      # USBのある側面


def key_center(k):
    return (k["x"] + k["w"] / 2 - X_MIN) * U, (k["y"] + k["h"] / 2) * U


def usb_port():
    x0, x1 = (X0 - A - 1, X0 - 0.05) if OUTER == "left" else (X1 + 0.05, X1 + A + 1)
    return box(x0, U1["y"] - PORT_W / 2, x1, U1["y"] + PORT_W / 2, USB_Z - PORT_H / 2, USB_Z + PORT_H / 2)


def countersink(x, y):
    """皿頭の穴。頭の上面が PLATE_TOP - HEAD_SINK に来る"""
    z = PLATE_TOP - HEAD_SINK
    cone = cq.Workplane("XY", origin=(x, -y, z)).circle(HEAD_D / 2).workplane(offset=-(HEAD_D - BOLT_D) / 2).circle(BOLT_D / 2).loft()
    return cone.union(cyl(x, y, HEAD_D, z - 0.001, PLATE_TOP + 0.01))


# ---- プレート --------------------------------------------------------------
def make_plate():
    zb = PLATE_TOP - PLATE_T
    p = box(X0, 0.2, X1, YB, zb, PLATE_TOP)
    # 行の境目の補強。スイッチ穴から0.5mm以上離す
    ribs = union(box(X0 + .5, r * U - 1, X1 - .5, r * U + 1, zb - 2.8, zb + .01) for r in range(1, 5))
    p = p.union(ribs)
    cuts = []
    for k in KEYS:
        cx, cy = key_center(k)
        cuts.append(box(cx - SW_HOLE / 2, cy - SW_HOLE / 2, cx + SW_HOLE / 2, cy + SW_HOLE / 2, -1, 6))
        cuts.append(box(cx - 7.4, cy - 7.4, cx + 7.4, cy + 7.4, -1, zb))      # スイッチ下側の逃げ
        if k["w"] >= 2 or k["h"] >= 2:            # スタビライザー (基板取付タイプ)
            for s in (-11.906, 11.906):
                if k["h"] >= 2:
                    cuts.append(box(cx - 6.5 - 1, cy + s - 3.5, cx + 8.5, cy + s + 3.5, -1, 6))
                else:
                    cuts.append(box(cx + s - 3.5, cy - 6.5 - 1, cx + s + 3.5, cy + 8.5, -1, 6))
            # 左右をつなぐ針金と台座の通り道 (板の下だけ)
            if k["h"] >= 2:
                cuts.append(box(cx - 8.5, cy - 15.4, cx + 8.5, cy + 15.4, -1, zb))
            else:
                cuts.append(box(cx - 15.4, cy - 8.5, cx + 15.4, cy + 8.5, -1, zb))
    p = p.cut(union(cuts))
    p = p.union(union(cyl(x, y, POST_D, 0, zb + .01) for x, y in KEY_HOLES))
    for x, y in KEY_HOLES:
        p = p.cut(cyl(x, y, BOLT_D, -1, 6)).cut(countersink(x, y))
    return p


# ---- 奥のカバー --------------------------------------------------------------
def make_cover():
    xa, xb, ya = X0 - A, X1 + A, YT - A
    c = box(xa, ya, xb, 0, PLATE_TOP, COVER_TOP).edges("|Z and >Y").fillet(3)
    c = c.edges(">Z").chamfer(0.6)
    c = c.cut(box(X0 - CLR, YT - CLR, X1 + CLR, 1, 0, COVER_TOP - COVER_T))
    # 手前の壁。マイコンの近くはすき間がないので付けない
    fx0, fx1 = (MCU[2] + 1, X1 + CLR + .01) if OUTER == "left" else (X0 - CLR - .01, MCU[0] - 1)
    c = c.union(box(fx0, -1.2, fx1, 0, PLATE_TOP, COVER_TOP - COVER_T + .01))
    for x, y in COVER_HOLES:
        x0 = min(max(x, X0 + 3.4), X1 - 3.4)
        c = c.union(cyl(x0, y, 6.8, 0, COVER_TOP - COVER_T + .01))
    for x, y in COVER_HOLES:
        c = c.cut(cyl(x, y, BOLT_D, -1, 20)).cut(countersink(x, y)).cut(cyl(x, y, HEAD_D + .4, PLATE_TOP, 20))
    c = c.cut(usb_port())
    tx = {"USB": U1["x"], "LINK": J1["x"]}
    for t, x in tx.items():
        c = c.cut(cq.Workplane("XY", origin=(x, 9.75, COVER_TOP - .4)).text(t, 6, 1, font="Arial", kind="bold"))
    return c


# ---- 底 ----------------------------------------------------------------------
def make_bottom():
    xa, xb, ya, yb = X0 - A, X1 + A, YT - A, YB + A
    b = box(xa, ya, xb, yb, Z_BOTTOM, PLATE_TOP).edges("|Z").fillet(3)
    b = b.edges("<Z").chamfer(0.6)
    inner = box(X0 - CLR, YT - CLR, X1 + CLR, YB + CLR, Z_FLOOR, 20).edges("|Z").fillet(1)
    b = b.cut(inner)
    b = b.union(union(cyl(x, y, POST_D, Z_FLOOR - .01, -PCB_T) for x, y in HOLES))
    tip = PLATE_TOP - HEAD_SINK - BOLT_L
    seat = tip + 1.6                     # ナット(厚さ1.6)の上面。先端がナットの下面にそろう
    assert Z_BOTTOM <= tip and seat - Z_BOTTOM >= 1.6, "ネジの長さと底の厚さが合わない"
    for x, y in HOLES:
        nut = cq.Workplane("XY", origin=(x, -y, Z_BOTTOM - 1)).polygon(6, NUT_AF / 0.8660254).extrude(seat - Z_BOTTOM + 1)
        # ナット穴の天井に0.2mmの膜を残し、印刷の垂れを防ぐ。ネジで突き破る
        b = b.cut(nut).cut(cyl(x, y, BOLT_D, seat + .2, 5))
    b = b.cut(usb_port())
    b = b.cut(box(J1["x"] - PORT_W / 2, YT - A - 1, J1["x"] + PORT_W / 2, YT - .05, LINK_Z - PORT_H / 2, LINK_Z + PORT_H / 2))
    return b


# ---- テンティング台 ------------------------------------------------------------
def make_tent(deg):
    """ケースを上から載せるだけの枠。内側 (左右の手の間) が高くなる"""
    xa, xb, ya, yb = X0 - A, X1 + A, YT - A, YB + A
    c, lip, ledge, base = .4, 2.2, 13, 2.5
    t = box(xa - c - lip, ya - c - lip, xb + c + lip, yb + c + lip, Z_BOTTOM - 60, Z_BOTTOM + 3.5).edges("|Z").fillet(4)
    t = t.cut(box(xa - c, ya - c, xb + c, yb + c, Z_BOTTOM, 50).edges("|Z").fillet(3))
    t = t.cut(box(xa + ledge, ya + ledge, xb - ledge, yb - ledge, -200, 50).edges("|Z").fillet(6))
    t = t.cut(box(J1["x"] - 9, ya - 10, J1["x"] + 9, ya - c + .01, Z_BOTTOM, 50))
    low = xa - c - lip if OUTER == "left" else xb + c + lip
    s = -deg if OUTER == "left" else deg
    piv = (low, 0, Z_BOTTOM)
    t = t.rotate(piv, (low, 1, Z_BOTTOM), s)
    ground = Z_BOTTOM - base
    t = t.cut(cq.Workplane("XY", origin=((xa + xb) / 2, -(ya + yb) / 2, ground - 300)).box(600, 600, 300, centered=(True, True, False)))
    return t, (piv, (low, 1, Z_BOTTOM), s)


# ---- 実物の代わりの部品 (干渉検査用) ----------------------------------------------
def electronics():
    r = {}
    pcb = box(X0, YT, X1, YB, -PCB_T, 0)
    for x, y in HOLES:
        pcb = pcb.cut(cyl(x, y, 2.2, -5, 5))
    r["基板"] = pcb
    low = []
    for ref, p in parts.items():
        if ref.startswith("SW"):
            x, y = p["x"], p["y"]
            low.append(box(x - 6.1, y - 6.9, x + 4.9, y - .9, -PCB_T - 1.9, -PCB_T))
            low.append(cyl(x, y, 4, -3.4, -PCB_T))
            low += [box(*q, -PCB_T - 1.9, -PCB_T) for q in p["pads"] if q[2] - q[0] > 2.4 and abs(q[2] - q[0] - (q[3] - q[1])) < .1 and q[3] < y - 0.5 and (q[0] < x - 5.5 or q[2] > x + 4.5)]
            if "Stab" in p["fp"]:
                low += [box(*q, -PCB_T - 2.2, -PCB_T) for q in p["pads"] if min(abs(abs((q[0] + q[2]) / 2 - x) - 11.906), abs(abs((q[1] + q[3]) / 2 - y) - 11.906)) < .05]
        elif ref[0] in "DR":
            low += [box(*q, -PCB_T - 1.4, -PCB_T) for q in p["pads"] + [p["fab"]]]
    r["裏面の部品"] = union(low)
    f = J1["fab"]
    r["接続用Type-C"] = box(*f, -PCB_T - 3.3, -PCB_T)
    r["マイコンの足"] = union(box(*q, -PCB_T - 3.0, 2.54) for q in U1["pads"])
    r["マイコン"] = box(*MCU, 2.54, 3.54).union(box(*(MCU[0] + .5, MCU[1] + .5, MCU[2] - .5, MCU[3] - .5), 3.5, 5.0))
    ux = (MCU[0] - 1.2, MCU[0] + 6) if OUTER == "left" else (MCU[2] - 6, MCU[2] + 1.2)
    r["マイコンのType-C"] = box(ux[0], U1["y"] - 4.6, ux[1], U1["y"] + 4.6, 3.5, 6.8)
    r["スイッチ"] = union([box(x - 6.95, y - 6.95, x + 6.95, y + 6.95, 0.01, 5.0).union(box(x - 7.8, y - 7.8, x + 7.8, y + 7.8, 5.01, 11.6))
                       for x, y in map(key_center, KEYS)])
    caps = []
    for k in KEYS:
        x, y = (k["x"] - X_MIN) * U, k["y"] * U
        g = .45
        # 押し切った高さまで下へ伸ばした範囲
        c = box(x + g, y + g, x + k["w"] * U - g, y + k["h"] * U - g, 6.2, 18)
        if k["label"] == "Enter":
            c = c.union(box(x - .25 * U + g, y + g, x + 5, y + U - g, 6.2, 18))
        caps.append(c)
    r["キーキャップ"] = union(caps)
    r["ネジ"] = union(cyl(x, y, 2.0, PLATE_TOP - HEAD_SINK - BOLT_L, PLATE_TOP - HEAD_SINK).union(
        cq.Workplane("XY", origin=(x, -y, PLATE_TOP - HEAD_SINK)).circle(2).workplane(offset=-1).circle(1).loft()) for x, y in HOLES)
    return r


def volume(a, b):
    i = a.intersect(b)
    return sum(s.Volume() for s in i.solids().vals()) if i.vals() else 0.0


def export(name, shape, flip):
    s = shape.rotate((0, 0, 0), (1, 0, 0), 180) if flip else shape
    path = OUT / f"{SIDE}_{name}.stl"
    cq.exporters.export(s, str(path), tolerance=.02, angularTolerance=.15)
    m = trimesh.load(path)
    m.apply_translation(-m.bounds[0])
    m.export(path)
    m = trimesh.load(path)
    n = len(m.split(only_watertight=False))
    ok = m.is_watertight and m.is_winding_consistent and n == 1
    d = m.extents
    print(f"  {path.name}: {d[0]:.1f} x {d[1]:.1f} x {d[2]:.1f} mm, {m.volume / 1000:.1f}cm3, かたまり{n}, 閉じた形状{'OK' if ok else 'NG'}")
    return ok and max(d) < 250


def main():
    print(f"[{SIDE}]")
    case = {"plate": make_plate(), "cover": make_cover(), "bottom": make_bottom()}
    tents = {d: make_tent(d) for d in TENTS}
    el = electronics()
    bad = 0
    names = list(case)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = volume(case[a], case[b])
            if v > .05: bad += 1; print(f"  干渉 {a} / {b}: {v:.2f}mm3")
        for n, e in el.items():
            v = volume(case[a], e)
            if n == "ネジ" and a == "bottom":
                v -= 0.2 * 3.1416 * len(HOLES)          # 突き破る膜
            if v > .05: bad += 1; print(f"  干渉 {a} / {n}: {v:.2f}mm3")
    for d, (t, (p, q, s)) in tents.items():
        v = volume(t, case["bottom"].rotate(p, q, s))
        if v > .05: bad += 1; print(f"  干渉 テンティング{d} / bottom: {v:.2f}mm3")
    ok = all([export("plate", case["plate"], True), export("cover", case["cover"], True), export("bottom", case["bottom"], False)]
             + [export(f"tent{d}", t[0], False) for d, t in tents.items()])
    asm = cq.Assembly()
    for n, s in case.items(): asm.add(s, name=n)
    for n, s in (("pcb", el["基板"]), ("mcu", el["マイコン"]), ("keycaps", el["キーキャップ"])): asm.add(s, name=n)
    asm.export(str(OUT / f"{SIDE}_case.step"))
    import pickle
    tmp = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if tmp:          # 図を描くための中間データ
        def mesh(s):
            v, f = s.val().tessellate(.05, .2) if len(s.vals()) == 1 else cq.Compound.makeCompound(s.vals()).tessellate(.05, .2)
            return [(p.x, p.y, p.z) for p in v], f
        data = {**{n: mesh(s) for n, s in case.items()}, "pcb": mesh(el["基板"]), "caps": mesh(el["キーキャップ"]), "sw": mesh(el["スイッチ"]),
                "mcu": mesh(el["マイコン"]), "tent10": mesh(tents[10][0]), "tentrot": tents[10][1], "bolt": mesh(el["ネジ"])}
        (tmp / f"{SIDE}.pkl").write_bytes(pickle.dumps(data))
    print(f"  組立時: 奥行き {YB - YT + 2 * A:.1f}mm, 幅 {X1 - X0 + 2 * A:.1f}mm, 底からプレート上面 {PLATE_TOP - Z_BOTTOM:.1f}mm")
    print("  結果:", "OK" if ok and not bad else f"要修正 (干渉{bad}件)")
    return 0 if ok and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
