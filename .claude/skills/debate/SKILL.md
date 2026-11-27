---
name: debate
description: Use when a spec, plan or review ledger is drafted and must be challenged before it reaches the owner.
---

# Debate

Give one fresh subagent only the artifact, the owner's request, and the spec or plan it answers to — never this session's reasoning — plus the rule: Explore code with `graphify query "<question>"` first (also `graphify explain "<X>"`, `graphify path "<A>" "<B>"`); read raw files only for lines the graph located. Its job: find what is wrong, missing, ambiguous, beyond the ask, or rebuilt where the repo already has it. No subagent tool → do it yourself from a fresh re-read and label it "self-debate".

Each finding needs: claim, evidence (path:line, quote or command output), concrete fix. Drop findings without evidence. Verify each yourself before applying.

Done: a record at the end of the artifact (in chat for a review) — settled, rejected (why), open (options + recommendation). Only open items go to the owner.
