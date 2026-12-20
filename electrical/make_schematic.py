#!/usr/bin/env python3
"""回路図 (KiCad 10) を layout.json から生成し、ERCとネット照合まで行う

使い方: KiCad付属のPythonで make_schematic.py left または right
KiCad上で手直しした後に再実行すると上書きされるので注意。
"""
import json
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
KICAD = Path(sys.executable).resolve().parent.parent
SYMBOLS = KICAD / "share/kicad/symbols"
CLI = KICAD / "bin/kicad-cli.exe"
NAME = sys.argv[1] if len(sys.argv) == 2 else ""
if NAME not in ("left", "right"):
    sys.exit("使い方: make_schematic.py left|right")
IS_LEFT = NAME == "left"
DIR = HERE / f"kicad_{NAME}"

# ---- 設計値 -------------------------------------------------------------
ROW_PINS = [f"GP{n}" for n in range(2, 7)]    # ROW0..4
COL_PINS = [f"GP{n}" for n in range(7, 14 if IS_LEFT else 15)]   # 左 COL0..6 / 右 COL0..7
TX, RX = "GP0", "GP1"
# RP2040-Zero (USBを上にして上から見た並び): 左辺、右辺、下辺
MCU_LEFT = ["5V", "GND", "3V3", "GP29", "GP28", "GP27", "GP26", "GP15", "GP14"]
MCU_RIGHT = [f"GP{n}" for n in range(0, 9)]
MCU_BOTTOM = ["GP13", "GP12", "GP11", "GP10", "GP9"]
# -------------------------------------------------------------------------

NS = uuid.UUID("5f0c5a52-6d1e-4a52-9a53-0f3d2f1f7a10")
counter = 0


if not IS_LEFT:
    NS = uuid.uuid5(NS, NAME)


def uid():
    global counter
    counter += 1
    return str(uuid.uuid5(NS, str(counter)))


ROOT = uid()
items, lib, placed = [], {}, {}


def n(v):
    return f"{round(v, 4):g}"


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def load_symbol(lib_name, name):
    text = (SYMBOLS / f"{lib_name}.kicad_sym").read_text(encoding="utf-8")
    m = re.search(r'^\t\(symbol "' + re.escape(name) + r'"\n.*?^\t\)$', text, re.S | re.M)
    assert m and "(extends" not in m[0], name
    lib[f"{lib_name}:{name}"] = m[0].replace(f'(symbol "{name}"', f'(symbol "{lib_name}:{name}"', 1)


def mcu_symbol(prefix=""):
    """RP2040-Zeroの記号。端子番号は左辺上→下、下辺左→右、右辺下→上で1..23"""
    font = "(effects (font (size 1.27 1.27)))"
    pins = []
    for i, p in enumerate(MCU_LEFT):
        pins.append((p, i + 1, -15.24, 10.16 - 2.54 * i, 0))
    for i, p in enumerate(MCU_BOTTOM):
        pins.append((p, 10 + i, -5.08 + 2.54 * i, -20.32, 90))
    for i, p in enumerate(MCU_RIGHT):
        pins.append((p, 23 - i, 15.24, 10.16 - 2.54 * i, 180))
    kind = {"5V": "power_out", "3V3": "power_out", "GND": "power_in"}
    body = "".join(
        f'(pin {kind.get(p, "bidirectional")} line (at {n(x)} {n(y)} {a}) (length 2.54) '
        f'(name {q(p)} {font}) (number "{k}" {font}))\n' for p, k, x, y, a in pins)
    mcu_symbol.pins = {p: (x, y, a) for p, k, x, y, a in pins}
    return (f'(symbol "{prefix}RP2040-Zero" (pin_names (offset 1.016)) (exclude_from_sim no) '
            f'(in_bom yes) (on_board yes)\n'
            f'(property "Reference" "U" (at 0 15.24 0) {font})\n'
            f'(property "Value" "RP2040-Zero" (at 0 0 0) {font})\n'
            f'(property "Footprint" "" (at 0 0 0) (hide yes) {font})\n'
            f'(property "Datasheet" "https://www.waveshare.com/wiki/RP2040-Zero" (at 0 0 0) (hide yes) {font})\n'
            f'(symbol "RP2040-Zero_0_1" (rectangle (start -12.7 12.7) (end 12.7 -17.78) '
            f'(stroke (width 0.254) (type default)) (fill (type background))))\n'
            f'(symbol "RP2040-Zero_1_1" {body}))')


