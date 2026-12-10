r"""Replace whole stations with folders of songs, in one pass and one archive copy.

Builds on opus_bank.py and prepare_radio.py and keeps their bank layout (same
blocks, pages and packets per page, so block headers and the seek table stay
valid). Unlike prepare_radio.py, which loops one song through every bank:

  * each song goes to its own bank: longest song first, to the smallest slot
    that holds it; a song longer than every free slot is faded out at the end,
  * the song plays once and the rest of the slot is silent Opus packets; the
    stream's sample count (chunk 0x48, u32 at +16 = samples * 2) is set to the
    song's real length, and markers (chunk 0xBD) after the end move with it,
  * a song longer than its slot's original song is packed with more packets per
    page at a lower bitrate (down to --min-bitrate); page marks, block sample
    counts (block header +12) and the seek table (chunk 0xA3) are rewritten,
  * artist and title of every song (file tags, else the file name) go into
    manifest.json for song_labels.py.

  python build_stations.py --game <unmodified game> --work <SixNG work> --ffmpeg <ffmpeg>
      --job flash_fm=D:\Music\Pop [--job v_rock=...] --out <NEW folder>
      [--extra hidden_banks.json] [--fill keep|repeat] [--plan-only]

--plan-only writes plan.json (which song goes where, which songs will end,
need a lower bitrate or fade) without touching any archive. Run it first.
Next steps: patch_song_lengths.py on the new audio.rpf, then song_labels.py.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import opus_bank  # noqa: E402
import prepare_radio  # noqa: E402

AUDIO_EXT = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma"}
RATE = 48000
FADE_S = 4.0
MARGIN_S = 0.5


def sha(data):
    return hashlib.sha256(data).hexdigest()


def probe_seconds(ffprobe, path):
    out = subprocess.check_output([ffprobe, "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", str(path)], text=True)
    return float(out.strip())


def probe_tags(ffprobe, path):
    """(artist, title) from the file's tags; empty strings when missing."""
    out = subprocess.check_output([ffprobe, "-v", "error", "-show_entries", "format_tags=artist,title:stream_tags=artist,title",
                                   "-of", "json", str(path)], text=True, encoding="utf-8", errors="replace")
    data = json.loads(out)
    tags = {}
    for part in [data.get("format", {})] + data.get("streams", []):
        for k, v in (part.get("tags") or {}).items():
            tags.setdefault(k.lower(), v.strip())
    return tags.get("artist", ""), tags.get("title", "")


# look-alike characters that downloaders put in file names for / : ? " * < > |
FILENAME_CHARS = str.maketrans({"⧸": "/", "∕": "/", "：": ":", "？": "?", "＂": '"',
                                "＊": "*", "＜": "<", "＞": ">", "｜": "|"})


def name_from_file(filename):
    """(artist, title) from a file name. Handles "Artist - Title", "01. Artist - Title",
    "01 Artist - Title", "Artist - Album - 07 - Title" (or "NA" for the number), and
    a " - Copy" / " (2)" suffix of duplicated files; otherwise ("", name)."""
    stem = Path(filename).stem.translate(FILENAME_CHARS)
    stem = re.sub(r"(\s+-\s+Copy|\s+\(\d+\)|\s+copy)$", "", stem, flags=re.I)  # duplicated files
    m = re.match(r"^(.*?) - (.*) - (\d+|NA|N/A) - (.+)$", stem)  # track number may be missing ("NA")
    if m:
        return m.group(1).strip(), m.group(4).strip()
    stem = re.sub(r"^\s*(\d{1,3}\s*[.\-_)]\s+|\d{2}\s+)", "", stem)
    stem = re.sub(r"\s*[\[(](official[^\])]*|lyrics?|audio|hq|hd|\d{3,4}p)[\])]\s*", " ", stem, flags=re.I).strip()
    if " - " in stem:
        artist, title = stem.split(" - ", 1)
        return artist.strip(), title.strip()
    return "", stem


def list_tracks(folder):
    def order(p):
        m = re.match(r"\s*(\d+)", p.name)
        return (int(m.group(1)) if m else 10**9, p.name.lower())
    return sorted((p for p in Path(folder).iterdir() if p.suffix.lower() in AUDIO_EXT), key=order)


# ---------------------------------------------------------------- bank format

