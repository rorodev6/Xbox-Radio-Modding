"""Replace strings in a localized text table of data.rpf (e.g. song titles and artists).

Reads the table from your unmodified game folder, using the SixNG index for the
resource position, and writes NEW_FOLDER/data.rpf. Labels are a JSON object of
label hash (hex, as in SixNG `text` output) -> new text.

Rules measured in game (see docs/FORMAT.md, Text):
- The zlib chunks of the resource must stay at their original offsets. Moving a
  later chunk, even by 16 bytes, makes the game drop the whole table. So each
  re-compressed chunk must fit before the next chunk's original start (the last
  one within its original compressed size).
- Strings at even offsets make the string refs compress smaller; the tool falls
  back to packed strings, then to in-place overwrite (shorter or equal text).
"""
import argparse
import json
import shutil
import struct
import sys
import zlib
from pathlib import Path

try:  # libdeflate level 12 packs a little better than zlib level 9
    import deflate
except ImportError:
    deflate = None

STRING_REFS, HASH_MAP, BLOB = 0xA8478889, 0x101, 0x10


def blocks(raw):
    """Block table (header +0x38, count u16 at +0x4C): [(struct hash, offset, size)]."""
    if raw[0x10:0x15] != b"0DRPz":
        raise ValueError("not a 0x7a meta resource")
    t = struct.unpack_from("<Q", raw, 0x38)[0]
    if t >> 28 != 5:
        raise ValueError("unexpected block table pointer: unsupported layout")
    t &= 0x0FFFFFFF
    out = []
    n = struct.unpack_from("<H", raw, 0x4C)[0]
    if t + 16 * n > len(raw):
        raise ValueError("block table outside the data")
    for i in range(n):
        h, size, p = struct.unpack_from("<IIQ", raw, t + 16 * i)
        out.append((h, p & 0x0FFFFFFF, size) if p >> 28 == 5 else (h, None, size))
    return out


def parse(raw):
    """Return (refs offset, string refs [(block number, offset)], strings, label -> index, blocks).

    A text table has a string-ref block (16 bytes per string, u64 at +8 is
    offset << 20 | block number counted from 1), a hash map block and one or
    more string blob blocks (NUL-terminated UTF-8, pages of at most 1 MiB)."""
    bl = blocks(raw)
    find = [b for b in bl if b[0] in (STRING_REFS, HASH_MAP)]
    refs = [b for b in bl if b[0] == STRING_REFS]
    hmap = [b for b in bl if b[0] == HASH_MAP]
    if len(refs) != 1 or len(hmap) != 1 or not any(b[0] == BLOB for b in bl) or not all(b[1] is not None for b in find):
        raise ValueError("not a text table (needs string refs, hash map and string blob blocks)")
    _, roff, rsize = refs[0]
    count = rsize // 16
    sref, strs = [], []
    for i in range(count):
        v = struct.unpack_from("<Q", raw, roff + 16 * i + 8)[0]
        blk, at = v & 0xFFFFF, v >> 20
        if not 1 <= blk <= len(bl) or bl[blk - 1][0] != BLOB or bl[blk - 1][1] is None:
            raise ValueError(f"string {i}: block {blk} is not a string blob")
        start = bl[blk - 1][1]
        end = raw.index(b"\0", start + at)
        sref.append((blk, at))
        strs.append(bytes(raw[start + at:end]))
    _, moff, msize = hmap[0]
    labels = {}
    for o in range(moff, moff + msize, 16):
        h, zero, v = struct.unpack_from("<IIQ", raw, o)
        if h and not zero and v & 0xFFFFFF == 1 and (v >> 24) < count:
            labels[h] = v >> 24
    if count and not labels:
        raise ValueError("hash map has no entries")
    return roff, sref, strs, labels, bl


def in_place(raw, sref, new, bl, old, keep_tail=True):
    """Every changed string no longer than before: overwrite it at its offset and end it
    with a NUL; the old bytes after that NUL stay. Only those bytes change, so a table
    stored in one tightly packed chunk still compresses to about the same size."""
    if any(len(n) > len(o) for n, o in zip(new, old)):
        return None
    out = bytearray(raw)
    for i, (n, o) in enumerate(zip(new, old)):
        if n != o:
            blk, at = sref[i]
            start = bl[blk - 1][1] + at
            if keep_tail:  # old bytes after the new NUL stay: about the same compression
                out[start:start + len(n) + 1] = n + bytes(1)
            else:
                out[start:start + len(o)] = n + bytes(len(o) - len(n))
    return out


