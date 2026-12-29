#!/usr/bin/env python3
"""マイコンをはんだ付けするときの台を作る (CadQuery)

使い方: make_jig.py left|right [中間フォルダ]
座標は make_case.py と同じ。出力: jig/{L1,L2,R1,R2,foot}.stl (印刷姿勢)
  1 = 表を上にした基板の角を支える台 (マイコン側の23か所を付ける)
  2 = 裏返した基板の角を支える台 (基板側の23か所を付ける)
  foot = 基板の反対側の端を同じ高さで支える足。左右、表裏で共通
"""
import pickle
import sys
from pathlib import Path
import cadquery as cq
import trimesh
import make_case as C
from make_case import box, cyl, union, volume

LEFT = C.SIDE == "left"
OUT = C.HERE / "jig"
OUT.mkdir(exist_ok=True)
H = 12.0                 # 机から基板までの高さ。切る前のピン (約5mm) とType-Cが浮く
FLOOR = 2.0
GAP = 0.3                # 基板のふちとのすき間
WALL = 3.0
UX, UY = C.U1["x"], C.U1["y"]
EDGE = C.X0 if LEFT else C.X1
INNER = C.X1 if LEFT else C.X0
D = 1 if LEFT else -1    # 外側のふちから内側へ向かう向き


def b(u0, u1, y0, y1, z0, z1):
    """u = 外側のふちからの距離"""
    x = sorted((EDGE + D * u0, EDGE + D * u1))
    return box(x[0], y0, x[1], y1, z0, z1)


def corner_walls(z0, z1):
    """基板の角を決める壁。USBの口の前は空ける"""
    yt = C.YT - GAP
    return union([b(-GAP - WALL, 44, yt - WALL, yt, z0, z1),
                  b(-GAP - WALL, -GAP, yt - WALL, UY - 6.5, z0, z1),
                  b(-GAP - WALL, -GAP, UY + 6.5, 16, z0, z1)])


def label(body, t, y, z, up):
    """基板が触れる面に文字を彫る。up=False は下 (裏返して使う側) から読む向き"""
    x = EDGE + D * 37
    s = cq.Workplane("XY", origin=(x, -y, z - (.6 if up else .01))).text(t, 7, .61, font="Arial", kind="bold")
    return body.cut(s if up else s.mirror("YZ", (x, 0, 0)))


def face_up():
    """基板の裏面 z=-1.6 を下から支える。支える所は部品のない場所だけ"""
    top = -C.PCB_T
    z = top - H
    j = b(-GAP - WALL, 44, C.YT - GAP - WALL, 16, z, z + FLOOR)
    j = j.union(b(5, 18, UY - 4.3, UY + 4.3, z, top))            # マイコンの真下
    j = j.union(b(30.5, 44, C.YT + 1, -3, z, top))                 # 内側
    j = j.union(corner_walls(z, -.4))
    return label(j, "L1" if LEFT else "R1", -10.5, top, True)


def face_down():
    """裏返した基板の表面 z=0 を支える。ここではz上向きが机の側"""
    j = b(-GAP - WALL, 44, C.YT - GAP - WALL, 16, 0, H)
    j = j.cut(b(-10, 25.5, C.YT - GAP, UY + 10.5, -1, H - FLOOR))   # マイコンの入るくぼみ
    j = j.union(corner_walls(-1.2, H)).cut(b(-10, 0, UY - 6.5, UY + 6.5, -5, H - FLOOR))
    # 材料を減らす穴 (支える面は残す)
    j = j.cut(b(30, 40, C.YT + 4, 12, 3, H + 1))
    return label(j, "L2" if LEFT else "R2", -10.5, 0, False)


def foot():
    """内側のふちの下に置く足。幅1mmの段に載せる"""
    s = sorted((INNER + D * (GAP + 9), INNER - D * 1.0))  # 部品のない範囲
    f = box(s[0], 0, s[1], 90, -C.PCB_T - H, -C.PCB_T)
    w = sorted((INNER + D * GAP, INNER + D * (GAP + 9)))
    s = sorted((INNER + D * (GAP + 9), INNER - D * 12))
    f = f.union(box(s[0], 0, s[1], 90, -C.PCB_T - H, -C.PCB_T - H + FLOOR))     # 倒れ止め
    return f.union(box(w[0], 0, w[1], 90, -C.PCB_T - H, -.4))


def export(name, s, flip):
    p = OUT / f"{name}.stl"
    cq.exporters.export(s.rotate((0, 0, 0), (1, 0, 0), 180) if flip else s, str(p), tolerance=.02, angularTolerance=.15)
    m = trimesh.load(p)
    m.apply_translation(-m.bounds[0])
    m.export(p)
    m = trimesh.load(p)
    ok = m.is_watertight and len(m.split(only_watertight=False)) == 1
    print(f"  {p.name}: {' x '.join(f'{v:.1f}' for v in m.extents)} mm, {m.volume / 1000:.1f}cm3, {'OK' if ok else 'NG'}")
    return ok


def main():
    el = C.electronics()
    pins = union(box(q[0], q[1], q[2], q[3], -C.PCB_T - 8, 7) for q in C.U1["pads"])   # 切る前の足。上下とも長めに見る
    use = {k: el[k] for k in ("基板", "裏面の部品", "接続用Type-C", "マイコン", "マイコンのType-C")} | {"切る前の足": pins}
    up, down, ft = face_up(), face_down(), foot()
    n = "L" if LEFT else "R"
    # 裏返したときの足は、基板の厚み方向に反転したもの
    ft2 = ft.mirror("XY", (0, 0, -C.PCB_T / 2))
    bad = 0
    for a, s in ((n + "1", up), (n + "2", down), ("foot(表)", ft), ("foot(裏返し)", ft2)):
        for k, e in use.items():
            v = volume(s, e)
            if v > .01:
                bad += 1
                print(f"  干渉 {a} / {k}: {v:.2f}mm3")
    for a, s, z in ((n + "1", up, -C.PCB_T - .05), (n + "2", down, .05)):
        t = s.intersect(box(-50, -50, 250, 150, z - .04, z + .04)).intersect(box(C.X0, C.YT, C.X1, C.YB, -20, 20))
        print(f"  {a} が基板に触れる面積: {sum(x.Volume() for x in t.solids().vals()) / .08:.0f}mm2")
    ok = export(n + "1", up, False) & export(n + "2", down, True)
    if LEFT:
        ok &= export("foot", ft, False)
    if len(sys.argv) > 2:
        def mesh(s):
            v, f = s.val().tessellate(.05, .2) if len(s.vals()) == 1 else cq.Compound.makeCompound(s.vals()).tessellate(.05, .2)
            return [(p.x, p.y, p.z) for p in v], f
        d = {"up": up, "down": down, "foot": ft, "foot2": ft2, "pcb": el["基板"], "mcu": el["マイコン"].union(el["マイコンのType-C"]), "low": el["裏面の部品"], "link": el["接続用Type-C"],
             "pins": union(box((q[0] + q[2]) / 2 - .32, (q[1] + q[3]) / 2 - .32, (q[0] + q[2]) / 2 + .32, (q[1] + q[3]) / 2 + .32, -6.5, 5.5) for q in C.U1["pads"])}
        (Path(sys.argv[2]) / f"jig_{C.SIDE}.pkl").write_bytes(pickle.dumps({k: mesh(v) for k, v in d.items()}))
    print("  結果:", "OK" if ok and not bad else "要修正")
    return 0 if ok and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
