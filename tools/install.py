"""Install or restore one prepared archive on an explicitly selected game COPY."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(8 << 20):
            h.update(chunk)
    return h.digest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-copy", type=Path, required=True)
    parser.add_argument("--prepared", type=Path, help="Prepared audio.rpf, ttdb_ui.ttpf or data.rpf")
    parser.add_argument("--restore", choices=("audio", "logo", "text"))
    args = parser.parse_args()
    if bool(args.prepared) == bool(args.restore):
        parser.error("Choose --prepared OR --restore")
    root = args.game_copy.resolve(strict=True)
    if not (root / "game_scarlett_master.exe").is_file():
        raise ValueError("Select the folder containing game_scarlett_master.exe.")
    relative = {"audio.rpf": Path("audio.rpf"), "ttdb_ui.ttpf": Path("data/ttdb/ui/ttdb_ui.ttpf"), "data.rpf": Path("data.rpf")}
    name = {"audio": "audio.rpf", "logo": "ttdb_ui.ttpf", "text": "data.rpf"}[args.restore] if args.restore else args.prepared.name
    if name not in relative:
        raise ValueError("Unsupported prepared file name.")
    target = root / relative[name]
    if target.resolve() != target.absolute():
        raise ValueError("Linked paths are not supported. Use an ordinary game copy.")
    backup = target.with_name(target.name + ".before-radio.bak")
    source = backup if args.restore else args.prepared.resolve(strict=True)
    if source.resolve() == target.resolve():
        raise ValueError("Input is already the installed file.")
    expected_magic = b"RDS5" if name == "ttdb_ui.ttpf" else b"9FPR"
    with source.open("rb") as file:
        if file.read(4) != expected_magic:
            raise ValueError("Unexpected archive magic.")
    if not args.restore and not backup.exists():
        shutil.copy2(target, backup)
        if digest(target) != digest(backup):
            raise ValueError("Backup verification failed.")
    stage = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".radio-", delete=False) as file:
            stage = Path(file.name)
        shutil.copyfile(source, stage)
        if digest(source) != digest(stage):
            raise ValueError("Staged copy verification failed.")
        os.replace(stage, target)
        stage = None
    finally:
        if stage and stage.exists():
            stage.unlink()
    print(f"{'Restored' if args.restore else 'Installed'}: {target}")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
