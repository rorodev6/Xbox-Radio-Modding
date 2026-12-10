"""Replace stations from one config file: audio, song lengths, names and logos.

Runs, in order, into a NEW output folder (nothing in the game folder changes):
  1. find_hidden_banks.py   hidden song banks of the stations      -> hidden_banks.json
  2. build_stations.py      songs into the banks                   -> audio/audio.rpf, audio/manifest.json
  3. patch_song_lengths.py  real song lengths for the DJ           (in audio/audio.rpf)
  4. song_labels.py         song, artist and station name labels   -> labels.json
  5. prepare_text.py        names into data.rpf                    -> text/data.rpf
  6. build_logos.py         logos                                  -> logo/data/ttdb/ui/ttdb_ui.ttpf
Then check (see docs) and install each file with install.py --prepared.

Config (JSON; paths absolute; "name", "current_name", "logo" are optional):
{
  "game": "D:/Games/MyXboxCopy",          unmodified game copy (audio.rpf, data.rpf)
  "work": "D:/RadioWork/Work",            SixNG work folder with audio, names and data indexes
  "ffmpeg": "C:/ffmpeg/bin/ffmpeg.exe",
  "out": "D:/RadioOutput/Run1",           NEW folder
  "fill": "repeat",                       fewer songs than banks: repeat songs, or "keep" originals
  "ui_index": "D:/RadioWork/ui.json",     for logos: sixng ttpf index
  "tiler": "D:/RadioWork/Tiler/tile_logo.exe",
  "meta": "b02000",                       optional: sound metadata offset if your build differs
  "stations": {
    "flash_fm": {"folder": "D:/Music/Pop", "name": "Pop", "current_name": "Flash FM",
                 "logo": "D:/Music/pop.png", "logo_hash": "3deba55f48dff63c"}
  }
}

  python replace_stations.py --config stations.json [--plan-only]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


def run(*args):
    cmd = [sys.executable, "-X", "utf8", str(TOOLS / args[0])] + [str(x) for x in args[1:]]
    print("\n>>", " ".join(Path(c).name if i < 3 else c for i, c in enumerate(cmd)), flush=True)
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--plan-only", action="store_true", help="only write the slot plan (out/plan/plan.json)")
    a = ap.parse_args()
    c = json.loads(a.config.read_text(encoding="utf-8"))
    game, work, out = Path(c["game"]), Path(c["work"]), Path(c["out"])
    stations = c["stations"]
    for st, v in stations.items():
        if not Path(v["folder"]).is_dir():
            raise ValueError(f"{st}: folder not found: {v['folder']}")
    if out.exists() and any(p.name not in ("plan", "hidden_banks.json") for p in out.iterdir()):
        raise ValueError("out must be a NEW folder (a folder with only a plan run is fine)")
    out.mkdir(parents=True, exist_ok=True)

    hidden = out / "hidden_banks.json"
    if not hidden.exists():
        run("find_hidden_banks.py", "--game", game, "--work", work, "--out", hidden, "--meta", c.get("meta", "b02000"), *stations)
    jobs = [x for st, v in stations.items() for x in ("--job", f"{st}={v['folder']}")]
    common = ["--game", game, "--work", work, "--ffmpeg", c["ffmpeg"], "--fill", c.get("fill", "repeat"), "--extra", hidden]
    if a.plan_only:
        plan = out / "plan"
        if plan.exists():
            raise ValueError(f"{plan} exists: remove it first")
        run("build_stations.py", *common, *jobs, "--out", plan, "--plan-only")
        return

    audio = out / "audio"
    run("build_stations.py", *common, *jobs, "--out", audio)
    run("patch_song_lengths.py", "--archive", audio / "audio.rpf", "--work", work, "--manifest", audio / "manifest.json",
        "--meta", c.get("meta", "b02000"))

    names = [x for v in stations.values() if v.get("name") and v.get("current_name")
             for x in ("--station-name", f"{v['current_name']}={v['name']}")]
    labels = out / "labels.json"
    run("song_labels.py", "--game", game, "--work", work, "--manifest", audio / "manifest.json", "--out", labels,
        "--luau", out / "station_names.luau", *names)
    run("prepare_text.py", "--game", game, "--work", work, "--labels", labels, "--shorten", "--skip-unfit",
        "--out", out / "text")

    logos = [x for v in stations.values() if v.get("logo") for x in ("--logo", f"{v['logo_hash']}={v['logo']}")]
    if logos:
        run("build_logos.py", "build", "--store", game / "data/ttdb/ui/ttdb_ui.ttpf", "--index", c["ui_index"],
            "--tiler", c["tiler"], *logos, "--out", out / "logo")

    print(f"\nDone. Prepared files in {out}:")
    for p in ("audio/audio.rpf", "text/data.rpf", "logo/data/ttdb/ui/ttdb_ui.ttpf"):
        if (out / p).exists():
            print("  ", out / p)
    print("Check them (docs/INSTALL.md), then: install.py --game-copy <game copy> --prepared <file>, once per file.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Station replacement failed: {error}")
