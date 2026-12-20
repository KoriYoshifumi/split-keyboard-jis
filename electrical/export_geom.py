#!/usr/bin/env python3
"""配線済み基板から、ケース設計に使う部品の位置を ../mechanical/board_geom.json に書き出す (KiCad付属のPythonで実行)"""
import json
from pathlib import Path
import pcbnew
HERE = Path(__file__).resolve().parent
OX, OY = 50.0, 60.0
out = {}
for side in ("left", "right"):
    b = pcbnew.LoadBoard(str(HERE / f"kicad_{side}/{side}.kicad_pcb"))
    mm = pcbnew.ToMM
    box = lambda r: [round(v, 3) for v in (mm(r.GetLeft()) - OX, mm(r.GetTop()) - OY, mm(r.GetRight()) - OX, mm(r.GetBottom()) - OY)]
    xs, ys = [], []
    for d in b.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            for p in (d.GetStart(), d.GetEnd()):
                xs.append(mm(p.x) - OX); ys.append(mm(p.y) - OY)
    parts = []
    for f in b.GetFootprints():
        fab = None
        for g in f.GraphicalItems():
            if g.GetLayer() in (pcbnew.F_Fab, pcbnew.B_Fab) and isinstance(g, pcbnew.PCB_SHAPE):
                r = g.GetBoundingBox()
                if fab is None: fab = pcbnew.BOX2I(r.GetPosition(), r.GetSize())
                else: fab.Merge(r)
        parts.append(dict(ref=f.GetReference(), fp=f.GetFPIDAsString(), x=round(mm(f.GetPosition().x) - OX, 3), y=round(mm(f.GetPosition().y) - OY, 3),
                          back=f.IsFlipped(), fab=box(fab) if fab else None,
                          pads=[box(p.GetBoundingBox()) for p in f.Pads()]))
    out[side] = dict(outline=[round(v, 3) for v in (min(xs), min(ys), max(xs), max(ys))], parts=parts)
(HERE.parent / "mechanical/board_geom.json").write_text(json.dumps(out), encoding="utf-8")
for s, v in out.items():
    print(s, v["outline"])
    for p in v["parts"]:
        if p["ref"][0] in "UJRH" or "Stab" in p["fp"] or p["ref"] in ("D1", "D32", "SW1"): print("  ", p["ref"], p["fp"].split(":")[1], p["x"], p["y"], p["back"], p["fab"])
