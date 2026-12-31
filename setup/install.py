#!/usr/bin/env python3
"""Atlas Studio — Cross-platform environment checker & profile installer."""

from __future__ import annotations

import argparse
import json
import shutil
import sys

PROFILES = {
    "core": {"hardware": "CPU", "description": "Docker, Git, Python, curl & SSH readiness checks"},
    "ci": {"hardware": "CPU", "description": "actionlint & hadolint setup notes"},
    "observability": {"hardware": "CPU", "description": "Grafana Alloy / OpenTelemetry collector notes"},
    "llm": {"hardware": "CPU / GPU", "description": "LocalAI / llama.cpp / OpenAI-compatible probing"},
}


def _check_bin(name: str, hint: str) -> dict:
    p = shutil.which(name)
    return {"name": name, "present": bool(p), "path": p or "", "hint": hint}


def run_check(as_json: bool = False) -> int:
    binaries = [
        _check_bin("python", "Python 3.10+ required"),
        _check_bin("git", "Git required"),
        _check_bin("docker", "Docker / OrbStack / Podman for container sandboxes"),
        _check_bin("ssh", "OpenSSH client for remote host verification"),
        _check_bin("nvidia-smi", "Optional NVIDIA CUDA GPU for local LLM inference"),
    ]
    report = {"studio": "Atlas", "platform": sys.platform, "binaries": binaries, "profiles": list(PROFILES)}
    if as_json:
        print(json.dumps(report, indent=2))
        return 0
    print("Atlas Studio Environment Check:")
    for b in binaries:
        print(f"  [{'OK  ' if b['present'] else 'MISS'}] {b['name']:<12} {b['path'] or b['hint']}")
    return 0


def install_profile(profile: str, dry_run: bool = False) -> int:
    if profile == "all":
        return 0 if all(install_profile(p, dry_run) == 0 for p in PROFILES) else 1
    if profile not in PROFILES:
        print(f"Unknown profile: {profile}", file=sys.stderr)
        return 1
    print(f"\n[Atlas] Profile: {profile} ({PROFILES[profile].get('hardware', 'CPU')})")
    if profile == "core":
        print("  i Atlas linting, budget-check, and probes run natively on stdlib Python.")
    elif profile == "ci":
        print("  i Install actionlint / hadolint externally for extra CI workflow checks.")
    elif profile == "observability":
        print("  i Grafana Alloy (Apache-2.0): https://github.com/grafana/alloy")
    elif profile == "llm":
        print("  i Probe any OpenAI-compatible server with: python pipelines/probe_llm.py --url <base_url>")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Atlas Studio environment checker & installer")
    p.add_argument("profile", nargs="?", help=f"Profile ({', '.join(PROFILES)}, all)")
    p.add_argument("--check", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    if args.check:
        return run_check(as_json=args.json)
    if args.profile:
        return install_profile(args.profile, dry_run=args.dry_run)
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
