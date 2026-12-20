#!/usr/bin/env python3
"""HHKB日本語配列 左右分割: 配列データと実寸確認用プレートを生成する (標準ライブラリのみ)

座標はHHKB本体の左上を原点とするu単位 (1u = 19.05mm)、yは手前向きが正。
STLは印刷姿勢 (キー側の面がベッド、補強が上向き) で出力する。サポート不要。
"""
import json
import struct
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parent

U = 19.05        # キーピッチ
HOLE = 14.0      # MXスイッチ穴
PLATE_T = 1.5    # MXの爪が掛かる板厚
MARGIN = 3.0     # キー領域の外側に足す幅
WALL_T = 2.4     # 外周壁の厚み
WALL_H = 10.0    # プレート上面から机までの高さ (スイッチのピン先は約8.3mm)
RIB_W = 2.0      # 行間の補強リブ幅
RIB_H = 4.0      # プレート上面からリブ先端まで

# (開始x, [キー名 or (キー名, 幅)]...)  数値だけの要素は隙間
LEFT = [
    (0, ["Esc", "1", "2", "3", "4", "5", "6"]),
    (0, [("Tab", 1.5), "Q", "W", "E", "R", "T"]),
    (0, [("半/全", 1.75), "A", "S", "D", "F", "G"]),
    (0, [("Shift", 2), "Z", "X", "C", "V", "B"]),
    (0, ["Fn", 0.25, "Win", "◇", "Alt", "Del", ("Space", 1.25)]),
]
RIGHT = [
    (7, ["7", "8", "9", "0", "-", "^", "¥", "BS"]),
    (6.5, ["Y", "U", "I", "O", "P", "@", "["]),
    (6.75, ["H", "J", "K", "L", ";", ":", "]"]),
    (7, ["N", "M", ",", ".", "/", "_", "↑", "Shift"]),
    (6.5, [("Space", 1.25), "変換", "かな", "Alt", "Fn", 0.25, "←", "↓", "→"]),
]
# ISO Enter: 下段側1.25u幅の中心・2行の中間に軸が来る
ENTER = dict(label="Enter", x=13.75, y=1, w=1.25, h=2)


def expand(rows):
    keys = []
    for y, (x, items) in enumerate(rows):
        for it in items:
            if isinstance(it, (int, float)):
                x += it
                continue
            label, w = it if isinstance(it, tuple) else (it, 1)
            keys.append(dict(label=label, x=x, y=y, w=w, h=1))
            x += w
    return keys


def center(k):
    return (k["x"] + k["w"] / 2) * U, (k["y"] + k["h"] / 2) * U


def hole_rect(cx, cy, size):
    return (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2)


def inside(r, x, y):
    return r[0] < x < r[2] and r[1] < y < r[3]


def solid_mesh(outline, holes, wall, ribs):
    """直方体の組合せを共通格子で分割し、隙間のない表面メッシュにする"""
    x0, y0, x1, y1 = outline
    inner = (x0 + WALL_T, y0 + WALL_T, x1 - WALL_T, y1 - WALL_T)
    rects = [outline] + holes + ribs + ([inner] if wall else [])

    def cuts(vals):
        return sorted({round(v, 5) for v in vals})

    xs = cuts(v for r in rects for v in (r[0], r[2]))
    ys = cuts(v for r in rects for v in (r[1], r[3]))
    zs = cuts([0, PLATE_T] + ([RIB_H] if ribs else []) + ([WALL_H] if wall else []))

    def filled(x, y, z):
        if not inside(outline, x, y):
            return False
        if z < PLATE_T:
            return not any(inside(h, x, y) for h in holes)
        if wall and not inside(inner, x, y):
            return True
        return z < RIB_H and any(inside(r, x, y) for r in ribs)

    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    mid = lambda a, i: (a[i] + a[i + 1]) / 2
    cell = {(i, j, k) for i in range(nx) for j in range(ny) for k in range(nz)
            if filled(mid(xs, i), mid(ys, j), mid(zs, k))}
    # 各面の4隅 (外向き法線に対して反時計回り)
    faces = {
        (-1, 0, 0): [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)],
        (1, 0, 0): [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)],
        (0, -1, 0): [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],
        (0, 1, 0): [(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)],
        (0, 0, -1): [(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)],
        (0, 0, 1): [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],
    }
    tris = []
    for (i, j, k) in sorted(cell):
        for (dx, dy, dz), quad in faces.items():
            if (i + dx, j + dy, k + dz) in cell:
                continue
            p = [(xs[i + a], ys[j + b], zs[k + c]) for a, b, c in quad]
            tris += [((dx, dy, dz), p[0], p[1], p[2]), ((dx, dy, dz), p[0], p[2], p[3])]
    return tris


