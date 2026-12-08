"""Install the embedding model for matching by meaning (app/embed.py). Run once per server.

    python -m tools.download_model                       from Hugging Face (the pinned version)
    python -m tools.download_model --from \\\\fileserver\\models\\multilingual-e5-small
                                                          from your own copy (no internet needed)
    python -m tools.download_model --check                only check the installed files

Only the version pinned in data/embed_model.json is installed, and only if every file
matches its SHA-256 there. Recommended for production: download once on one machine,
keep the folder on your own storage, and install every server with --from.
Needs: pip install -r requirements-embed.txt
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "0"  # this tool is the one place allowed to download
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

from app import embed  # noqa: E402


def check(folder: Path) -> int:
    problems = embed.verify(folder)
    for p in problems:
        print(f"  NOT OK: {p}")
    if problems:
        print("The model will NOT be used. Install it again.")
        return 1
    print(f"OK: every file matches the pinned version ({folder}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="source", help="a folder with the model files (your own copy)")
    parser.add_argument("--check", action="store_true", help="only check the installed files")
    args = parser.parse_args(argv)
    pinned = embed.manifest()
    target = embed.model_dir()
    if args.check:
        return check(target)

    if args.source:
        source = Path(args.source)
        problems = embed.verify(source)
        if problems:
            print("The copy does not match the pinned version, nothing installed:\n  " + "\n  ".join(problems))
            return 1
        target.mkdir(parents=True, exist_ok=True)
        for name in pinned["files"]:
            shutil.copy2(source / name, target / name)
        print(f"Copied from {source}")
    else:
        from huggingface_hub import snapshot_download
        snapshot_download(pinned["model"], revision=pinned["revision"], local_dir=str(target),
                          allow_patterns=list(pinned["files"]))
        print(f"Downloaded {pinned['model']} at version {pinned['revision'][:12]}")
    return check(target)


if __name__ == "__main__":
    sys.exit(main())
