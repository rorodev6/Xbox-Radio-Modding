"""Convert a PNG to a 256x256 BC7 (mode 6) DDS for logo slots stored as BC7_UNORM.

Pillow writes BC1 but not BC7. This plain-Python encoder uses BC7 mode 6 only
(one subset, RGBA endpoints with p-bits, 4-bit indices): good enough for logos.
Some station logos on the measured build are BC7 (Stockyard FM and Vice City FM).

usage: logo_bc7.py my-logo.png logo.dds
"""
import struct
import sys

from PIL import Image, ImageOps

W6 = [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64]


def pack(e0, e1, p0, p1, idx):
    """e0, e1: 4 seven-bit values (RGBA); p0, p1: bits; idx: 16 four-bit values -> 16 bytes."""
    v, pos = 1 << 6, 7
    for c in range(4):
        v |= e0[c] << pos
        pos += 7
        v |= e1[c] << pos
        pos += 7
    v |= p0 << pos
    v |= p1 << (pos + 1)
    pos += 2
    v |= idx[0] << pos
    pos += 3
    for i in range(1, 16):
        v |= idx[i] << pos
        pos += 4
    assert pos == 128 and idx[0] < 8
    return v.to_bytes(16, "little")


def quant(c):
    """8-bit RGBA endpoint -> (7-bit values, p-bit) with the smaller error."""
    best = None
    for p in (0, 1):
        q = [min(127, max(0, round((x - p) / 2))) for x in c]
        err = sum((((a << 1) | p) - x) ** 2 for a, x in zip(q, c))
        if best is None or err < best[2]:
            best = (q, p, err)
    return best[0], best[1]


def encode_block(px):
    n = 16
    mean = [sum(p[c] for p in px) / n for c in range(4)]
    d = [[p[c] - mean[c] for c in range(4)] for p in px]
    # principal axis by power iteration on the covariance
    cov = [[sum(r[i] * r[j] for r in d) for j in range(4)] for i in range(4)]
    axis = [1.0, 1.0, 1.0, 0.5]
    for _ in range(12):
        nxt = [sum(cov[i][j] * axis[j] for j in range(4)) for i in range(4)]
        norm = sum(x * x for x in nxt) ** 0.5
        if norm < 1e-9:
            break
        axis = [x / norm for x in nxt]
    t = [sum(r[c] * axis[c] for c in range(4)) for r in d]
    lo = [min(255, max(0, mean[c] + axis[c] * min(t))) for c in range(4)]
    hi = [min(255, max(0, mean[c] + axis[c] * max(t))) for c in range(4)]
    q0, p0 = quant(lo)
    q1, p1 = quant(hi)
    c0 = [(a << 1) | p0 for a in q0]
    c1 = [(a << 1) | p1 for a in q1]
    pal = [[((64 - w) * a + w * b + 32) >> 6 for a, b in zip(c0, c1)] for w in W6]
    idx = [min(range(16), key=lambda k: sum((p[c] - pal[k][c]) ** 2 for c in range(4))) for p in px]
    if idx[0] >= 8:  # anchor index must have its top bit clear
        q0, q1, p0, p1 = q1, q0, p1, p0
        idx = [15 - i for i in idx]
    return pack(q0, q1, p0, p1, idx)


def encode(img):
    im = img.convert("RGBA")
    assert im.size == (256, 256)
    a = im.load()
    out = bytearray()
    for by in range(64):
        for bx in range(64):
            px = [a[bx * 4 + x, by * 4 + y] for y in range(4) for x in range(4)]
            out += encode_block(px)
    return bytes(out)


def dds(blocks):
    """DX10 DDS header for a 256x256 BC7_UNORM texture with one mip."""
    head = struct.pack("<4sIIIIIII44x", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, 256, 256, len(blocks), 0, 1)
    pf = struct.pack("<II4sIIIII", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
    caps = struct.pack("<IIII4x", 0x1000, 0, 0, 0)
    dx10 = struct.pack("<IIIII", 98, 3, 0, 1, 0)
    return head + pf + caps + dx10 + blocks


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    img = ImageOps.fit(Image.open(sys.argv[1]).convert("RGBA"), (256, 256), Image.Resampling.LANCZOS)
    data = dds(encode(img))
    assert len(data) == 148 + 65536
    open(sys.argv[2], "wb").write(data)