def write_stl(path, tris):
    ox = min(v[0] for t in tris for v in t[1:])
    oy = min(v[1] for t in tris for v in t[1:])
    with open(path, "wb") as f:
        f.write(b"split hhkb jis test plate".ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for n, *vs in tris:
            f.write(struct.pack("<3f", *n))
            for x, y, z in vs:
                f.write(struct.pack("<3f", x - ox, y - oy, z))
            f.write(b"\0\0")


def verify(path, expected_holes):
    """書き出したSTLを読み直し、閉じた形状か・寸法・穴の数を調べる"""
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 80)[0]
    assert len(data) == 84 + 50 * n, "STLの長さが不正"
    edges, vol, pts, bottom = Counter(), 0.0, [], 0.0
    for t in range(n):
        v = struct.unpack_from("<12f", data, 84 + 50 * t)
        nrm, (a, b, c) = v[:3], (v[3:6], v[6:9], v[9:12])
        cr = ((b[1]-a[1])*(c[2]-a[2]) - (b[2]-a[2])*(c[1]-a[1]),
              (b[2]-a[2])*(c[0]-a[0]) - (b[0]-a[0])*(c[2]-a[2]),
              (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]))
        assert sum(p * q for p, q in zip(cr, nrm)) > 0, "面の向きが逆"
        vol += sum(p * q for p, q in zip(a, cr)) / 6
        if nrm[2] == -1:
            bottom += abs(cr[2]) / 2
        for p, q in ((a, b), (b, c), (c, a)):
            edges[p, q] += 1
        pts += [a, b, c]
    assert all(c == 1 and edges[q, p] == 1 for (p, q), c in edges.items()), "閉じていない辺がある"
    size = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)]
    open_area = size[0] * size[1] - bottom
    assert abs(open_area - sum(h * h for h in expected_holes)) < 0.5, "穴の面積が合わない"
    print(f"{path.name}: {size[0]:.2f} x {size[1]:.2f} x {size[2]:.1f} mm, "
          f"穴{len(expected_holes)}個, 体積{vol/1000:.1f}cm3, 閉じた形状OK")


def plate(name, keys, x_min, x_max):
    outline = (x_min * U - MARGIN, -MARGIN, x_max * U + MARGIN, 5 * U + MARGIN)
    holes = [hole_rect(*center(k), HOLE) for k in keys]
    ribs = []
    for row in range(1, 5):
        y = row * U
        x_end = outline[2] - WALL_T
        if any(k["label"] == "Enter" for k in keys) and row == 2:
            x_end = ENTER["x"] * U  # Enterのスイッチを避ける
        ribs.append((outline[0] + WALL_T, y - RIB_W / 2, x_end, y + RIB_W / 2))
    for h in holes:
        for r in ribs:
            assert h[2] <= r[0] or r[2] <= h[0] or h[3] <= r[1] or r[3] <= h[1], "リブと穴が干渉"
    path = OUT / "layout_check" / f"{name}.stl"
    write_stl(path, solid_mesh(outline, holes, True, ribs))
    verify(path, [HOLE] * len(holes))


def coupon():
    sizes = [13.9, 14.0, 14.1, 14.2]  # 左から順
    holes = [hole_rect((i + .5) * U, U / 2, s) for i, s in enumerate(sizes)]
    path = OUT / "layout_check/fit_test.stl"
    write_stl(path, solid_mesh((0, 0, len(sizes) * U, U), holes, False, []))
    verify(path, sizes)


def svg(left, right):
    gap, m = 1.0, 8
    w, h = (15 + gap) * U + 2 * m, 5 * U + 2 * m
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
         f'viewBox="{-m} {-m} {w} {h}" font-family="sans-serif" font-size="4" text-anchor="middle">'
         f'<rect x="{-m}" y="{-m}" width="{w}" height="{h}" fill="#fff"/>']
    for keys, dx in ((left, 0), (right, gap)):
        for k in keys:
            x, y = (k["x"] + dx) * U, k["y"] * U
            cw, ch = k["w"] * U, k["h"] * U
            cx, cy = x + cw / 2, y + ch / 2
            if k["label"] == "Enter":
                d = f"M{x-.25*U+.5} {y+.5}H{x+cw-.5}V{y+ch-.5}H{x+.5}V{y+U-.5}H{x-.25*U+.5}Z"
                s.append(f'<path d="{d}" fill="#f4f4f4" stroke="#555" stroke-width=".3"/>')
            else:
                s.append(f'<rect x="{x+.5}" y="{y+.5}" width="{cw-1}" height="{ch-1}" rx="1" '
                         f'fill="#f4f4f4" stroke="#555" stroke-width=".3"/>')
            s.append(f'<rect x="{cx-HOLE/2}" y="{cy-HOLE/2}" width="{HOLE}" height="{HOLE}" '
                     f'fill="none" stroke="#39c" stroke-width=".2"/>'
                     f'<text x="{cx}" y="{cy+1.4}">{k["label"]}</text>')
    (OUT / "layout.svg").write_text("\n".join(s) + "</svg>\n", encoding="utf-8")


def main():
    left, right = expand(LEFT), expand(RIGHT) + [ENTER]
    assert (len(left), len(right)) == (31, 39)
    # u単位の占有が重ならず、HHKB本体の15u x 5uに収まること
    used = Counter()
    for k in left + right:
        x0 = k["x"] - (.25 if k["label"] == "Enter" else 0)
        for row in range(k["y"], k["y"] + k["h"]):
            start = x0 if row == 1 else k["x"]
            for q in range(round(start * 4), round((k["x"] + k["w"]) * 4)):
                used[q, row] += 1
    assert max(used.values()) == 1 and max(q for q, _ in used) == 59, "キーの重なり/はみ出し"
    (OUT / "layout.json").write_text(json.dumps(
        dict(unit_mm=U, left=left, right=right), ensure_ascii=False, indent=1), encoding="utf-8")
    svg(left, right)
    plate("plate_left", left, 0, 7)
    plate("plate_right", right, 6.5, 15)
    coupon()


if __name__ == "__main__":
    main()
