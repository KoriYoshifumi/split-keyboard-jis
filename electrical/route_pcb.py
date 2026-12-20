#!/usr/bin/env python3
"""配置済みの基板を自動配線し、GNDの面を敷いてDRCを通す

使い方: KiCad付属のPythonで route_pcb.py left|right
0.25mm格子のA*探索。ぶつかった配線は引きはがして引き直す (表=横優先、裏=縦優先)。
"""
import heapq
import json
import math
import subprocess
import sys
import tempfile
import time
from collections import Counter, deque
from pathlib import Path

import numpy as np
import pcbnew

SIDE = sys.argv[1] if len(sys.argv) == 2 else ""
if SIDE not in ("left", "right"):
    sys.exit("使い方: route_pcb.py left|right")
HERE = Path(__file__).resolve().parent
CLI = Path(sys.executable).resolve().parent / "kicad-cli.exe"
PCB = HERE / f"kicad_{SIDE}" / f"{SIDE}.kicad_pcb"

G = .25            # 格子
TW = .25           # 線幅
CL = .22           # 間隔 (規則0.2 + 斜め配線の余裕)
VR, VD = .3, .3    # ビア半径、ビア穴径
EDGE = .52
HOLE_CL = .27
SCREW_R = 2.4      # ネジ穴のまわりは柱が当たるので配線しない
VIA_COST = 10
SLOW = 1.6         # 優先方向でない向きの費用
LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)


class Grid:
    def __init__(self, board):
        self.board = board
        bb = board.GetBoardEdgesBoundingBox()
        mm = pcbnew.ToMM
        lw = .05
        self.x0, self.y0 = mm(bb.GetLeft()) + lw, mm(bb.GetTop()) + lw
        self.w, self.h = mm(bb.GetWidth()) - 2 * lw, mm(bb.GetHeight()) - 2 * lw
        self.nx, self.ny = int(self.w / G + 1e-6) + 1, int(self.h / G + 1e-6) + 1
        self.n = self.nx * self.ny
        self.X, self.Y = np.meshgrid(np.arange(self.nx) * G, np.arange(self.ny) * G)
        self.own = np.zeros((2, self.ny, self.nx), np.int32)   # 0=空き -1=禁止 n=そのネット専用
        self.vown = np.zeros((self.ny, self.nx), np.int32)
        self.terms = {}

    def dist_rect(self, x0, y0, x1, y1):
        dx = np.maximum(np.maximum(x0 - self.X, self.X - x1), 0)
        dy = np.maximum(np.maximum(y0 - self.Y, self.Y - y1), 0)
        return np.hypot(dx, dy)

    @staticmethod
    def claim(arr, mask, net):
        cur = arr[mask]
        arr[mask] = np.where((cur == 0) | (cur == net), net, -1)

    def hard(self, d, track_gap, via_gap, layers=(0, 1)):
        for l in layers:
            self.own[l][d < track_gap] = -1
        self.vown[d < via_gap] = -1

    def load(self):
        mm = pcbnew.ToMM
        edge = np.minimum(np.minimum(self.X, self.w - self.X), np.minimum(self.Y, self.h - self.Y))
        self.hard(edge, EDGE + TW / 2, EDGE + VR)
        for fp in self.board.GetFootprints():
            ref = fp.GetReference()
            for p in fp.Pads():
                b = p.GetBoundingBox()
                r = (mm(b.GetLeft()) - self.x0, mm(b.GetTop()) - self.y0, mm(b.GetRight()) - self.x0, mm(b.GetBottom()) - self.y0)
                cx, cy = mm(p.GetPosition().x) - self.x0, mm(p.GetPosition().y) - self.y0
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    rad = SCREW_R if ref.startswith("H") else mm(p.GetDrillSize().x) / 2
                    d = np.hypot(self.X - cx, self.Y - cy) - rad
                    self.hard(d, HOLE_CL + TW / 2, HOLE_CL + VR)
                    continue
                if p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE:
                    d = np.maximum(np.hypot(self.X - cx, self.Y - cy) - (r[2] - r[0]) / 2, 0)
                else:
                    d = self.dist_rect(*r)
                layers = [i for i, l in enumerate(LAYERS) if p.IsOnLayer(l)]
                net = p.GetNetCode() or -1
                cl = CL if min(r[2] - r[0], r[3] - r[1]) < .5 else .27   # 狭いのはType-Cの端子だけ
                for i in layers:
                    self.claim(self.own[i], d < cl + TW / 2, net)
                self.claim(self.vown, d < cl + VR, net)
                self.vown[d < VR + .1] = -1        # 自分のパッドの上にもビアは打たない
                if net > 0 and "unconnected-" not in p.GetNetname():
                    inner = d <= 0 if p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE else self.dist_rect(*(r[0] + .05, r[1] + .05, r[2] - .05, r[3] - .05)) <= 1e-9
                    nodes = [int(l * self.n + k) for l in layers for k in np.flatnonzero(inner)]
                    assert nodes, f"{ref}.{p.GetNumber()} に格子点がない"
                    self.terms.setdefault(net, []).append((cx, cy, nodes))
        # マイコンボードの真下: 裏のはんだ面と触れないよう表の配線とビアを避ける
        u = [(mm(p.GetPosition().x) - self.x0, mm(p.GetPosition().y) - self.y0) for p in self.board.FindFootprintByReference("U1").Pads()]
        xs, ys = [a for a, _ in u], [b for _, b in u]
        xa, xb = (0, max(xs) - 1.7) if SIDE == "left" else (min(xs) + 1.7, self.w)
        self.hard(self.dist_rect(xa, min(ys) + 1.7, xb, max(ys) - 1.7), 1e-6, 1e-6, (0,))


