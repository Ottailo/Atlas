# AGENTS.md — Atlas DevOps, Sandbox & Local LLM Ops Studio

You are working inside **Atlas**, a container hardening, sandbox readiness, service observability, and local LLM probing studio.

## Golden Rules

1. **Start with `core` (`python setup/install.py core`).** Verify local Docker, Python, Git, and SSH readiness first.
2. **Enforce non-root, pinned images, and localhost bindings.** Use `templates/` as baselines and run `python pipelines/preflight.py templates` before deploying.
3. **Never commit `.env` files or secrets.** Run `python atlas.py env-doctor` to check `.gitignore` and `.env` drift.

## Task-to-Tool Routing

| What you need | Primary Tool(s) | Skill |
| --- | --- | --- |
| Hardened Dockerfile, Compose & systemd | `templates/`, `pipelines/preflight.py` | `skills/container-hardening/SKILL.md` |
| Local LLM `/v1/models` & memory budget probe | `pipelines/probe_llm.py`, `atlas.py budget-check` | `skills/local-llm-ops/SKILL.md` |
| HTTP liveness/readiness & TCP health | `atlas.py service-health` | `skills/service-observability/SKILL.md` |