def chunks(bank):
    """Return {type: (offset, size)} of the chunk descriptors of every stream."""
    flags, n, _ = struct.unpack_from("<III", bank, 4)
    start = (16 + 4 * bool(flags & 0x400000) + 2 * n * bool(flags & 0x10000)
             + 4 * (n + 1) * bool(flags & 0x200000))
    total = sum(struct.unpack_from("<I", bank, start + 4 * i)[0] >> 29 for i in range(n))
    found = {}
    for i in range(total):
        desc, = struct.unpack_from("<Q", bank, start + 4 * n + 8 * i)
        found.setdefault(desc >> 56, (desc & 0xFFFFFFF, (desc >> 28) & 0xFFFFFFF))
    return found


def read_length(bank):
    off, _ = chunks(bank)[0x48]
    return struct.unpack_from("<I", bank, off + 16)[0] // 2


def write_length(bank, samples):
    off, _ = chunks(bank)[0x48]
    struct.pack_into("<I", bank, off + 16, samples * 2)


def remap_markers(bank, old_len, new_len):
    """Keep early markers, keep late markers at their distance from the end."""
    c = chunks(bank)
    if 0xBD not in c or new_len == old_len:
        return 0
    off, size = c[0xBD]
    moved, last = 0, 0
    head_limit = int(new_len * 0.5)
    for at in range(off, off + size - 15, 16):
        h, value, pos, zero = struct.unpack_from("<IIII", bank, at)
        if pos == 0:
            continue
        if pos <= old_len // 2:
            new = min(pos, head_limit)
        else:
            new = new_len - (old_len - pos)
        new = max(last, min(max(new, 0), new_len - 1))
        if new != pos:
            struct.pack_into("<I", bank, at + 8, new)
            moved += 1
        last = new
    return moved


# ---------------------------------------------------------------- encoding

def encode(ffmpeg, src, seconds, bitrate, fade_at=None):
    cmd = [ffmpeg, "-v", "error", "-i", str(src), "-map", "0:a:0", "-t", f"{seconds:.3f}"]
    if fade_at is not None:
        cmd += ["-af", f"afade=t=out:st={fade_at:.3f}:d={FADE_S}"]
    cmd += ["-ar", str(RATE), "-ac", "2", "-c:a", "libopus", "-b:a", f"{bitrate}k", "-vbr", "off",
            "-frame_duration", "20", "-f", "opus", "pipe:1"]
    return list(opus_bank.read_ogg(subprocess.check_output(cmd)))[2:]


_silence = {}


