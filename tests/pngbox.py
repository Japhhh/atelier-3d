"""Find where the object sits in a plain PNG render (8-bit RGB/RGBA, not interlaced), in plain
Python: the box of pixels that differ from their row's right-hand edge (Sculta's renders have a
vertical gradient), ignoring the view label in the top-left corner. Tests use it to give a
rendered "photo" an image_box."""
import struct
import zlib
from pathlib import Path


def _rows(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos, idat, ihdr = 8, b"", None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + n
    w, h, depth, ctype, _, _, interlace = ihdr
    assert depth == 8 and ctype in (2, 6) and not interlace, "only 8-bit RGB/RGBA PNGs"
    bpp = 3 if ctype == 2 else 4
    raw, stride, prev, out = zlib.decompress(idat), w * bpp, bytearray(w * bpp), []
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out.append(bytes(line))
        prev = line
    return w, h, bpp, out


def object_box(path, tol=24, label=(0.06, 0.04)):
    w, h, bpp, rows = _rows(Path(path).read_bytes())
    x0, y0, x1, y1 = w, h, -1, -1
    for y, row in enumerate(rows):
        bg = row[(w - 1) * bpp:(w - 1) * bpp + 3]
        for x in range(w):
            if x < label[0] * w and y < label[1] * h:
                continue
            px = row[x * bpp:x * bpp + 3]
            if max(abs(px[i] - bg[i]) for i in range(3)) > tol:
                x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
    return {"left": round(x0 / w, 3), "top": round(y0 / h, 3), "right": round((x1 + 1) / w, 3),
            "bottom": round((y1 + 1) / h, 3)}
