"""Replace several station logos in one ttdb_ui.ttpf, and find which texture is which.

build: each image is fitted to 256x256, encoded as BC1 (Pillow) or BC7
(logo_bc7.py) to match the slot's dxgi_format in ui.json (71 BC1, 98 BC7),
tiled with the compiled tile_logo helper, and written with prepare_logo.py.
The logos are applied one after another, so the output holds all of them.

  python build_logos.py build --store <game>/data/ttdb/ui/ttdb_ui.ttpf --index ui.json
      --tiler <folder>/tile_logo.exe --logo 3deba55f48dff63c=flash.png [--logo ...]
      --out <NEW folder>      (writes <NEW folder>/data/ttdb/ui/ttdb_ui.ttpf)

sheet: which texture belongs to which station? Decode the candidate textures
with SixNG (all 256x256 slots from ui.json: `build_logos.py candidates`), then
make one labelled contact sheet and look at it.

  python build_logos.py candidates --index ui.json         (prints --hash arguments for sixng ttpf)
  python build_logos.py sheet --decoded <sixng ttpf --out folder> --out sheet.png
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

TOOLS = Path(__file__).resolve().parent
FORMATS = {71: "BC1", 98: "BC7"}


def textures(index):
    return {t["hash"]: t for t in json.loads(Path(index).read_text(encoding="utf-8-sig"))["textures"]}


def build(a):
    store = a.store.resolve(strict=True)
    out = a.out.resolve()
    if out.exists():
        raise ValueError("--out must be a NEW folder")
    tiler = a.tiler.resolve(strict=True)
    index = textures(a.index)
    jobs = []
    for spec in a.logo:
        h, _, image = spec.partition("=")
        t = index.get(int(h.removeprefix("0x"), 16))
        if t is None:
            raise ValueError(f"{h}: not in {a.index}")
        if (t["width"], t["height"]) != (256, 256) or t["dxgi_format"] not in FORMATS:
            raise ValueError(f"{h}: {t['width']}x{t['height']} format {t['dxgi_format']} is not a supported logo slot")
        jobs.append((h.removeprefix("0x"), Path(image).resolve(strict=True), t["dxgi_format"]))
    final = out / "data/ttdb/ui/ttdb_ui.ttpf"
    with tempfile.TemporaryDirectory(prefix="logos-") as tmp:
        tmp = Path(tmp)
        current = store
        for i, (h, image, fmt) in enumerate(jobs):
            step = tmp / str(i)
            step.mkdir()
            dds = step / "logo.dds"
            if fmt == 71:
                ImageOps.fit(Image.open(image).convert("RGB"), (256, 256), Image.Resampling.LANCZOS).save(dds, pixel_format="DXT1")
            else:
                subprocess.run([sys.executable, str(TOOLS / "logo_bc7.py"), str(image), str(dds)], check=True)
            subprocess.run([str(tiler)], cwd=step, check=True)
            nxt = tmp / f"store{i}.ttpf"
            subprocess.run([sys.executable, str(TOOLS / "prepare_logo.py"), "--store", str(current), "--index", str(a.index),
                            "--hash", h, "--tiled", str(step / "logo.tiled"), "--out", str(nxt)], check=True)
            print(f"{h}: {FORMATS[fmt]} <- {image.name}")
            current = nxt
        final.parent.mkdir(parents=True)
        shutil.copyfile(current, final)
    print(f"Ready: {final}  (check with sixng ttpf, then install.py --prepared)")


def candidates(a):
    hs = [f"{h:016x}" for h, t in textures(a.index).items()
          if (t["width"], t["height"]) == (256, 256) and t["dxgi_format"] in FORMATS]
    print(f"{len(hs)} logo-sized textures; decode them with:")
    print("sixng ttpf data/ttdb/ui/ttdb_ui.ttpf --game <game> --work <work> --out <folder> " + " ".join(f"--hash {h}" for h in hs))


def sheet(a):
    files = sorted(Path(a.decoded).glob("*_m0.png"))
    if not files:
        raise ValueError("no *_m0.png in --decoded")
    cols, cell = 8, 160
    img = Image.new("RGB", (cols * cell, -(-len(files) // cols) * (cell + 16)), "white")
    d = ImageDraw.Draw(img)
    for i, f in enumerate(files):
        x, y = i % cols * cell, i // cols * (cell + 16)
        img.paste(ImageOps.fit(Image.open(f).convert("RGB"), (cell - 8, cell - 8)), (x + 4, y + 4))
        d.text((x + 4, y + cell - 2), f.name.split("_")[0], fill="black")
    img.save(a.out)
    print(f"{len(files)} textures -> {a.out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--store", type=Path, required=True, help="ttdb_ui.ttpf of the unmodified game")
    b.add_argument("--index", type=Path, required=True, help="ui.json from sixng ttpf")
    b.add_argument("--tiler", type=Path, required=True, help="tile_logo.exe compiled from tile_logo.rs (see docs/INSTALL.md)")
    b.add_argument("--logo", action="append", required=True, metavar="HASH=IMAGE")
    b.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("candidates")
    c.add_argument("--index", type=Path, required=True)
    s = sub.add_parser("sheet")
    s.add_argument("--decoded", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    {"build": build, "candidates": candidates, "sheet": sheet}[a.cmd](a)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Logo build failed: {error}")