def place(lib_id, ref, value, x, y, rot=0, footprint="", ref_at=None, val_at=None, hide_ref=False, hide_val=False):
    u = uid()
    rx, ry = ref_at or (x, y - 3.81)
    vx, vy = val_at or (x, y + 3.81)
    pins = re.findall(r'\(number "([^"]+)"', lib[lib_id])

    def prop(k, v, px, py, hide):
        # 回転した記号でも文字は水平に表示する
        ang = 90 if rot in (90, 270) else 0
        return (f'(property {q(k)} {q(v)} (at {n(px)} {n(py)} {ang}) {"(hide yes) " if hide else ""}'
                f'(effects (font (size 1.27 1.27))))')

    items.append(
        f'(symbol (lib_id {q(lib_id)}) (at {n(x)} {n(y)} {rot}) (unit 1) (exclude_from_sim no) '
        f'(in_bom yes) (on_board yes) (dnp no) (uuid "{u}")\n'
        + "\n".join([prop("Reference", ref, rx, ry, hide_ref), prop("Value", value, vx, vy, hide_val),
                     prop("Footprint", footprint, x, y, True), prop("Datasheet", "", x, y, True)])
        + "\n" + "".join(f'(pin {q(p)} (uuid "{uid()}"))' for p in pins)
        + f'\n(instances (project "{NAME}" (path "/{ROOT}" (reference {q(ref)}) (unit 1)))))')


def wire(*pts):
    for a, b in zip(pts, pts[1:]):
        items.append(f'(wire (pts (xy {n(a[0])} {n(a[1])}) (xy {n(b[0])} {n(b[1])})) '
                     f'(stroke (width 0) (type default)) (uuid "{uid()}"))')


def junction(x, y):
    items.append(f'(junction (at {n(x)} {n(y)}) (diameter 0) (color 0 0 0 0) (uuid "{uid()}"))')


def label(name, x, y, rot=0):
    just = "right" if rot in (180, 270) else "left"
    items.append(f'(label {q(name)} (at {n(x)} {n(y)} {rot}) '
                 f'(effects (font (size 1.27 1.27)) (justify {just} bottom)) (uuid "{uid()}"))')


def no_connect(x, y):
    items.append(f'(no_connect (at {n(x)} {n(y)}) (uuid "{uid()}"))')


def text(s, x, y, size=2):
    items.append(f'(text {q(s)} (exclude_from_sim no) (at {n(x)} {n(y)} 0) '
                 f'(effects (font (size {size} {size})) (justify left bottom)) (uuid "{uid()}"))')


def power(name, x, y, rot=0):
    power.count = getattr(power, "count", 0) + 1
    dy = {"GND": 3.81, "+5V": -3.81}.get(name, -3.81)
    place(f"power:{name}", f"#PWR{power.count:02d}", name, x, y, rot, val_at=(x, y + dy), hide_ref=True)


