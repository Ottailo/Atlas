# Atlas

DevOps, container hardening, sandbox readiness, observability, and local LLM ops studio — wired with deterministic infrastructure gates (`atlas.py`).

## Quickstart

```bash
python setup/install.py --check
python setup/install.py core
```

## Deterministic Gates

* `sandbox-check`, `env-doctor`, `service-health`, `budget-check`, `compose-lint`, `dockerfile-lint`, `gha-lint`, `llm-probe`.

## Tests

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```
