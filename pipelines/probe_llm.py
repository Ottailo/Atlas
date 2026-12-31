#!/usr/bin/env python3
"""Probe an OpenAI-compatible /v1/models endpoint and host budget via atlas.py."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Probe OpenAI-compatible /v1/models and host resource budget")
    p.add_argument("--url", default="http://127.0.0.1:11434/v1", help="Base OpenAI-compatible URL")
    args = p.parse_args(argv)

    atlas_py = Path(__file__).resolve().parents[1] / "atlas.py"
    rc = subprocess.run([sys.executable, str(atlas_py), "budget-check"]).returncode
    rc |= subprocess.run([sys.executable, str(atlas_py), "llm-probe", "--url", args.url]).returncode
    return rc


if __name__ == "__main__":
    sys.exit(main())