def relayout(raw, sref, new, bl, roff, aligns=(2, 1), old=None):
    """Write the strings back. Each string stays in its blob and order when it fits; a
    blob that overflows (pages are often full) moves its last strings to the blob with
    the most free space (a string ref names its blob, so this is allowed). Strings go
    at even offsets when there is room (smaller entry table after compression), else
    packed. Blob sizes in the block table are left unchanged (as in the in-game test)."""
    blobs = sorted({b for b, _ in sref})
    member = {k: sorted((i for i in range(len(sref)) if sref[i][0] == k), key=lambda i: sref[i][1]) for k in blobs}
    cap = {k: bl[k - 1][2] for k in blobs}

    def need(ids, align):
        n = 0
        for i in ids:
            n += (-n) % align + len(new[i]) + 1
        return n

    for align in aligns:
        groups = {k: list(v) for k, v in member.items()}
        moved = []
        for k in blobs:
            while groups[k] and need(groups[k], align) > cap[k]:
                moved.append(groups[k].pop())
        for i in reversed(moved):
            k = max(blobs, key=lambda k: cap[k] - need(groups[k], align))
            groups[k].append(i)
        if all(need(groups[k], align) <= cap[k] for k in blobs):
            break
    else:
        raise ValueError(f"new strings need more space than the table's string blobs have: use shorter text")
    out = bytearray(raw)
    nref = list(sref)
    for k in blobs:
        _, start, size = bl[k - 1]
        if old is not None and groups[k] == member[k] and all(new[i] == old[i] for i in groups[k]):
            continue  # untouched blob: keep its bytes and offsets
        pool = bytearray()
        for i in groups[k]:
            pool += bytes((-len(pool)) % align)
            nref[i] = (k, len(pool))
            pool += new[i] + bytes(1)
        out[start:start + size] = bytes(pool) + bytes(size - len(pool))
    for i, (k, at) in enumerate(nref):
        struct.pack_into("<Q", out, roff + 16 * i + 8, (at << 20) | k)
    return out


def best(data):
    out = zlib.compress(data, 9)
    if deflate:
        for level in (12, 11, 10):
            enc = deflate.zlib_compress(data, level)
            if len(enc) < len(out):
                out = enc
    return out


def read_table(f, streams):
    """Decompress a resource; returns (raw bytes, original compressed chunks)."""
    original, raw = [], b""
    for off, csize, usize in streams:
        f.seek(off)
        original.append(f.read(csize))
        d = zlib.decompressobj()
        piece = d.decompress(original[-1])
        if not d.eof or len(piece) != usize:
            raise ValueError("SixNG index does not match this data.rpf: rebuild the index from this build")
        raw += piece
    return bytearray(raw), original


def fit(raw, original, streams, roff, sref, strs, bl, new):
    """Try every layout; returns (table bytes, compressed region) or (None, reason)."""
    why = "new strings need more space than the table's string blobs have"
    for aligns in ("tail", "nul", (2, 1), (1,)):  # in place (no string longer), even offsets, packed
        try:
            out = (in_place(raw, sref, new, bl, strs, aligns == "tail") if isinstance(aligns, str)
                   else relayout(raw, sref, new, bl, roff, aligns, strs))
        except ValueError as error:
            why = str(error)
            continue
        if out is None:
            continue
        if parse(out)[2] != new:
            if isinstance(aligns, str):  # another string shares these bytes: rewrite the blob instead
                continue
            raise ValueError("internal check failed")
        region, pos, fits, sizes = bytearray(), 0, True, []
        for k, (off, csize, usize) in enumerate(streams):
            piece = bytes(out[pos:pos + usize])
            enc = original[k] if piece == raw[pos:pos + usize] else best(piece)  # unchanged: keep the game's bytes
            pos += usize
            limit = (streams[k + 1][0] - off) if k + 1 < len(streams) else csize
            sizes.append(f"chunk {k}: {len(enc)} of {limit} bytes")
            fits &= len(enc) <= limit
            rel = off - streams[0][0]
            region[len(region):rel] = bytes(rel - len(region))
            region[rel:rel + limit] = enc[:limit] + bytes(max(0, limit - len(enc)))
        if fits:
            return out, region
        why = "a chunk does not fit (" + "; ".join(sizes) + ")"
    return None, why


