#!/usr/bin/env python3
"""Draws agents_manager/static/grain.png: the fine, still grain that lies on every glass panel.

A small square of white specks, almost transparent, that tiles without a seam. It is a picture and not an SVG
filter so that a browser decodes it once and then only copies it; and it is a file because the page's security
policy allows no inline pictures. The numbers are fixed, so running this again writes the same bytes."""
import os, random, struct, zlib

SIZE, LEVELS, PEAK = 128, 16, 0.06        # pixels a side; steps of transparency; the most opaque a speck gets
rng = random.Random(20261210)
# One independent value per pixel: the finest grain there is. (Any tile of it repeats without a seam.)
rows = b"".join(b"\0" + bytes(rng.randrange(LEVELS) for _ in range(SIZE)) for _ in range(SIZE))

def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

png = (b"\x89PNG\r\n\x1a\n"
       + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 3, 0, 0, 0))            # 8 bits, a palette
       + chunk(b"PLTE", b"\xff\xff\xff" * LEVELS)                                      # every entry is white...
       + chunk(b"tRNS", bytes(round(255 * PEAK * i / (LEVELS - 1)) for i in range(LEVELS)))   # ...and differs only in how see-through
       + chunk(b"IDAT", zlib.compress(rows, 9))
       + chunk(b"IEND", b""))
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents_manager", "static", "grain.png")
with open(out, "wb") as f:
    f.write(png)
print(out, len(png), "bytes")