def build(keys):
    for l, s in [("Switch", "SW_Push"), ("Device", "D"), ("Device", "D_Schottky"), ("Device", "R"),
                 ("Connector", "USB_C_Receptacle_USB2.0_16P"), ("power", "GND"), ("power", "+5V"), ("power", "PWR_FLAG")]:
        load_symbol(l, s)
    lib["split_kbd:RP2040-Zero"] = mcu_symbol("split_kbd:")

    expected = {}
    # ---- キーマトリクス ----
    X0, Y0, PX, PY = 38.1, 50.8, 27.94, 25.4
    text(f"キーマトリクス: 行 → スイッチ → ダイオード → 列 (QMK: ROW2COL)  D1〜D{len(keys)}はすべて1N4148W", 25.4, 33.02, 2.5)
    by_row = {}
    for k in keys:
        by_row.setdefault(k["y"], []).append(k)
    col_last = {}
    idx = 0
    for r, ks in sorted(by_row.items()):
        y = Y0 + r * PY
        taps = []
        for c, k in enumerate(sorted(ks, key=lambda k: k["x"])):
            idx += 1
            xl = X0 + c * PX
            xp, xcol = xl + 10.16, xl + 17.78
            ys = y + 5.08
            wire((xl, y), (xl, ys))
            place("Switch:SW_Push", f"SW{idx}", k["label"], xl + 5.08, ys, 0,
                  "split_kbd:" + ("MX_Hotswap_ISOEnter_Stab" if k["h"] == 2 else
                                  "MX_Hotswap_2u_Stab" if k["w"] == 2 else "MX_Hotswap_1u"),
                  ref_at=(xl + 5.08, ys - 3.048), val_at=(xl + 5.08, ys + 2.54))
            place("Device:D", f"D{idx}", "1N4148W", xp, ys + 3.81, 90, "Diode_SMD:D_SOD-123",
                  ref_at=(xp + 4.318, ys + 3.81), hide_val=True)
            wire((xp, ys + 7.62), (xcol, ys + 7.62))
            taps.append(xl)
            col_last.setdefault(c, []).append(ys + 7.62)
            expected[f"ROW{r}"] = expected.get(f"ROW{r}", set()) | {(f"SW{idx}", "1")}
            expected[f"COL{c}"] = expected.get(f"COL{c}", set()) | {(f"D{idx}", "1")}
            expected[f"key{idx}"] = {(f"SW{idx}", "2"), (f"D{idx}", "2")}
        pts = [X0 - 10.16] + taps
        wire(*[(x, y) for x in pts])
        for x in taps[:-1]:
            junction(x, y)
        label(f"ROW{r}", X0 - 10.16, y)
    for c, ys in col_last.items():
        x = X0 + c * PX + 17.78
        wire((x, Y0 - 7.62), *[(x, v) for v in ys])
        for v in ys[:-1]:
            junction(x, v)
        label(f"COL{c}", x, Y0 - 7.62, 90)

    # ---- マイコン ----
    MX, MY = 320.04, 83.82
    text("マイコンボード (USB-CでPCへ)" if IS_LEFT else "マイコンボード (USBは書き込み時のみ使用)", MX - 20.32, 33.02, 2.5)
    place("split_kbd:RP2040-Zero", "U1", "RP2040-Zero", MX, MY, 0, "split_kbd:RP2040-Zero",
          ref_at=(MX, MY - 17.78), val_at=(MX, MY - 15.24))
    nets = {p: f"ROW{i}" for i, p in enumerate(ROW_PINS)}
    nets |= {p: f"COL{i}" for i, p in enumerate(COL_PINS)}
    nets |= {TX: "TX", RX: "RX"}
    assert len(nets) == len(ROW_PINS) + len(COL_PINS) + 2, "ピンの重複"
    number = {m[0]: m[1] for m in re.findall(r'\(name "([^"]+)".*?\(number "(\d+)"', lib["split_kbd:RP2040-Zero"])}
    for p, (px, py, a) in mcu_symbol.pins.items():
        x, y = MX + px, MY - py
        if p == "GND":
            wire((x, y), (x - 15.24, y))
            power("GND", x - 15.24, y)
            expected["GND"] = {("U1", number[p])}
        elif p == "5V":
            wire((x, y), (x - 7.62, y), (x - 7.62, y - 5.08))
            power("+5V", x - 7.62, y - 5.08)
            expected["+5V"] = {("U1", number[p])}
        elif p in nets:
            dx, dy, rot = {0: (-7.62, 0, 0), 180: (7.62, 0, 180), 90: (0, 10.16, 90)}[a]
            wire((x, y), (x + dx, y + dy))
            label(nets[p], x + dx, y + dy, rot)
            expected[nets[p]] = expected.get(nets[p], set()) | {("U1", number[p])}
        else:
            no_connect(x, y)

    # ---- 左右接続 ----
    # USB Type-Cの形だがUSBではない。CCは未接続なので、充電器やPCの口につないでも電源要求をしない。
    # C-CケーブルはD+同士・D-同士をつなぐ。左の送信(D+)が右の受信になるよう、右側で入れ替える
    JX, JY = 292.1, 172.72
    text(f"{'右' if IS_LEFT else '左'}手側への接続 (Type-C / 独自信号。PCに挿さない)", JX - 12.7, JY - 25.4, 2.5)
    place("Connector:USB_C_Receptacle_USB2.0_16P", "J1", "TYPE-C-31-M-12", JX, JY, 0,
          "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", ref_at=(JX, JY - 20.32), val_at=(JX, JY - 17.78))
    jx = JX + 15.24
    for dy in (-10.16, -7.62, 12.7, 15.24):
        no_connect(jx, JY + dy)
    wire((JX, JY + 22.86), (JX, JY + 25.4), (JX, JY + 27.94))
    wire((JX - 7.62, JY + 22.86), (JX - 7.62, JY + 25.4), (JX, JY + 25.4))
    junction(JX, JY + 25.4)
    power("GND", JX, JY + 27.94)
    expected["GND"] |= {("J1", k) for k in ("A1", "A12", "B1", "B12", "SH")}
    minus, plus = ("RX", "TX") if IS_LEFT else ("TX", "RX")
    for ref, pins, net, ya, yb, y in (("R1", ("A7", "B7"), minus, JY - 2.54, JY, JY - 2.54),
                                      ("R2", ("A6", "B6"), plus, JY + 2.54, JY + 5.08, JY + 5.08)):
        xj, xr = jx + 2.54, jx + 17.78
        other = yb if y == ya else ya
        wire((jx, y), (xj, y), (xr - 3.81, y))
        wire((jx, other), (xj, other), (xj, y))
        junction(xj, y)
        place("Device:R", ref, "100", xr, y, 90, "Resistor_SMD:R_0805_2012Metric",
              ref_at=(xr, y - 2.032), val_at=(xr, y + 2.286))
        wire((xr + 3.81, y), (jx + 40.64, y))
        label(net, jx + 40.64, y, 180)
        expected[net] |= {(ref, "2")}
        expected["link_" + net] = {("J1", k) for k in pins} | {(ref, "1")}
    yt, vbus = JY - 15.24, {("J1", k) for k in ("A4", "A9", "B4", "B9")}
    if IS_LEFT:  # 左から右へ給電。右のUSBから左へは逆流させない
        xd = jx + 17.78
        wire((jx, yt), (xd - 3.81, yt))
        place("Device:D_Schottky", f"D{idx + 1}", "B5819W", xd, yt, 0, "Diode_SMD:D_SOD-123",
              ref_at=(xd, yt - 2.54), val_at=(xd, yt + 2.794))
        wire((xd + 3.81, yt), (jx + 40.64, yt), (jx + 40.64, yt - 2.54))
        power("+5V", jx + 40.64, yt - 2.54)
        expected["+5V"] |= {(f"D{idx + 1}", "2")}
        expected["link_5V"] = vbus | {(f"D{idx + 1}", "1")}
    else:  # 左からもらった5Vで動く (逆流防止は左側のダイオード)
        wire((jx, yt), (jx + 40.64, yt), (jx + 40.64, yt - 2.54))
        power("+5V", jx + 40.64, yt - 2.54)
        expected["+5V"] |= vbus

    # GNDはUSB経由で供給される、とERCに伝える印
    fx, fy = 297.18, 220.98
    wire((fx, fy), (fx, fy + 5.08))
    place("power:PWR_FLAG", "#FLG01", "PWR_FLAG", fx, fy, val_at=(fx, fy - 3.81), hide_ref=True)
    power("GND", fx, fy + 5.08)
    return expected


