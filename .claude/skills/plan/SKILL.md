---
name: plan
description: Use when a spec is approved, or the owner approved skipping it, and the work needs an executable plan before code, or on a request to plan an approved change.
---

# Plan

Outcome: `docs/plan/YYYY-MM-DD-<topic>.md` on the spec's branch, approved by the owner, executable with no other context. One plan per slice.

1. Check every claim the spec makes against the code (graph first, as in `/spec`). Report any mismatch to the owner before writing.
2. New dependency or external API → name it, why, and the version or endpoint checked against its docs today.
3. Write the steps: each names its files, its test, the command that proves it, and a checkable done criterion.
4. Run `/debate` on the plan. Apply what survives.

Done: every spec requirement maps to a step; an empty "Deviations" section. Next: owner approves → `/build`.
