---
name: build
description: Use when production code changes — executing an approved plan or fixing a bug, or on a request to implement a plan or fix.
---

# Build

Outcome: every plan step ticked, the gate green, the slice working in the running app.

Gate: `(cd backend && .venv/bin/ruff check . && .venv/bin/python -m pytest -q) && (cd frontend && npm run lint && npm run typecheck)`

1. Ask once whether per-step commits are pre-approved.
2. Per step: write the test, see it fail, make it pass. Agent behaviour is tested by monkeypatching the model and site calls, as `backend/tests/test_api.py` does; tests never call a live LLM or paid API.
3. A failure → find the root cause first; the fix starts with a test that fails on the bug.
4. A deviation → record it in the plan's "Deviations" first; one that changes an owner decision goes to the owner before code.
5. Run the gate, then start the app and walk the slice with one real model call. UI changed → also `cd frontend && npm run test:e2e` against the running app.

Done: gate output pasted, the walk described. Next: `/review`.