def check(expected):
    sch = DIR / f"{NAME}.kicad_sch"
    out = DIR
    net, erc = out / "net.xml", out / "erc.json"
    run = lambda *a: subprocess.run([str(CLI), *map(str, a)], check=True, capture_output=True, text=True, encoding="utf-8")
    run("sch", "export", "netlist", "--format", "kicadxml", "-o", net, sch)
    run("sch", "erc", "--format", "json", "--severity-all", "-o", erc, sch)
    run("sch", "export", "pdf", "-o", HERE / f"{NAME}_schematic.pdf", sch)
    actual = {frozenset((x.get("ref"), x.get("pin")) for x in e) for e in ET.parse(net).iter("net")}
    actual = {a for a in actual if len(a) > 1}
    want = {frozenset(v) for v in expected.values()}
    print("ネット数 想定/実際:", len(want), len(actual))
    for a in want - actual:
        print("  不足:", sorted(a))
    for a in actual - want:
        print("  余分:", sorted(a))
    bad = [v for s in json.loads(erc.read_text(encoding="utf-8"))["sheets"] for v in s["violations"]]
    print("ERC:", len(bad), "件")
    for v in bad[:15]:
        print(" ", v["severity"], v["type"], v["description"], [i["description"] for i in v["items"]][:2])
    net.unlink()
    erc.unlink()
    return want == actual and not bad


def main():
    keys = json.loads((HERE.parent / "mechanical/layout.json").read_text(encoding="utf-8"))[NAME]
    side_ja = "左" if IS_LEFT else "右"
    expected = build(keys)
    DIR.mkdir(exist_ok=True)
    (DIR / "split_kbd.kicad_sym").write_text(
        '(kicad_symbol_lib (version 20251024) (generator "make_schematic")\n' + mcu_symbol() + "\n)\n", encoding="utf-8")
    (DIR / "sym-lib-table").write_text(
        '(sym_lib_table (version 7)\n(lib (name "split_kbd")(type "KiCad")'
        '(uri "${KIPRJMOD}/split_kbd.kicad_sym")(options "")(descr ""))\n)\n', encoding="utf-8")
    pro = DIR / f"{NAME}.kicad_pro"
    if not pro.exists():
        pro.write_text(json.dumps({"meta": {"filename": pro.name, "version": 3}}, indent=2), encoding="utf-8")
    (DIR / f"{NAME}.kicad_sch").write_text(
        f'(kicad_sch (version 20250610) (generator "make_schematic") (uuid "{ROOT}") (paper "A3")\n'
        f'(title_block (title "分割キーボード {side_ja}手側") (rev "0.1"))\n'
        f'(lib_symbols\n' + "\n".join(lib.values()) + "\n)\n" + "\n".join(items)
        + '\n(sheet_instances (path "/" (page "1")))\n)\n', encoding="utf-8")
    sys.exit(0 if check(expected) else 1)


if __name__ == "__main__":
    main()