class Router:
    def __init__(self, g):
        self.g = g
        self.own = g.own.reshape(-1).tolist()
        self.vown = g.vown.reshape(-1).tolist()
        self.cnt = np.zeros(2 * g.n, np.int32)
        self.vcnt = np.zeros(g.n, np.int32)
        self.hist = np.zeros(2 * g.n, np.float64)
        self.routes = {}
        disk = lambda r: [(dx, dy) for dx in range(-4, 5) for dy in range(-4, 5) if math.hypot(dx, dy) * G < r - 1e-9]
        self.d_tt, self.d_tv, self.d_vv = disk(CL + TW), disk(CL + TW / 2 + VR), disk(CL + 2 * VR)

    def dilate(self, nodes, offs):
        g = self.g
        a = np.fromiter(nodes, np.int64)
        l, k = np.divmod(a, g.n)
        j, i = np.divmod(k, g.nx)
        out = []
        for dx, dy in offs:
            ii, jj = i + dx, j + dy
            ok = (ii >= 0) & (ii < g.nx) & (jj >= 0) & (jj < g.ny)
            out.append((l * g.n + jj * g.nx + ii)[ok])
        return np.unique(np.concatenate(out))

    def masks(self, nodes, vias):
        n = self.g.n
        t = [self.dilate(nodes, self.d_tt)]
        v = [self.dilate(nodes, self.d_tv) % n]
        if vias:
            both = list(vias) + [x + n for x in vias]
            t.append(self.dilate(both, self.d_tv))
            v.append(self.dilate(vias, self.d_vv))
        return np.unique(np.concatenate(t)), np.unique(np.concatenate(v))

    def search(self, net, sources, target, pen):
        g, n, nx = self.g, self.g.n, self.g.nx
        own, vown, hist = self.own, self.vown, self.hist_l
        cnt, vcnt = self.cnt_l, self.vcnt_l
        tx, ty, goal = target
        goal = set(goal)
        pts = [(k % n % nx, k % n // nx) for k in goal]
        gx0, gx1 = min(p[0] for p in pts), max(p[0] for p in pts)
        gy0, gy1 = min(p[1] for p in pts), max(p[1] for p in pts)

        def h(k):
            k %= n
            x, y = k % nx, k // nx
            dx = gx0 - x if x < gx0 else x - gx1 if x > gx1 else 0
            dy = gy0 - y if y < gy0 else y - gy1 if y > gy1 else 0
            return dx + dy - .5858 * min(dx, dy)

        dist = {s: 0. for s in sources}
        prev = {}
        heap = [(h(s), s) for s in sources]
        heapq.heapify(heap)
        done = set()
        hor, ver, dia = (1, SLOW), (SLOW, 1), 1.4143 * (1 + SLOW) / 2
        moves = [[(1, hor[l]), (-1, hor[l]), (nx, ver[l]), (-nx, ver[l]),
                  (nx + 1, dia), (nx - 1, dia), (-nx + 1, dia), (-nx - 1, dia)] for l in (0, 1)]
        while heap:
            _, k = heapq.heappop(heap)
            if k in done:
                continue
            done.add(k)
            if k in goal:
                path = [k]
                while k in prev:
                    k = prev[k]
                    path.append(k)
                return path[::-1]
            base = dist[k]
            for d, c in moves[k >= n]:
                m = k + d          # 外周は禁止なので端の回り込みは起きない
                o = own[m]
                if (o == 0 or o == net) and m not in done:
                    nd = base + c + hist[m] + (pen if cnt[m] else 0)
                    if nd < dist.get(m, 1e18):
                        dist[m] = nd; prev[m] = k
                        heapq.heappush(heap, (nd + h(m), m))
            m = k + n if k < n else k - n
            q = k % n
            o, v = own[m], vown[q]
            if (o == 0 or o == net) and (v == 0 or v == net) and m not in done:
                nd = base + VIA_COST + hist[m] + (pen if cnt[m] else 0) + (pen if vcnt[q] else 0)
                if nd < dist.get(m, 1e18):
                    dist[m] = nd; prev[m] = k
                    heapq.heappush(heap, (nd + h(m), m))
        return None

    def route(self, net, pen):
        terms = list(self.g.terms[net])
        self.cnt_l, self.vcnt_l, self.hist_l = self.cnt.tolist(), self.vcnt.tolist(), self.hist.tolist()
        first = terms.pop(0)
        tree, joined, paths = set(first[2]), [first], []
        while terms:
            t = min(terms, key=lambda t: min(math.hypot(t[0] - a[0], t[1] - a[1]) for a in joined))
            terms.remove(t)
            joined.append(t)
            if tree.isdisjoint(t[2]):
                p = self.search(net, tree, t, pen)
                if p is None:
                    return None
                paths.append(p)
                tree.update(p)
            tree.update(t[2])
        return paths

    def run(self):
        g, n = self.g, self.g.n
        def span(net):
            xs, ys = [t[0] for t in g.terms[net]], [t[1] for t in g.terms[net]]
            return max(xs) - min(xs) + max(ys) - min(ys)
        nets = sorted((k for k, t in g.terms.items() if len(t) > 1), key=span)
        queue, tries, t0 = deque(nets), Counter(), time.time()
        steps = 0
        while queue:
            net = queue.popleft()
            steps += 1
            tries[net] += 1
            if steps > 1500 or tries[net] > 60:
                sys.exit(f"配線できないネット: {self.name(net)} ほか {len(queue)}")
            paths = self.route(net, 15 + 5 * tries[net])
            if paths is None:
                sys.exit(f"経路なし: {self.name(net)}")
            nodes = {k for p in paths for k in p}
            vias = {a % n for p in paths for a, b in zip(p, p[1:]) if abs(a - b) == n}
            if not nodes:
                continue
            tm, vm = self.masks(nodes, vias)
            # このネットの中心線が他ネットの禁止帯に入っていれば、相手を引きはがす
            ts, vs = set(nodes), set(vias)
            for other, (_, otm, ovm, ots, ovs) in list(self.routes.items()):
                if ts.isdisjoint(ots) and vs.isdisjoint(ovs):
                    continue
                hit = np.array([k for k in ts if k in ots], np.int64)
                self.hist[hit] += 2
                self.cnt[otm] -= 1
                self.vcnt[ovm] -= 1
                del self.routes[other]
                queue.append(other)
            self.cnt[tm] += 1
            self.vcnt[vm] += 1
            self.routes[net] = (paths, tm, vm, set(tm.tolist()), set(vm.tolist()))
        print(f"  探索 {steps}回, {time.time() - t0:.0f}秒")

    def name(self, net):
        return self.g.board.FindNet(net).GetNetname()


def commit(board, g, routes):
    n, nx = g.n, g.nx
    def pt(k):
        k %= n
        return pcbnew.VECTOR2I(pcbnew.FromMM(g.x0 + k % nx * G), pcbnew.FromMM(g.y0 + k // nx * G))
    length = vias = 0
    for net, (paths, *_rest) in routes.items():
        seen_via = set()
        for p in paths:
            i = 0
            while i < len(p) - 1:
                d = p[i + 1] - p[i]
                if abs(d) == n:
                    if p[i] % n not in seen_via:
                        seen_via.add(p[i] % n)
                        v = pcbnew.PCB_VIA(board)
                        v.SetPosition(pt(p[i])); v.SetNetCode(net)
                        v.SetWidth(pcbnew.FromMM(2 * VR)); v.SetDrill(pcbnew.FromMM(VD))
                        board.Add(v)
                        vias += 1
                    i += 1
                    continue
                j = i + 1
                while j < len(p) - 1 and p[j + 1] - p[j] == d:
                    j += 1
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(pt(p[i])); t.SetEnd(pt(p[j])); t.SetLayer(LAYERS[p[i] >= n])
                t.SetWidth(pcbnew.FromMM(TW)); t.SetNetCode(net)
                board.Add(t)
                length += pcbnew.ToMM(t.GetLength())
                i = j
    print(f"  配線 {length / 1000:.2f} m, ビア {vias}個")


def pour(board, g):
    gnd = board.FindNet("GND")
    for layer in LAYERS:
        z = pcbnew.ZONE(board)
        z.SetLayer(layer); z.SetNetCode(gnd.GetNetCode())
        o = z.Outline(); o.NewOutline()
        for x, y in ((.5, .5), (g.w - .5, .5), (g.w - .5, g.h - .5), (.5, g.h - .5)):
            o.Append(pcbnew.FromMM(g.x0 + x), pcbnew.FromMM(g.y0 + y))
        z.SetLocalClearance(pcbnew.FromMM(.25)); z.SetMinThickness(pcbnew.FromMM(.25))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def main():
    pro = PCB.with_suffix(".kicad_pro")
    saved = pro.read_bytes()
    board = pcbnew.LoadBoard(str(PCB))
    if board.GetTracks():
        sys.exit("配線済みです。先に make_pcb.py --force で配置だけの状態に戻してください")
    print(f"[{SIDE}]")
    g = Grid(board)
    g.load()
    r = Router(g)
    r.run()
    commit(board, g, r.routes)
    pour(board, g)
    pcbnew.SaveBoard(str(PCB), board)
    pro.write_bytes(saved)
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "drc.json"
        p = subprocess.run([str(CLI), "pcb", "drc", "--schematic-parity", "--severity-all", "--format", "json", "-o", str(out), str(PCB)],
                           capture_output=True, text=True, encoding="utf-8")
        assert p.returncode == 0, p.stderr
        d = json.loads(out.read_text(encoding="utf-8"))
    print("  未配線:", len(d["unconnected_items"]), " 回路図との不一致:", len(d["schematic_parity"]))
    print("  違反:", dict(Counter((v["severity"], v["type"]) for v in d["violations"])))
    seen = Counter()
    for v in d["unconnected_items"] + d["violations"]:
        seen[v["type"]] += 1
        if seen[v["type"]] <= 4:
            print("   ", v["type"], "|", v["description"], "|", " / ".join(f'{i["description"]} @{i["pos"]["x"]:.2f},{i["pos"]["y"]:.2f}' for i in v["items"]))


if __name__ == "__main__":
    main()
