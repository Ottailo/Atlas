---
name: local-llm-ops
description: Probe OpenAI-compatible /v1/models endpoints, measure TTFT, and calculate RAM/VRAM + KV-cache headroom budgets.
---

# Local LLM Ops Skill

## Workflow
1. Probe a local or remote OpenAI-compatible endpoint:
   ```bash
   python pipelines/probe_llm.py --url http://127.0.0.1:11434/v1
   ```
2. Check host RAM/CPU/disk headroom before loading large weights:
   ```bash
   python atlas.py budget-check
   ```
