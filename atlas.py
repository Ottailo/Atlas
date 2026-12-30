#!/usr/bin/env python3
"""Atlas CLI: runtime, sandbox, env, service health, and resource budget doctor."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable


def _probe_binary(name: str, version_arg: str = "--version") -> dict[str, Any]:
    path = shutil.which(name)
    if not path:
        return {"available": False, "path": None, "version": None}
    version = None
    try:
        proc = subprocess.run(
            [path, version_arg],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        if out:
            version = out[0][:120]
    except (OSError, subprocess.SubprocessError):
        pass
    return {"available": True, "path": path, "version": version}


def _docker_daemon_ready(docker_path: str | None) -> bool:
    if not docker_path:
        return False
    try:
        proc = subprocess.run(
            [docker_path, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def run_sandbox_check(strict: bool = False) -> tuple[int, dict[str, Any]]:
    runtimes = {
        "python": _probe_binary("python"),
        "git": _probe_binary("git"),
        "node": _probe_binary("node"),
        "docker": _probe_binary("docker"),
        "podman": _probe_binary("podman"),
    }
    docker_daemon = _docker_daemon_ready(runtimes["docker"]["path"])
    inside_container = Path("/.dockerenv").exists() or bool(os.environ.get("container")) or any(
        k.startswith("OPENSANDBOX_") for k in os.environ
    )
    core_ok = runtimes["python"]["available"] and runtimes["git"]["available"]
    passed = core_ok and (docker_daemon if strict else True)
    return (0 if passed else 1), {
        "passed": passed,
        "inside_container": inside_container,
        "docker_daemon_running": docker_daemon,
        "runtimes": runtimes,
    }


def _parse_env_keys(path: Path) -> set[str]:
    keys: set[str] = set()
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0].strip()
        if key:
            keys.add(key)
    return keys


def run_env_doctor(
    target: Path,
    required_vars: list[str] | None = None,
    check_doppler: bool = False,
) -> tuple[int, dict[str, Any]]:
    issues: list[str] = []
    gitignore = target / ".gitignore"
    env_file = target / ".env"
    example_file = target / ".env.example"

    env_ignored = False
    if gitignore.exists():
        gi_text = gitignore.read_text(encoding="utf-8", errors="replace")
        env_ignored = any(line.strip() in (".env", ".env*", "*.env", ".env.local") for line in gi_text.splitlines())
    if env_file.exists() and not env_ignored:
        issues.append(".env exists without matching .env ignore rule in .gitignore")

    missing_from_env: list[str] = []
    if env_file.exists() and example_file.exists():
        missing_from_env = sorted(_parse_env_keys(example_file) - _parse_env_keys(env_file))

    missing_required = [var for var in (required_vars or []) if not os.environ.get(var)]
    if missing_required:
        issues.append(f"Missing required environment variables: {', '.join(missing_required)}")

    doppler = _probe_binary("doppler") if check_doppler else None
    if check_doppler and doppler and not doppler["available"]:
        issues.append("doppler CLI not found in PATH")

    passed = len(issues) == 0
    return (0 if passed else 1), {
        "passed": passed,
        "path": str(target),
        "env_file_present": env_file.exists(),
        "env_ignored_in_gitignore": env_ignored,
        "missing_from_env_vs_example": missing_from_env,
        "missing_required_vars": missing_required,
        "doppler": doppler,
        "issues": issues,
    }


def _check_tcp(host: str, port: int, timeout: float) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            ms = round((time.perf_counter() - start) * 1000, 2)
            return {"target": f"{host}:{port}", "healthy": True, "latency_ms": ms}
    except OSError as exc:
        return {"target": f"{host}:{port}", "healthy": False, "error": str(exc)}


def _check_http(url: str, timeout: float) -> dict[str, Any]:
    start = time.perf_counter()
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ms = round((time.perf_counter() - start) * 1000, 2)
            ok = 200 <= resp.status < 400
            return {"target": url, "healthy": ok, "status": resp.status, "latency_ms": ms}
    except (urllib.error.URLError, OSError) as exc:
        return {"target": url, "healthy": False, "error": str(exc)}


def run_service_health(
    urls: list[str] | None = None,
    ports: list[str] | None = None,
    preset: str | None = None,
    timeout: float = 2.0,
) -> tuple[int, dict[str, Any]]:
    results: list[dict[str, Any]] = []
    explicit_targets = False

    for url in urls or []:
        explicit_targets = True
        results.append(_check_http(url, timeout))

    for spec in ports or []:
        explicit_targets = True
        if ":" in spec:
            host, port_str = spec.rsplit(":", 1)
        else:
            host, port_str = "127.0.0.1", spec
        results.append(_check_tcp(host, int(port_str), timeout))

    if preset == "local-llm":
        for name, port in [("ollama", 11434), ("localai-or-llamacpp", 8080), ("lmstudio", 1234)]:
            res = _check_tcp("127.0.0.1", port, timeout=0.5)
            res["service"] = name
            results.append(res)

    if explicit_targets:
        explicit_count = len(urls or []) + len(ports or [])
        passed = all(r["healthy"] for r in results[:explicit_count])
    else:
        passed = True

    return (0 if passed else 1), {"passed": passed, "checks": results}


def _get_ram_gb() -> tuple[float | None, float | None]:
    if sys.platform == "win32":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            gib = 1024 ** 3
            return round(stat.ullTotalPhys / gib, 2), round(stat.ullAvailPhys / gib, 2)
        return None, None

    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        vals: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split(":")
            if len(parts) == 2:
                num = parts[1].strip().split()[0]
                if num.isdigit():
                    vals[parts[0]] = int(num)
        gib_kb = 1024 ** 2
        total = round(vals["MemTotal"] / gib_kb, 2) if "MemTotal" in vals else None
        avail = round(vals["MemAvailable"] / gib_kb, 2) if "MemAvailable" in vals else None
        return total, avail
    return None, None


def run_budget_check(
    target: Path,
    min_disk_gb: float = 1.0,
    min_ram_gb: float = 0.0,
    model_gb: float = 0.0,
) -> tuple[int, dict[str, Any]]:
    usage = shutil.disk_usage(target)
    gib = 1024 ** 3
    disk_free_gb = round(usage.free / gib, 2)
    disk_total_gb = round(usage.total / gib, 2)
    ram_total_gb, ram_avail_gb = _get_ram_gb()
    cpu_cores = os.cpu_count() or 1

    issues: list[str] = []
    if disk_free_gb < min_disk_gb:
        issues.append(f"Free disk {disk_free_gb} GB < min {min_disk_gb} GB")
    if ram_avail_gb is not None and min_ram_gb > 0 and ram_avail_gb < min_ram_gb:
        issues.append(f"Available RAM {ram_avail_gb} GB < min {min_ram_gb} GB")

    required_with_kv = round(model_gb * 1.2, 2) if model_gb > 0 else 0.0
    if model_gb > 0 and ram_avail_gb is not None and required_with_kv > ram_avail_gb:
        issues.append(f"Model {model_gb} GB (+20% KV headroom = {required_with_kv} GB) exceeds available RAM {ram_avail_gb} GB")

    passed = len(issues) == 0
    return (0 if passed else 1), {
        "passed": passed,
        "cpu_cores": cpu_cores,
        "disk_free_gb": disk_free_gb,
        "disk_total_gb": disk_total_gb,
        "ram_total_gb": ram_total_gb,
        "ram_avail_gb": ram_avail_gb,
        "model_required_gb": required_with_kv,
        "issues": issues,
    }


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:idx].rstrip()
    return line.rstrip()


def _lint_systemd_unit(text: str, path: Path) -> tuple[int, dict[str, Any]]:
    section = ""
    svc: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section == "service" and "=" in line:
            k, v = line.split("=", 1)
            svc[k.strip()] = v.strip()

    findings: list[dict[str, str]] = []
    user = svc.get("User", "").strip().lower()
    if not user or user in {"root", "0"}:
        findings.append({"rule": "systemd-root-user", "severity": "high", "target": "Service", "message": "User= is missing or set to root/0"})
    if svc.get("NoNewPrivileges", "").strip().lower() not in {"true", "yes", "1"}:
        findings.append({"rule": "systemd-missing-no-new-privileges", "severity": "high", "target": "Service", "message": "NoNewPrivileges=true is not set"})
    if not any(k in svc for k in ("MemoryMax", "MemoryLimit", "MemoryHigh")):
        findings.append({"rule": "systemd-missing-memory-limit", "severity": "medium", "target": "Service", "message": "MemoryMax=/MemoryLimit= is not configured"})
    protect = svc.get("ProtectSystem", "").strip().lower()
    if not protect or protect in {"false", "no"}:
        findings.append({"rule": "systemd-missing-protect-system", "severity": "medium", "target": "Service", "message": "ProtectSystem=strict/full is not configured"})
    if svc.get("PrivateTmp", "").strip().lower() not in {"true", "yes", "1"}:
        findings.append({"rule": "systemd-missing-private-tmp", "severity": "low", "target": "Service", "message": "PrivateTmp=true is not set"})

    passed = len(findings) == 0
    return (0 if passed else 1), {
        "passed": passed,
        "format": "systemd",
        "path": str(path),
        "finding_count": len(findings),
        "findings": findings,
        "issues": [f["message"] for f in findings],
    }


def _parse_compose_services(text: str) -> dict[str, str]:
    """Extract raw block text per service under top-level `services:`."""
    services: dict[str, list[str]] = {}
    in_services = False
    services_indent = -1
    current_svc: str | None = None
    svc_indent = -1

    for raw in text.splitlines():
        cleaned = _strip_yaml_comment(raw)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        stripped = cleaned.strip()

        if not in_services:
            if stripped == "services:":
                in_services = True
                services_indent = indent
            continue

        if indent <= services_indent:
            break

        if current_svc is None or indent <= svc_indent:
            if stripped.endswith(":") and not stripped.startswith("-"):
                current_svc = stripped[:-1].strip().strip("'\"")
                svc_indent = indent
                services[current_svc] = []
            continue

        services[current_svc].append(cleaned)

    return {name: "\n".join(lines) for name, lines in services.items()}


def run_compose_lint(target: Path) -> tuple[int, dict[str, Any]]:
    """Lint Docker Compose or systemd unit files for container/service hardening."""
    if not target.exists():
        return 2, {"passed": False, "path": str(target), "issues": [f"File not found: {target}"], "findings": []}

    text = target.read_text(encoding="utf-8", errors="replace")
    if target.suffix.lower() == ".service" or "[Service]" in text:
        return _lint_systemd_unit(text, target)

    services = _parse_compose_services(text)
    findings: list[dict[str, str]] = []

    for name, block in services.items():
        img_match = re.search(r"^\s+image:\s*['\"]?([^\s'\"]+)['\"]?", block, re.MULTILINE)
        if img_match:
            image = img_match.group(1)
            last_part = image.rsplit("/", 1)[-1]
            if image.endswith(":latest") or (":" not in last_part and "@sha256:" not in image):
                findings.append({"rule": "compose-latest-tag", "severity": "medium", "target": name, "message": f"Service '{name}' uses :latest or untagged image '{image}'"})

        has_memory = bool(
            re.search(r"^\s+mem_limit\s*:", block, re.MULTILINE)
            or (re.search(r"^\s+limits\s*:", block, re.MULTILINE) and re.search(r"^\s+memory\s*:", block, re.MULTILINE))
        )
        if not has_memory:
            findings.append({"rule": "compose-missing-memory-limit", "severity": "medium", "target": name, "message": f"Service '{name}' lacks mem_limit or deploy.resources.limits.memory"})

        if not re.search(r"no-new-privileges\s*:\s*true", block):
            findings.append({"rule": "compose-missing-no-new-privileges", "severity": "high", "target": name, "message": f"Service '{name}' lacks security_opt: no-new-privileges:true"})

        user_match = re.search(r"^\s+user:\s*['\"]?([^\s'\"]+)['\"]?", block, re.MULTILINE)
        if not user_match or user_match.group(1).lower() in {"root", "0", "0:0"}:
            findings.append({"rule": "compose-root-user", "severity": "high", "target": name, "message": f"Service '{name}' runs as root or omits non-root user:"})

        if not re.search(r"^\s+healthcheck\s*:", block, re.MULTILINE):
            findings.append({"rule": "compose-missing-healthcheck", "severity": "low", "target": name, "message": f"Service '{name}' lacks a healthcheck"})

        if re.search(r"^\s+privileged\s*:\s*true\b", block, re.MULTILINE):
            findings.append({"rule": "compose-privileged", "severity": "critical", "target": name, "message": f"Service '{name}' sets privileged: true"})

    passed = len(findings) == 0
    return (0 if passed else 1), {
        "passed": passed,
        "format": "docker-compose",
        "path": str(target),
        "services_checked": list(services.keys()),
        "finding_count": len(findings),
        "findings": findings,
        "issues": [f["message"] for f in findings],
    }


def _normalize_models_url(url: str) -> tuple[str, str]:
    clean = url.rstrip("/")
    if clean.endswith("/v1/models"):
        return clean[:-len("/v1/models")], clean
    if clean.endswith("/v1"):
        return clean[:-len("/v1")], f"{clean}/models"
    return clean, f"{clean}/v1/models"


def run_llm_probe(
    url: str,
    timeout: float = 3.0,
    model: str | None = None,
    probe_chat: bool = False,
    api_key: str | None = None,
    opener: Callable[..., Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Probe an OpenAI-compatible /v1/models endpoint and measure latency/TTFT."""
    http_open = opener or urllib.request.urlopen
    base_url, models_url = _normalize_models_url(url)
    headers = {"Accept": "application/json"}
    token = api_key or os.environ.get("OPENAI_API_KEY")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    start = time.perf_counter()
    req = urllib.request.Request(models_url, headers=headers, method="GET")
    try:
        with http_open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            ttft_ms = round((time.perf_counter() - start) * 1000, 2)
            raw = resp.read().decode("utf-8", errors="replace")
            total_ms = round((time.perf_counter() - start) * 1000, 2)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return 1, {
            "passed": False,
            "healthy": False,
            "url": models_url,
            "error": str(exc),
            "models": [],
            "model_count": 0,
        }

    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return 1, {
            "passed": False,
            "healthy": False,
            "url": models_url,
            "status": status,
            "error": "Invalid JSON from /v1/models",
            "models": [],
            "model_count": 0,
        }

    models = [str(item.get("id")) for item in data.get("data", []) if isinstance(item, dict) and item.get("id")]
    healthy = 200 <= status < 400
    chat_ttft_ms: float | None = None

    if healthy and (probe_chat or model):
        target_model = model or (models[0] if models else "default")
        chat_url = f"{base_url}/v1/chat/completions"
        payload = json.dumps({
            "model": target_model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
            "stream": True,
        }).encode("utf-8")
        chat_headers = {**headers, "Content-Type": "application/json"}
        chat_req = urllib.request.Request(chat_url, data=payload, headers=chat_headers, method="POST")
        chat_start = time.perf_counter()
        try:
            with http_open(chat_req, timeout=timeout) as chat_resp:
                if hasattr(chat_resp, "readline"):
                    _ = chat_resp.readline()
                else:
                    _ = chat_resp.read(64)
                chat_ttft_ms = round((time.perf_counter() - chat_start) * 1000, 2)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return 1, {
                "passed": False,
                "healthy": False,
                "url": models_url,
                "status": status,
                "models": models,
                "model_count": len(models),
                "models_latency_ms": total_ms,
                "ttft_ms": ttft_ms,
                "error": f"Chat TTFT probe failed: {exc}",
            }

    return (0 if healthy else 1), {
        "passed": healthy,
        "healthy": healthy,
        "url": models_url,
        "status": status,
        "models": models,
        "model_count": len(models),
        "models_latency_ms": total_ms,
        "ttft_ms": chat_ttft_ms if chat_ttft_ms is not None else ttft_ms,
    }


