#!/usr/bin/env python3
"""Run Atlas container, compose, and systemd preflight checks over a target directory."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Lint Dockerfiles, Compose files, and systemd units via atlas.py")
    p.add_argument("target_dir", help="Directory to scan")
    args = p.parse_args(argv)

    target = Path(args.target_dir)
    if not target.is_dir():
        print(f"Directory not found: {target}", file=sys.stderr)
        return 1

    atlas_py = Path(__file__).resolve().parents[1] / "atlas.py"
    rc = 0
    for f in sorted(target.rglob("*")):
        if not f.is_file():
            continue
        name = f.name.lower()
        if "dockerfile" in name:
            rc |= subprocess.run([sys.executable, str(atlas_py), "dockerfile-lint", str(f)]).returncode
        elif name in ("docker-compose.yml", "docker-compose.yaml") or f.suffix == ".service":
            rc |= subprocess.run([sys.executable, str(atlas_py), "compose-lint", str(f)]).returncode
    return rc


if __name__ == "__main__":
    sys.exit(main())
