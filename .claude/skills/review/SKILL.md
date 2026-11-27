---
name: review
description: Use when a build is green, before telling the owner a branch is done, or on a request to review or clean up a branch.
---

# Review

Outcome: a findings list (each fixed, or rejected with why), the gate green, handed to the owner.

1. Review `git diff main...HEAD` plus uncommitted changes (graph first for surrounding code, as in `/spec`): is every spec and plan requirement built, and nothing extra?
2. Cut bloat: speculative abstraction, unused code, duplicate tests, swallowed errors, debug leftovers, comments that only restate the code.
3. User input, external APIs, agent tools, secrets or shell commands touched → check validation, secret exposure, injection, and fetched content steering a tool call.
4. Run `/debate` on the diff and findings. Fix what survives; a behaviour fix starts with a failing test.
5. Run the gate (see `/build`).

Done: the owner has `git diff --stat main...HEAD`, the findings, and how to run it. Next: owner tries it → `/ship`.