def _emit(code: int, payload: dict[str, Any], as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        status = "PASS" if payload.get("passed") else "FAIL"
        print(f"{status}: {json.dumps(payload)}")
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="atlas", description="Atlas runtime, env, service health, and budget CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sb = sub.add_parser("sandbox-check", help="Check container/sandbox and core runtime readiness")
    p_sb.add_argument("--strict", action="store_true", help="Require running Docker daemon")
    p_sb.add_argument("--json", action="store_true", help="Output JSON report")

    p_env = sub.add_parser("env-doctor", help="Check .gitignore, .env drift, and required env vars")
    p_env.add_argument("path", nargs="?", default=".", help="Project root directory (default: .)")
    p_env.add_argument("--require", default="", help="Comma-separated required env var names")
    p_env.add_argument("--check-doppler", action="store_true", help="Verify doppler CLI is installed")
    p_env.add_argument("--json", action="store_true", help="Output JSON report")

    p_srv = sub.add_parser("service-health", help="Probe HTTP URLs, TCP ports, or local-llm preset")
    p_srv.add_argument("--url", action="append", default=[], help="HTTP health URL to probe")
    p_srv.add_argument("--port", action="append", default=[], help="host:port or port to probe")
    p_srv.add_argument("--preset", choices=["local-llm"], help="Probe standard local LLM ports")
    p_srv.add_argument("--timeout", type=float, default=2.0, help="Probe timeout in seconds")
    p_srv.add_argument("--json", action="store_true", help="Output JSON report")

    p_bgt = sub.add_parser("budget-check", help="Check CPU, disk, RAM, and optional LLM model headroom")
    p_bgt.add_argument("path", nargs="?", default=".", help="Path for disk check (default: .)")
    p_bgt.add_argument("--min-disk-gb", type=float, default=1.0, help="Minimum free disk in GB")
    p_bgt.add_argument("--min-ram-gb", type=float, default=0.0, help="Minimum available RAM in GB")
    p_bgt.add_argument("--model-gb", type=float, default=0.0, help="Model weight size in GB (+20% KV headroom)")
    p_bgt.add_argument("--json", action="store_true", help="Output JSON report")

    p_cmp = sub.add_parser("compose-lint", help="Lint Docker Compose or systemd unit files for hardening")
    p_cmp.add_argument("file", help="Path to docker-compose.yml or .service file")
    p_cmp.add_argument("--json", action="store_true", help="Output JSON report")

    p_llm = sub.add_parser("llm-probe", help="Probe OpenAI-compatible /v1/models and latency/TTFT")
    p_llm.add_argument("url", help="Base URL or /v1/models URL")
    p_llm.add_argument("--timeout", type=float, default=3.0, help="Request timeout in seconds")
    p_llm.add_argument("--model", default=None, help="Optional model ID for streaming chat TTFT probe")
    p_llm.add_argument("--probe-chat", action="store_true", help="Also probe /v1/chat/completions for streaming TTFT")
    p_llm.add_argument("--api-key", default=None, help="Bearer API key (defaults to OPENAI_API_KEY)")
    p_llm.add_argument("--json", action="store_true", help="Output JSON report")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "sandbox-check":
        code, payload = run_sandbox_check(strict=args.strict)
        return _emit(code, payload, args.json)
    if args.command == "env-doctor":
        req = [v.strip() for v in args.require.split(",") if v.strip()]
        code, payload = run_env_doctor(Path(args.path), required_vars=req, check_doppler=args.check_doppler)
        return _emit(code, payload, args.json)
    if args.command == "service-health":
        code, payload = run_service_health(urls=args.url, ports=args.port, preset=args.preset, timeout=args.timeout)
        return _emit(code, payload, args.json)
    if args.command == "budget-check":
        code, payload = run_budget_check(
            Path(args.path),
            min_disk_gb=args.min_disk_gb,
            min_ram_gb=args.min_ram_gb,
            model_gb=args.model_gb,
        )
        return _emit(code, payload, args.json)
    if args.command == "compose-lint":
        code, payload = run_compose_lint(Path(args.file))
        return _emit(code, payload, args.json)
    if args.command == "llm-probe":
        code, payload = run_llm_probe(
            args.url,
            timeout=args.timeout,
            model=args.model,
            probe_chat=args.probe_chat,
            api_key=args.api_key,
        )
        return _emit(code, payload, args.json)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
