---
name: container-hardening
description: Lint and scaffold non-root Dockerfiles, localhost-bound Docker Compose files, and hardened systemd units with Atlas.
---

# Container Hardening Skill

## Workflow
1. Start from `templates/dockerfile/Dockerfile.python`, `templates/compose/docker-compose.yml`, or `templates/systemd/app.service`.
2. Run full preflight verification:
   ```bash
   python pipelines/preflight.py templates
   ```
