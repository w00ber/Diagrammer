"""Same-scale overlay of our BUDAK_2pt render on the book's Fig. 4-33a.

    python overlay.py PHOTO OUT.png [DPI]

Scale: the book's wire width (px) is 2 units. Ours prints red, the book
blue; where they agree the ink is black. The pixel coordinates below are
for Joe's photo of that page (not in the repository): measure your own
with zoom.py and stroke_width.py. Needs the Textbook folder registered.
Scene units are 1/96 in, so a render at DPI has DPI/96 px per unit."""
import sys, io
import numpy as np
from PIL import Image
from diagrammer.headless import Diagram

BOOK = sys.argv[1]
WIRE_PX = 1.37
S = 2.0 / WIRE_PX                       # pt per book px
TL, TR, BL = np.array([186.0, 490.6]), np.array([391.9, 492.4]), np.array([184.4, 598.9])
W = np.linalg.norm(TR - TL) * S; H = np.linalg.norm(BL - TL) * S
# affine book px -> pt
M = np.column_stack([(TR - TL), (BL - TL)])          # columns: book vectors
def pt(p):
    uv = np.linalg.solve(M, np.array(p, float) - TL)
    return (uv[0] * W, uv[1] * H)

K = "BUDAK_2pt/"
def build(labels=True):
    d = Diagram(); d.set_mode("circuits", "textbook")
    sx, sy = pt((185.5, 542.3)); src = d.add(K+"sources/VSRC", (0, sy), id="v")
    l1x, _ = pt((232.5, 491)); l2x, _ = pt((346.5, 492))
    mx, _ = pt((303.5, 491)); _, cy = pt((303.5, 542.5))
    l1 = d.add(K+"passive/IND", (l1x, 0), rotation=270, id="L1")
    cap = d.add(K+"passive/CAP", (mx, cy), id="C")
    l2 = d.add(K+"passive/IND", (l2x, 0), rotation=270, id="L2")
    tl = d.node((0, 0)); t = d.node((mx, 0)); tr = d.node((W, 0))
    bl = d.node((0, H)); b = d.node((mx, H)); br = d.node((W, H))
    for a, ap, z, zp in [(src, "top", tl, "node"), (tl, "node", l1, "top"),
                         (l1, "bottom", t, "node"), (t, "node", l2, "top"),
                         (l2, "bottom", tr, "node"), (tr, "node", br, "node"),
                         (t, "node", cap, "top"), (cap, "bottom", b, "node"),
                         (src, "bottom", bl, "node"), (bl, "node", b, "node"),
                         (b, "node", br, "node")]:
        d.connect(a, ap, z, zp)
    i1 = pt((241.3, 545.0)); i2 = pt((348.0, 545.5))
    d.add(K+"annotations/LOOP_CW", i1, id="i1"); d.add(K+"annotations/LOOP_CW", i2, id="i2")
    if labels:
        d.label(src, "name", "$v$"); d.label(l1, "name", "$L_1$")
        d.label(l2, "name", "$L_2$"); d.label(cap, "name", "$C$")
        d.label("i1", "name", "$i_1$"); d.label("i2", "name", "$i_2$")
    return d

def frame_px(img):
    a = np.asarray(img.convert('L')).astype(float)
    dark = a < 128
    rows = dark.sum(1); cols = dark.sum(0)
    top = np.argmax(rows > 0.5 * rows.max())
    left = np.argmax(cols > 0.5 * cols.max())
    # take centre of the stroke
    r = np.where(rows > 0.5 * rows.max())[0]; c = np.where(cols > 0.5 * cols.max())[0]
    top = r[r < r[0] + 15].mean(); left = c[c < c[0] + 15].mean()
    return left, top

def main(out, dpi=300, labels=True):
    d = build(labels)
    ours = Image.open(io.BytesIO(d.render_png(dpi=dpi, margin=30))).convert('L')
    k = dpi / 96.0                       # our px per scene unit
    ox, oy = frame_px(ours)
    # map our px -> book px for warping: book = TL + M @ ((x-ox)/k/W, (y-oy)/k/H)
    A = np.array([[M[0,0]/(k*W), M[0,1]/(k*H)], [M[1,0]/(k*W), M[1,1]/(k*H)]])
    off = TL - A @ np.array([ox, oy])
    book = Image.open(BOOK).convert('L')
    warped = book.transform(ours.size, Image.AFFINE,
                            (A[0,0], A[0,1], off[0], A[1,0], A[1,1], off[1]),
                            resample=Image.BICUBIC, fillcolor=255)
    b = np.asarray(warped).astype(float); o = np.asarray(ours).astype(float)
    bg = np.percentile(b, 70); b = np.clip((bg - b) / (bg - 40), 0, 1)   # book ink 0..1
    o = np.clip((255 - o) / 255, 0, 1)                                    # our ink 0..1
    rgb = np.ones(o.shape + (3,))
    # book ink -> blue-black, ours -> red; overlap -> near black
    rgb[..., 0] -= 0.85 * b
    rgb[..., 1] -= 0.75 * b + 0.85 * o
    rgb[..., 2] -= 0.35 * b + 0.85 * o
    rgb[..., 0] -= 0.1 * o * b
    Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8)).save(out)
    Image.fromarray(np.asarray(warped)).save(out.replace('.png', '_book.png'))
    ours.save(out.replace('.png', '_ours.png'))
    print('W,H pt', round(W, 1), round(H, 1), 'frame px', ox, oy)

if __name__ == '__main__':
    main(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 300)
