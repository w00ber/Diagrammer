"""Crop a photo and enlarge it with a labelled pixel grid, for measuring.

    python zoom.py PHOTO x0 y0 x1 y1 OUT.png [ZOOM]

Red lines every 5 px in x (labelled every 10), blue in y.
"""
import sys
from PIL import Image, ImageDraw, ImageFont
f, x0, y0, x1, y1, out = sys.argv[1], *map(int, sys.argv[2:6]), sys.argv[6]
Z = int(sys.argv[7]) if len(sys.argv) > 7 else 8
im = Image.open(f).convert('RGB').crop((x0, y0, x1, y1))
im = im.resize((im.width * Z, im.height * Z), Image.NEAREST)
d = ImageDraw.Draw(im)
try:
    font = ImageFont.truetype('DejaVuSans.ttf', 11)
except OSError:
    font = ImageFont.load_default()
for x in range(x0 - x0 % 5, x1, 5):
    X = (x - x0) * Z
    if X < 0: continue
    d.line([(X, 0), (X, im.height)], fill=(255, 0, 0) if x % 10 == 0 else (255, 170, 170), width=1)
    if x % 10 == 0: d.text((X + 2, 2), str(x), fill=(200, 0, 0), font=font)
for y in range(y0 - y0 % 5, y1, 5):
    Y = (y - y0) * Z
    if Y < 0: continue
    d.line([(0, Y), (im.width, Y)], fill=(0, 0, 255) if y % 10 == 0 else (170, 170, 255), width=1)
    if y % 10 == 0: d.text((2, Y + 2), str(y), fill=(0, 0, 200), font=font)
im.save(out)