def cut(text, floor):
    """Shorter text, cut at a word boundary, not below floor bytes; None if impossible."""
    b = text.encode("utf-8")
    target = max(floor, len(b) - max(2, len(b) // 10))
    if target >= len(b):
        return None
    t = b[:target].decode("utf-8", "ignore")
    t = t[:t.rfind(" ")] if " " in t[len(t) // 2:] else t
    t = t.rstrip(" -,(&")
    return t if floor <= len(t.encode("utf-8")) < len(b) else None


def prepare_table(f, streams, labels, shorten):
    raw, original = read_table(f, streams)
    roff, sref, strs, where, bl = parse(raw)
    new, wanted, missing = list(strs), {}, []
    for h, text in labels.items():
        i = where.get(int(h, 16))
        if i is None:
            missing.append(h)
            continue
        if "\0" in text:
            raise ValueError(f"label {h}: NUL in text")
        new[i] = text.encode("utf-8")
        wanted[i] = text
    if missing:
        print(f"  warning: {len(missing)} labels are not in this table: {', '.join(missing[:8])}", file=sys.stderr)
    cuts = {}
    while True:
        out, region = fit(raw, original, streams, roff, sref, strs, bl, new)
        if out is not None:
            break
        if not shorten:
            raise ValueError(region + ": use shorter text or --shorten"
                             + ("" if deflate else " (pip install deflate packs like the game)"))
        # shorten the longest new string that can still lose a word (keep >= 70 %, >= 6 bytes)
        options = [(len(new[i]), i) for i in wanted
                   if cut(new[i].decode("utf-8"), max(6, int(len(wanted[i].encode("utf-8")) * 0.7)))]
        if not options:
            raise ValueError(region + ": even with --shorten; use shorter text")
        i = max(options)[1]
        new[i] = cut(new[i].decode("utf-8"), max(6, int(len(wanted[i].encode("utf-8")) * 0.7))).encode("utf-8")
        cuts[i] = new[i].decode("utf-8")
    for i, t in cuts.items():
        print(f"  shortened: {wanted[i]!r} -> {t!r}")
    return out, region, sum(a != b for a, b in zip(new, strs))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", type=Path, required=True, help="Your unmodified game folder (contains data.rpf)")
    ap.add_argument("--work", type=Path, required=True, help="SixNG work folder with index/data.json")
    ap.add_argument("--resource", action="append", default=[],
                    help="Text table id, e.g. 1c1c010 (repeat for language copies); not needed when --labels has 'tables'")
    ap.add_argument("--labels", type=Path, required=True,
                    help="JSON: label hash (hex) -> new text, or {\"tables\": {table id: {hash: text}}} from song_labels.py")
    ap.add_argument("--shorten", action="store_true",
                    help="if a chunk does not fit, cut the longest new strings at a word (keeps at least 70 %%)")
    ap.add_argument("--skip-unfit", action="store_true",
                    help="write the tables that fit and report the others, instead of failing")
    ap.add_argument("--out", type=Path, required=True, help="NEW output folder")
    args = ap.parse_args()

    src = (args.game / "data.rpf").resolve(strict=True)
    if args.out.exists():
        raise ValueError("--out must be a NEW folder.")
    if args.out.resolve().is_relative_to(args.game.resolve()):
        raise ValueError("--out must be outside the game folder.")
    labels = json.loads(args.labels.read_text(encoding="utf-8"))
    if "tables" in labels:
        jobs = labels["tables"]
    elif args.resource:
        jobs = {r: labels for r in args.resource}
    else:
        raise ValueError("give --resource, or a labels file with 'tables'")
    index = {e["id"]: e for e in json.loads((args.work / "index/data.json").read_text(encoding="utf-8"))["entries"]}

    results, skipped = [], []
    with src.open("rb") as f:
        for rid, table_labels in jobs.items():
            key = "data.rpf@" + rid.lower().removeprefix("0x").removeprefix("data.rpf@")
            if key not in index:
                raise ValueError(f"{rid}: not in the SixNG index")
            streams = index[key]["streams"]  # [absolute offset, compressed size, uncompressed size]
            print(f"{key}:")
            try:
                out, region, changed = prepare_table(f, streams, table_labels, args.shorten)
            except ValueError as error:
                if not args.skip_unfit:
                    raise
                print(f"  NOT WRITTEN: {error}")
                skipped.append(rid)
                continue
            print(f"  {changed} strings changed")
            results.append((streams, out, region))

    args.out.mkdir(parents=True)
    dst = args.out / "data.rpf"
    shutil.copyfile(src, dst)
    with dst.open("r+b") as f:
        for streams, out, region in results:
            f.seek(streams[0][0])
            f.write(region)
        f.flush()
        for streams, out, region in results:
            f.seek(streams[0][0])
            back = f.read(len(region))
            check = b""
            for off, csize, usize in streams:
                check += zlib.decompressobj().decompress(back[off - streams[0][0]:])
            if check[:len(out)] != bytes(out):
                raise ValueError("read-back check failed")
    if skipped:
        print(f"Tables not written (text does not fit): {', '.join(skipped)}")
    print(f"Ready: {dst}  (install with install.py --prepared)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
