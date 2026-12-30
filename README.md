# Atlas

Runtime, container hardening, and local LLM endpoint verification CLI.

## What It Does

* `sandbox-check`: Verifies workspace isolation, writable temp paths, and boundary assumptions.
* `env-doctor`: Checks installed runtimes, required CLI binaries, and environment readiness without leaking secret values.
* `service-health`: Probes local HTTP services and ports with bounded timeouts.
* `budget-check`: Validates directory size, artifact counts, and resource limits.
* `compose-lint`: Audits Docker Compose files (including localhost port binds) and systemd unit configs for memory limits, `no-new-privileges`, non-root users, healthchecks, and pinned image tags.
* `dockerfile-lint`: Audits Dockerfiles for pinned base images, non-root `USER`, secret-free `ENV`/`ARG`, `apt-get` cleanup, and `HEALTHCHECK`.
* `gha-lint`: Audits `.github/workflows/*.yml` for explicit `permissions:`, `timeout-minutes:`, pinned action refs, and `${{ github.event.* }}` injection.
* `llm-probe`: Tests OpenAI-compatible `/v1/models` and chat completion endpoints for availability and response latency.

## Usage

```bash
python atlas.py env-doctor
python atlas.py compose-lint ./docker-compose.yml
python atlas.py llm-probe http://127.0.0.1:20129/v1 --timeout 5
```

## Tests

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```
