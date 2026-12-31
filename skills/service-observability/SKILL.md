---
name: service-observability
description: Verify HTTP liveness/readiness endpoints, TCP ports, and environment hygiene with Atlas.
---

# Service Observability Skill

## Workflow
1. Check `.gitignore` and `.env` drift:
   ```bash
   python atlas.py env-doctor
   ```
2. Probe service health and readiness:
   ```bash
   python atlas.py service-health --url http://127.0.0.1:8000/health
   ```
