# CLAUDE.md — Atlas DevOps, Sandbox & Local LLM Ops Studio

Read [AGENTS.md](AGENTS.md) and [docs/TOOLS.md](docs/TOOLS.md) before modifying Dockerfiles, Compose stacks, systemd units, or LLM endpoints.

- Run `python setup/install.py --check` to inspect runtime binaries and GPU availability.
- Run `python pipelines/preflight.py <dir>` to lint Dockerfiles, Compose files, and systemd units via `atlas.py`.