def silence_packet(ffmpeg, bitrate):
    if bitrate not in _silence:
        # Near-silent noise keeps the encoder in stereo CELT mode (the bank
        # layout requires stereo 20 ms packets); -100 dBFS is inaudible.
        cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i",
               "anoisesrc=color=white:amplitude=0.00001:sample_rate=48000:seed=1",
               "-t", "2", "-ac", "2", "-c:a", "libopus", "-b:a", f"{bitrate}k", "-vbr", "off",
               "-frame_duration", "20", "-f", "opus", "pipe:1"]
        pk = list(opus_bank.read_ogg(subprocess.check_output(cmd)))[2:]
        good = [p for p in pk[10:] if opus_bank.frames(p) == 960 and p[0] & 4]
        if not good:
            raise ValueError("Could not make a stereo silence packet.")
        _silence[bitrate] = good[len(good) // 2]
    return _silence[bitrate]


def bank_slots(original, data_offset, bank_len):
    """Roro's page layout: list of (address, packets) and the bitrate that fits."""
    nblocks, block_size, channels = opus_bank.layout(original)
    assert channels == 1 and block_size == 0x80000
    assert nblocks == (bank_len - data_offset + block_size - 1) // block_size
    slots, patched = [], bytearray(original)
    for start in range(data_offset, bank_len, block_size):
        count = struct.unpack_from("<I", original, start + 4)[0]
        assert struct.unpack_from("<I", original, start + 8)[0] == 0
        prefix = ((24 + 4 * count + 2047) // 2048) * 2048
        addrs = list(range(start + prefix, start + prefix + count * 2048, 2048))
        old = [list(opus_bank.read_packets(original[a:a + 2048])) for a in addrs]
        assert all(seq and all(opus_bank.frames(p) == 960 and p[0] & 4 for p in seq) for seq in old)
        total = sum(map(len, old))
        first = struct.unpack_from("<I", original, start + 24)[0] & 0x7FFFFFFF
        pos = first
        for i, seq in enumerate(old):
            mark = struct.unpack_from("<I", original, start + 24 + 4 * i)[0]
            assert mark & 0x7FFFFFFF == pos, (i, mark, pos)
            pos += 1920 * len(seq)
        per, extra = divmod(total, count)
        pos = first
        for i, a in enumerate(addrs):
            n = per + (i < extra)
            mark = struct.unpack_from("<I", original, start + 24 + 4 * i)[0]
            struct.pack_into("<I", patched, start + 24 + 4 * i, (mark & 0x80000000) | pos)
            slots.append((a, n))
            pos += 1920 * n
    bitrate = min(96, (2048 // max(n for _, n in slots) - 3) * 8 // 20)
    return patched, slots, bitrate


def bitrate_for(per_page):
    """Highest CBR bitrate (kbps) whose 20 ms packets fit per_page times in a 2 KiB page."""
    return min(96, (2048 // per_page - 3) * 8 // 20)


def max_per_page(min_bitrate):
    n = 1
    while bitrate_for(n + 1) >= min_bitrate:
        n += 1
    return n


def blocks_of(original, data_offset):
    """[(block start, page count, first page address)] of the bank's data blocks."""
    out = []
    for start in range(data_offset, len(original), 0x80000):
        count = struct.unpack_from("<I", original, start + 4)[0]
        prefix = ((24 + 4 * count + 2047) // 2048) * 2048
        out.append((start, count, start + prefix))
    return out


def relayout(original, data_offset, per_page):
    """Same blocks and pages, but per_page packets in every page (lower bitrate,
    longer song). Rewrites page marks, block sample counts and the seek table."""
    nblocks, block_size, channels = opus_bank.layout(original)
    assert channels == 1 and block_size == 0x80000
    blocks = blocks_of(original, data_offset)
    assert len(blocks) == nblocks
    c = chunks(original)
    seek_off, seek_size = c[0xA3]
    assert seek_size // 4 >= nblocks
    assert struct.unpack_from("<I", original, seek_off)[0] == 0
    patched, slots, pos = bytearray(original), [], 0
    for k, (start, count, first_page) in enumerate(blocks):
        assert struct.unpack_from("<I", original, start)[0] == 0xFFFFFFFF
        assert struct.unpack_from("<I", original, start + 8)[0] == 0
        old_seek = struct.unpack_from("<I", original, seek_off + 4 * k)[0]
        old_mark0 = struct.unpack_from("<I", original, start + 24)[0] & 0x7FFFFFFF
        assert old_seek == old_mark0, (k, old_seek, old_mark0)
        struct.pack_into("<I", patched, seek_off + 4 * k, pos)
        for i in range(count):
            mark = struct.unpack_from("<I", original, start + 24 + 4 * i)[0]
            struct.pack_into("<I", patched, start + 24 + 4 * i, (mark & 0x80000000) | pos)
            slots.append((first_page + 2048 * i, per_page))
            pos += 1920 * per_page
        struct.pack_into("<I", patched, start + 12, count * per_page * 1920)
    return patched, slots


def write_pages(patched, slots, packets):
    index = 0
    for a, n in slots:
        data = b"".join(struct.pack("<H", len(p)) + p for p in packets[index:index + n])
        if len(data) > 2048:
            return False
        patched[a:a + 2048] = data.ljust(2048, b"\0")
        index += n
    assert index == len(packets)
    return True


def build_bank(original, data_offset, ffmpeg, song, song_s, min_bitrate=48):
    slot_len = read_length(original)
    slot_s = slot_len / RATE
    patched, slots, bitrate = bank_slots(original, data_offset, len(original))
    needed = sum(n for _, n in slots)
    pages = len(slots)
    song_packets = int(song_s / 0.02) + 1
    layout_name = "original"
    if song_s + MARGIN_S <= slot_s:
        mode, target_s = "ends", song_s
    else:
        # Longer than the original song: more packets per page at a lower bitrate.
        per_page = max(-(-(song_packets + int(MARGIN_S / 0.02)) // pages), max(n for _, n in slots))
        if bitrate_for(per_page) >= min_bitrate:
            mode, target_s = "ends", song_s
        else:
            per_page = max_per_page(min_bitrate)
            mode = "faded"
            target_s = pages * per_page * 0.02 - MARGIN_S
        patched, slots = relayout(original, data_offset, per_page)
        needed, bitrate, layout_name = pages * per_page, bitrate_for(per_page), f"{per_page}/page"
    for attempt in range(6):
        if mode == "ends":
            packets = encode(ffmpeg, song, song_s, bitrate)
        else:
            packets = encode(ffmpeg, song, target_s, bitrate, fade_at=max(0.0, target_s - FADE_S))
        packets = [p for p in packets if opus_bank.frames(p) == 960 and p[0] & 4][:needed]
        pad = needed - len(packets)
        packets += [silence_packet(ffmpeg, bitrate)] * pad
        if write_pages(patched, slots, packets):
            break
        bitrate -= 2  # CBR packet came out larger than expected: try a little lower
    else:
        raise ValueError("packet page overflow")
    new_len = int(round(min(target_s, needed * 0.02) * RATE))
    write_length(patched, new_len)
    moved = remap_markers(patched, slot_len, new_len)
    return bytes(patched), dict(mode=mode, bitrate=bitrate, layout=layout_name, slot_s=round(slot_s, 2),
                                song_s=round(song_s, 2), new_s=round(new_len / RATE, 2),
                                pad_packets=pad, markers_moved=moved)



def encode_one(task):
    """One bank, in a worker process: read it, encode the song into it, write it to the stage folder."""
    source, off, size, data_offset, data_size, name, ffmpeg, song, song_s, min_bitrate, stage = task
    with open(source, "rb") as f:
        f.seek(off)
        original = f.read(size)
    if len(original) != size or original[:4] != b"ADAT":
        raise ValueError(f"{name}: index does not match this archive.")
    if data_offset + data_size != len(original):
        raise ValueError(f"{name}: unsupported bank tail.")
    new, info = build_bank(original, data_offset, ffmpeg, song, song_s, min_bitrate)
    if len(new) != len(original):
        raise ValueError("Bank size changed.")
    (Path(stage) / f"{off:x}.bank").write_bytes(new)
    return off, sha(original), sha(new), info


def capacity_s(data_size, nblocks, per_page):
    """Approximate seconds a bank holds at per_page packets per page."""
    pages = data_size // 2048 - nblocks
    return pages * per_page * 0.02


# ---------------------------------------------------------------- planning

def plan_station(slots, songs, fill):
    """slots: [(offset, name, seconds, cap_96k_s, cap_min_s)], songs: [(path, seconds)]
    -> {offset: (path, s)}. Longest song first: the smallest slot that holds it at
    96 kbps, else the smallest that holds it at the minimum bitrate, else the
    largest slot (song faded at its end)."""
    free = sorted(slots, key=lambda s: s[2])
    plan = {}
    queue = sorted(songs, key=lambda s: -s[1])
    rounds = 0
    while free and queue:
        rest = []
        for path, secs in queue:
            if not free:
                break
            fit = next((s for s in free if s[3] >= secs + MARGIN_S), None)
            if fit is None:
                fit = next((s for s in free if s[4] >= secs + MARGIN_S), None)
            if fit is None:
                fit = free[-1]  # longest free slot: song is faded at its end
            free.remove(fit)
            plan[fit[0]] = (path, secs)
        rounds += 1
        queue = sorted(songs, key=lambda s: -s[1]) if fill == "repeat" and free else rest
    return plan, free


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", type=Path, required=True, help="Game folder whose audio.rpf is the source")
    ap.add_argument("--work", type=Path, required=True, help="SixNG work folder")
    ap.add_argument("--ffmpeg", required=True)
    ap.add_argument("--job", action="append", required=True, help="station=folder (repeat for more)")
    ap.add_argument("--out", type=Path, required=True, help="NEW output folder")
    ap.add_argument("--fill", choices=("keep", "repeat"), default="keep",
                    help="fewer songs than slots: keep the originals (default) or repeat songs")
    ap.add_argument("--min-bitrate", type=int, default=48,
                    help="lowest Opus bitrate (kbps) used to fit songs longer than the slot (default 48)")
    ap.add_argument("--extra", type=Path,
                    help="output of find_hidden_banks.py: also fill song banks without a known name")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                    help="banks encoded at the same time (default: CPU cores - 1)")
    ap.add_argument("--plan-only", action="store_true")
    args = ap.parse_args()
    extra = json.loads(args.extra.read_text(encoding="utf-8")) if args.extra else {}

    ffprobe = str(Path(args.ffmpeg).with_name("ffprobe" + Path(args.ffmpeg).suffix))
    game, work, out = args.game.resolve(strict=True), args.work.resolve(strict=True), args.out.resolve()
    if out == game or out.is_relative_to(game) or out.exists():
        raise ValueError("--out must be a NEW folder outside the game folder.")
    source = game / "audio.rpf"

    selected = {}  # offset -> (station, bank name, bank row, stream, song, song_s)
    report = {"stations": {}}
    tags = {}
    for job in args.job:
        station, _, folder = job.partition("=")
        if not re.fullmatch(r"[a-z0-9_]+", station) or not folder:
            raise ValueError(f"Bad --job {job!r}; use station=folder")
        found = prepare_radio.tracks(work, station, extra)  # hidden banks are named "<prefix>/#<hash>"
        tracks = list_tracks(folder)
        if not tracks:
            raise ValueError(f"No audio files in {folder}")
        songs = [(t, probe_seconds(ffprobe, t)) for t in tracks]
        for t in tracks:
            artist, title = probe_tags(ffprobe, t)
            if not title:
                artist, title = name_from_file(t.name)
            tags[t] = dict(artist=artist, title=title)
        pmax = max_per_page(args.min_bitrate)
        slots = []
        for off, (name, _, stream) in found.items():
            nb = -(-stream[7] // 0x80000)
            slots.append((off, name, stream[1] / RATE,
                          max(stream[1] / RATE, capacity_s(stream[7], nb, 8)),
                          capacity_s(stream[7], nb, pmax)))
        plan, left = plan_station(slots, songs, args.fill)
        rows = []
        for off, name, secs, cap96, capmin in sorted(slots, key=lambda s: s[1]):
            if off in plan:
                path, song_s = plan[off]
                result = ("ends" if song_s + MARGIN_S <= secs else
                          "ends (lower bitrate)" if song_s + MARGIN_S <= capmin else "faded at slot end")
                rows.append(dict(slot=name, slot_s=round(secs, 1), song=path.name, song_s=round(song_s, 1),
                                 result=result, **tags[path]))
                _, bank, stream = found[off]
                selected[off] = (station, name, bank, stream, path, song_s)
            else:
                rows.append(dict(slot=name, slot_s=round(secs, 1), song=None, result="original kept"))
        report["stations"][station] = dict(slots=len(slots), songs=len(songs), replaced=len(plan),
                                           kept=len(left), plan=rows)
        print(f"{station}: {len(slots)} slots, {len(songs)} songs -> {len(plan)} replaced, {len(left)} kept")
        for r in rows:
            print(f"   {r['slot'].split('/')[-1]:32} {r['slot_s']:6.1f}s  <- "
                  f"{(r['song'] or '-')[:48]:48} {r.get('song_s', '') or '':>6}  {r['result']}")

    if args.plan_only:
        out.mkdir(parents=True)
        (out / "plan.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Plan written: {out / 'plan.json'} (no archive written)")
        return

    out.parent.mkdir(parents=True, exist_ok=True)
    banks_out = []
    with tempfile.TemporaryDirectory(prefix="radio-build-", dir=out.parent) as temp:
        stage = Path(temp)
        result = stage / "audio.rpf"
        # the archive copy (minutes) runs while the banks are encoded
        copier = threading.Thread(target=shutil.copyfile, args=(source, result))
        copier.start()
        items = sorted(selected.items())
        tasks = [(str(source), off, bank["size"], *stream[6:8], name, args.ffmpeg, song, song_s, args.min_bitrate, str(stage))
                 for off, (station, name, bank, stream, song, song_s) in items]
        done = {}
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
            for i, (off, old_sha, new_sha, info) in enumerate(pool.map(encode_one, tasks), 1):
                done[off] = (old_sha, new_sha, info)
                name = selected[off][1]
                print(f"[{i}/{len(selected)}] {name.split('/')[-1]}: {info['mode']} "
                      f"{info['new_s']}s of {info['slot_s']}s @ {info['bitrate']}k, markers moved {info['markers_moved']}",
                      flush=True)
        for off, (station, name, bank, stream, song, song_s) in items:
            old_sha, new_sha, info = done[off]
            banks_out.append(dict(offset=off, size=bank["size"], station=station, name=name,
                                  **({"hash": name.split("#", 1)[1]} if "#" in name else {}),
                                  song=song.name, **tags[song], original=old_sha, replacement=new_sha, **info))
        copier.join()
        if not result.exists() or result.stat().st_size != source.stat().st_size:
            raise ValueError("Archive copy failed.")
        with result.open("r+b") as f:
            for row in banks_out:
                f.seek(row["offset"])
                if sha(f.read(row["size"])) != row["original"]:
                    raise ValueError("Source changed during preparation.")
                f.seek(row["offset"])
                f.write((stage / f"{row['offset']:x}.bank").read_bytes())
            f.flush()
            os.fsync(f.fileno())
            for row in banks_out:
                f.seek(row["offset"])
                if sha(f.read(row["size"])) != row["replacement"]:
                    raise ValueError("Written bank did not verify.")
        out.mkdir()
        os.replace(result, out / "audio.rpf")
    report["banks"] = banks_out
    (out / "manifest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Ready: {out / 'audio.rpf'}  (next: patch_song_lengths.py, then install.py --prepared)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, AssertionError, KeyError, subprocess.CalledProcessError) as e:
        raise SystemExit(f"Station build failed: {e or 'unsupported archive layout'}")
