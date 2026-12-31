<p align="center">
  <img src="assets/banner.svg" alt="Atlas DevOps Studio Banner" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-2.0.0-06b6d4?style=flat-square" alt="Version 2.0.0" />
  <img src="https://img.shields.io/badge/tier-build--studio-22d3ee?style=flat-square" alt="Build Studio" />
  <img src="https://img.shields.io/badge/license-MIT-10b981?style=flat-square" alt="MIT License" />
</p>

# Atlas

**Container hardening, observability, and local LLM ops — checked before you touch production.**

Shipping a `FROM python:latest` container running as `root` with `0.0.0.0` ports exposed and `.env` drifting in git is how small deploys turn into long nights. **Atlas** bundles hardened starter templates (`Dockerfile.python`, `docker-compose.yml`, `app.service`), cross-platform preflight pipelines, and live `/v1/models` + host budget probes.

```mermaid
flowchart LR
  T[templates/ Dockerfile + Compose + systemd] --> P[pipelines/preflight.py]
  P -->|dockerfile-lint + compose-lint| H[atlas.py service-health + env-doctor]
  H --> LLM[pipelines/probe_llm.py]
```

## Quickstart

```bash
git clone https://github.com/Ottailo/Atlas.git
cd Atlas
python setup/install.py --check
python setup/install.py core
```

## Deterministic Gates (`atlas.py`)

* `dockerfile-lint`: Enforces non-root `USER`, pinned base tags/digests, `HEALTHCHECK`, and zero secrets in `ENV`.
* `compose-lint`: Checks Docker Compose and systemd units for localhost-only port binds, `no-new-privileges`, and memory limits.
* `gha-lint`: Audits GitHub Actions workflows for pinned action SHAs, `permissions`, timeouts, and script injection.
* `env-doctor` / `sandbox-check` / `service-health`: Verifies `.gitignore`, `.env` drift, container runtimes, and HTTP/TCP readiness.
* `budget-check` / `llm-probe`: Measures host RAM/disk headroom and probes OpenAI-compatible `/v1/models` latency.

## Works Anywhere

Runs on stdlib Python across Windows, macOS, and Linux ARM/x64. Clone into `~/Downloads/Atlas` or any server path and run immediately.

## Tests

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```
