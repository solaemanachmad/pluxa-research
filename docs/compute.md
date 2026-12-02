# Compute orchestration

This prototype is intentionally in-memory and mock-only. It does not replace
the existing experiment queue or expose a production MCP endpoint.

Provider contracts: resources, submit, status, cancel, collect.
Scheduler selects compatible accelerators by available capacity, with stable
name-based tie breaking. No capacity returns None; callers must retain jobs.

Next: persistent job and attempt records, transactional claims, lease expiry,
idempotency across restarts, approval, and real PC/Kaggle adapters.
Provider calls need bounded timeouts and reconciliation after uncertain submit.
Mock metrics are synthetic and must never be recorded as scientific evidence.

Validate with:
    python -m unittest discover -s tests -p test_compute.py -v

Do not deploy this prototype as a production scheduler.
