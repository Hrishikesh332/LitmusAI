---
name: spec
description: Use when a feature, change or screen is not yet designed, before any plan or code, or on a request to design something.
---

# Spec

Outcome: `docs/spec/YYYY-MM-DD-<topic>.md` on a new `<type>/<topic>` branch, approved by the owner. No plan, no code.

Trivial fix → propose `/build` instead.

1. Read `README.md` and trace the code the topic would change. Explore code with `graphify query "<question>"` first (also `graphify explain "<X>"`, `graphify path "<A>" "<B>"`); read raw files only for lines the graph located.
2. Ask the owner one question at a time: user, problem, outcome, out of scope. Then each design decision as 2–3 options with a recommendation.
3. Agent change → name its tools, what each may touch, what it remembers, and how tests cover it without a live model.
4. UI change → list every affected screen and its empty, loading, error and success states.
5. Run `/debate` on the spec. Apply what survives.

Done: decisions argued, open questions listed, slices ordered so each ends demoable. Next: owner approves → `/plan`.
