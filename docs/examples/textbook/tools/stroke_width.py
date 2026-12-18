"""Wire width (px) by integrated darkness, along a straight wire segment.
usage: stroke_width.py file h|v fixed lo hi  (h: horizontal wire near row `fixed`,
sampled at x in [lo, hi]; v: a vertical line near column `fixed`).
A blurred line is wider than its ink, so this adds up darkness across the
stroke (paper = 0, ink = 1) instead of reading its edges."""
import sys
import numpy as np
from PIL import Image
f, orient, fixed, lo, hi = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:6])
a = np.array(Image.open(f).convert('L')).astype(float)
ws = []
for t in range(lo, hi):
    if orient == 'h':
        prof = a[fixed - 6:fixed + 7, t]
    else:
        prof = a[t, fixed - 6:fixed + 7]
    bg = np.median(np.r_[prof[:3], prof[-3:]])
    ink = 30.0
    ws.append(np.clip((bg - prof) / (bg - ink), 0, 1).sum())
ws = np.array(ws)
print(f"width px: median {np.median(ws):.2f}  mean {ws.mean():.2f}  n={len(ws)}")
