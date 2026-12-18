"""Two demo figures in BUDAK_2pt, built headless: a two-mesh LC circuit
(after the book's Fig. 4-33a) and a common-emitter amplifier using the new
transistor parts."""
import sys
from pathlib import Path
from diagrammer.headless import Diagram
OUT = Path(sys.argv[1])
K = "BUDAK_2pt/"

def mesh():
    # Spaced as the book's Fig. 4-33(a): a mesh is about four source
    # diameters wide and three to four high.
    d = Diagram(); d.set_mode("circuits", "textbook")
    src = d.add(K+"sources/VSRC", (0, 60), id="v")
    l1 = d.add(K+"passive/IND", (70, 0), rotation=270, id="L1")
    cap = d.add(K+"passive/CAP", (140, 60), id="C")
    l2 = d.add(K+"passive/IND", (210, 0), rotation=270, id="L2")
    tl = d.node((0, 0)); t = d.node((140, 0)); tr = d.node((280, 0))
    bl = d.node((0, 120)); b = d.node((140, 120)); br = d.node((280, 120))
    for a, ap, z, zp in [(src, "top", tl, "node"), (tl, "node", l1, "top"),
                         (l1, "bottom", t, "node"), (t, "node", l2, "top"),
                         (l2, "bottom", tr, "node"), (tr, "node", br, "node"),
                         (t, "node", cap, "top"), (cap, "bottom", b, "node"),
                         (src, "bottom", bl, "node"), (bl, "node", b, "node"),
                         (b, "node", br, "node")]:
        d.connect(a, ap, z, zp)
    d.label(src, "name", "$v$")
    d.label(l1, "name", "$L_1$"); d.label(l2, "name", "$L_2$"); d.label(cap, "name", "$C$")
    d.add(K+"annotations/LOOP_CW", (70, 62), id="i1"); d.label("i1", "name", "$i_1$")
    d.add(K+"annotations/LOOP_CW", (210, 62), id="i2"); d.label("i2", "name", "$i_2$")
    return d

def amp():
    d = Diagram(); d.set_mode("circuits", "textbook")
    q = d.add(K+"transistors/NPN", (200, 160), anchor="base", id="Q")
    rc = d.add(K+"passive/RES", (230, 40), id="RC")
    re = d.add(K+"passive/RES", (230, 280), id="RE")
    r1 = d.add(K+"passive/RES", (120, 40), id="R1")
    r2 = d.add(K+"passive/RES", (120, 280), id="R2")
    cin = d.add(K+"passive/CAP", (60, 160), rotation=270, id="Cin")
    vs = d.add(K+"sources/VSRC", (20, 240), id="vs")
    out = d.add(K+"terminals/TERMINAL", (310, 100), rotation=180, id="out")
    top = d.node((120, -20)); topr = d.node((230, -20))
    bot = d.node((120, 340)); botr = d.node((230, 340)); botl = d.node((20, 340))
    bn = d.node((120, 160)); cn = d.node((230, 100))
    for a, ap, z, zp in [(r1, "top", top, "node"), (top, "node", topr, "node"),
                         (topr, "node", rc, "top"), (rc, "bottom", cn, "node"),
                         (cn, "node", q, "collector"), (cn, "node", out, "right"),
                         (r1, "bottom", bn, "node"), (bn, "node", r2, "top"),
                         (bn, "node", q, "base"), (q, "emitter", re, "top"),
                         (r2, "bottom", bot, "node"), (re, "bottom", botr, "node"),
                         (bot, "node", botr, "node"), (botl, "node", bot, "node"),
                         (vs, "bottom", botl, "node"), (vs, "top", cin, "top"),
                         (cin, "bottom", bn, "node")]:
        d.connect(a, ap, z, zp)
    for cid, t in (("RC", "$R_C$"), ("RE", "$R_E$"), ("R1", "$R_1$"),
                   ("R2", "$R_2$"), ("vs", "$v_s$"), ("Q", "$Q_1$"),
                   ("out", "$v_o$")):
        d.label(cid, "name", t)
    return d

def lamps():
    d = Diagram(); d.set_mode("circuits", "textbook")
    src = d.add(K+"sources/ISRC", (0, 120), id="I")
    t1 = d.add(K+"terminals/TERMINAL", (40, 40), id="t1", rotation=180)
    t2 = d.add(K+"terminals/TERMINAL", (40, 200), id="t2", rotation=180)
    la = d.add(K+"loads/LAMP", (110, 40), anchor="bottom1", id="la")
    lb = d.add(K+"loads/LAMP", (210, 40), anchor="bottom1", id="lb")
    lc = d.add(K+"loads/LAMP", (300, 110), anchor="bottom1", rotation=90, id="lc")
    ld = d.add(K+"loads/LAMP", (220, 200), anchor="bottom1", rotation=180, id="ld")
    le = d.add(K+"loads/LAMP", (120, 200), anchor="bottom1", rotation=180, id="le")
    n1 = d.node((0, 40)); n2 = d.node((0, 200))
    n3 = d.node((300, 40)); n4 = d.node((300, 200))
    chain = [(src, "top", n1, "node"), (n1, "node", t1, "right"),
             (t1, "right", la, "bottom1"), (la, "bottom2", lb, "bottom1"),
             (lb, "bottom2", n3, "node"), (n3, "node", lc, "bottom1"),
             (lc, "bottom2", n4, "node"), (n4, "node", ld, "bottom1"),
             (ld, "bottom2", le, "bottom1"), (le, "bottom2", t2, "right"),
             (t2, "right", n2, "node"), (n2, "node", src, "bottom")]
    for a, ap, z, zp in chain:
        d.connect(a, ap, z, zp)
    d.label(src, "name", "$v$"); d.label(src, "value", "10 A")
    return d


for name, fn in (("mesh", mesh), ("amp", amp), ("lamps", lamps)):
    d = fn()
    (OUT / f"{name}.png").write_bytes(d.render_png(dpi=220))
    d.save(OUT / f"{name}.dgm")
    print(name, d.warnings())
