# Spec: framework conditions in the backend judge

Status: draft, debated, awaiting owner approval · Branch: `feat/judge-conditions`, cut from
`origin/compliance-checks-and-taste` (PR #2, open) · Plan: `docs/plan/2026-11-27-judge-conditions.md`

## Problem

`docs/flagging-framework.md` (read-only here) names the conditions that make a vendor Yellow or Red.
PR #2 already moved the framework's *words* into `prompts/judge.md` ("How we judge": exact product,
core promise, advisory / conditional / blocking impact, Green is earned, absence only where presence is
required, statements against interest, ownership churn). But nothing in code enforces them: the judge
returns no impact or condition per reason, `guard()` and `reconcile()` still decide from signal counts
and the 0–100 rubric, and the majority vote (`judge.py`, `votes = [reconcile(guard(item.label, usable),
rubric) …]`) only aggregates those.

A desk review of the 40 labelled cases (`data/hackathon_40_solutions_commented (1).csv`) against
`main` found ~11 calls that rest on the LLM alone. PR #2's prompt may fix some of them; the code gaps
remain:

| Pattern | Cases | Code gap |
|---|---|---|
| Big vendor, Yellow only for naming/licence | 2, 18, 27, 9 | Rubric says green; nothing in code pushes SOLID → CAUTION |
| Portfolio only hard to navigate (Green) | 26 | Same shape as 9; no rule in code separates them |
| No accountable company | 21, 35 | The "no register entry" signal (`verify.py` `unverified()`, T0 `unverified`, empty quote) fails `source_holds` (`evidence.py:27-34`), is added to `excluded` (`pipeline.py` prove node), and the re-judge runs without it; with the substance negative gone, `guard()` can demote HOLLOW. PR #2's legal-notice check covers only DACH / German-language sites (`comply.py` `expects_notice`); both cases are English |
| One-founder product for regulated use | 10 | Combined blocker exists only in prose; `guard()` can demote |
| Partner badges as customer logos | 11 | Red only if verify returns `contradicted` |

Copying two framework rules would make things *worse* (Green bar of substance + continuity at E2 hurts
13 and 37; the blocking evidence minimum turns 20 AnyDesk Yellow). They are not adopted.

## Users and outcome

- Stackgini judges score the submission; a reader acts on the report.
- Outcome: the prompt's impact rules become enforced in code for the fragile calls, and no call that
  works on this branch today regresses.
- Success, measured against a baseline taken **on this branch before any change** (PR #2 changes the
  judge, so `main` is not the baseline):
  - `flask evaluate` on all 40: agreement not lower; "Solid marked HOLLOW" and "Hollow marked SOLID"
    not higher.
  - `flask stability --only 2,9,10,11,18,21,26,27,35` (default 3 runs): the number of these ids
    whose majority colour equals the CSV's expected `overall` improves or holds. `stability` reports
    only run-to-run agreement, so the comparison with the expected label is done by hand from its
    report.
  - Both sides run on Claude through Claude Code (`CLAUDE_CODE_OAUTH_TOKEN` in `backend/.env`,
    default model `claude-opus-5-5`, `NEBIUS_API_KEY` off) with the same `CASE_TIME_LIMIT`,
    recorded with the reports.
  - Labels are judge data, not ground truth: a miss whose reasons hold up (e.g. 19 Planview Vantage as
    Yellow) is reviewed, not auto-counted as a failure.

## Decisions (argued with the owner, revised after debate)

1. **Authority stays with judge + guard + vote; conditions feed the guard.** Rejected: replacing
   everything with framework §8 (brings the two harmful rules), and a shadow-only §8 verdict (changes
   no outcome).
2. **The LLM tags a condition; code derives impact.** Each `JudgedReason` gains `condition`, one of the
   framework §6 keys or `none`; `Reason.condition` defaults to `"none"` so saved `run.json` files still
   load (`Run.model_validate_json` in `runs.py` and `app.py`). Impact is a fixed lookup, never chosen
   by the LLM:
   - blocking: `core_promise_failure`, `deception`, `unacceptable_exposure`, `no_viable_lifecycle`,
     `no_accountable_party`, `assurance_mismatch`
   - conditional: `superseded`, `licence_ambiguity`, `unmitigated_incident`, `continuity_risk`,
     `capacity_gap`, `enterprise_gap`, `unconfirmed_exposure`, `material_gap`
   - advisory: `none`
3. **Strength bar.** A tagged reason counts only when it counts against the vendor (direction −1; a
   mis-tagged green reason never pushes), survives `prove()`, and its signal is one of:
   - T1+ with status `confirmed` or `contradicted`, and not a `coverage` signal (PR #2's "nothing
     found" marker);
   - a T0 `observed` signal with `claim_id` set and direction −1: the vendor's own text admitting a
     limit (statement against interest, `verify.py` `stated()`). Look-step visual concerns
     (`finding_id` set, `verify.py` `observed()`, e.g. "dated site") never meet the bar, so a loose
     `continuity_risk` on Postfix-style sites changes nothing;
   - for blocking conditions only, an accepted absence (decision 6).
4. **Conditional pushes SOLID → CAUTION** when a tagged reason meets the bar. Rejected: any proven
   reason (risks the open-source Greens), and a two-key whitelist (too narrow).
5. **Blocking only *keeps* HOLLOW; it never raises a label.** A tagged blocking reason meeting the bar
   restores the chosen vote's raw HOLLOW after `guard()` **and `reconcile()`** have run (`score.py`: a
   two-level gap otherwise turns HOLLOW into CAUTION when the rubric says green). Neither function
   changes; the settle step (decision 7) overrides both. `assurance_mismatch` needs at least two qualifying reasons tagged with it (the
   framework's combined-blocker parts). No tag ever upgrades CAUTION or SOLID: we are not sure the LLM
   tags `deception` tightly, and a wrong Red is the second-costliest error.
6. **Accepted absences** (framework §7: only where presence is required):
   - PR #2's compliance gaps "no legal notice" and "no privacy policy" (`comply.py` `legal_facts`, T0
     `observed`, kind `probe`). They already survive `prove()` (their quote is in the stored check
     record) and are skipped when the page came from the archive. No change needed beyond counting
     them under decision 3.
   - The register absence from `verify.py` `unverified()` ("No company register entry was found",
     only when the vendor claims no entity: with a claim, the claim branch runs instead). It is made
     provable the way `comply.py` does it: when the register search returned results (`links`
     non-empty) **and every link is on a register domain** (`REGISTERS`; the ladder's third step
     searches the open web, `recipes.py:215`, and does not count) and none showed an entity, verify stores
     a check record in `ctx.store` and gives the signal a `probe` source quoting
     `"no register entry"`, so the existing `source_holds` passes it unchanged. A skipped or failed
     Tavily call returns no results (`services/tavily.py`), so it never reads as "no company". Also
     required: `profile.legal_name` empty and the read not `degraded` (a failed read model call leaves
     an empty profile, `read.py`). `page.via_archive` is not needed: the register search is off-site.
   - Accepted absences are identified explicitly: a negative signal with a `probe` source whose quote
     is one of `"no legal notice"`, `"no privacy policy"`, `"no register entry"`.
   - They count only for `no_accountable_party` and `assurance_mismatch`, the two conditions where
     presence is required (framework §6, §7); an absence tagged `deception` or any other key does not
     qualify.
   - Any address, founding-year or legal-entity claim on the site sends the register task down the
     claim branch (`recipes.py:199-208`), so for 21 and 35 the register absence fires only when the
     site states none of those.
   - Not accepted: "no certification" (presence is not required by the framework).
7. **The label is settled once, after `prove()`, on the chosen vote.** `judge()` already picks
   `output`, the first vote matching the majority (or the first vote when the majority falls back to
   CAUTION with no CAUTION vote), and builds reasons from it. It also keeps that
   output's raw LLM label on the verdict (new field). The prove node then:
   1. takes the verdict's current (voted, guarded, reconciled) label;
   2. if a qualifying blocking reason exists and the raw label was HOLLOW, restores HOLLOW;
   3. else if the label is SOLID and a qualifying conditional reason exists, sets CAUTION.
   Guard's strong-positive count still uses all signals. Provisional (rubric fallback) verdicts carry
   no tags and pass through unchanged; a model-judged verdict marked provisional for a degraded read is
   settled like any other. The re-judge loop and `needs_rejudge` are unchanged; keeping register
   absences alive will make re-judging fire less often, which the before/after runs measure.
8. **Prompt: add only the key table.** "How we judge" step 3 already defines the three impacts in
   prose. Add under it one table of the 14 keys, each with a one-line meaning taken from framework §6,
   and the instruction to set `condition` on every yellow and red reason (`none` when advisory). The
   `assurance_mismatch` line names its parts (framework §6: privacy policy, identifiable entity or
   team, confirming customer) and says to tag each missing part as its own reason, since code needs
   two. No new rules.
9. **Conditions stay internal** (framework §10): stored on `Reason`, not displayed in the UI or written
   to the sheet (the sheet lists its columns explicitly). `evaluate` prints them on misses from
   `run.verdict.reasons`, not from `verdict_record()`, which also feeds the analyze JSON. The field
   still reaches the frontend in the run JSON; the TS `Reason` type ignores it.

## Agent change

- **Tools:** none added. The judge's structured Claude call (and the two re-votes) gain one field per
  reason.
- **May touch:** `models.py` (`Reason.condition`, `Verdict.raw_label`), `agent/judge.py`
  (`JudgedReason`, `settle`), `agent/score.py` (condition → impact lookup), `agent/verify.py`
  (provable register absence), `agent/pipeline.py` (settle in the prove node, pass `degraded` to
  verify), `prompts/judge.md`, `app.py` (`evaluate` printout), tests. `guard`, `reconcile` and
  `source_holds` stay unchanged.
- **Remembers:** nothing new across runs; condition and raw label are part of the stored trace.
- **Tests without a live model** (`tests/test_rules.py`, fixture signals in the exact shapes
  `verify.py` and `comply.py` produce):
  1. Proven `licence_ambiguity` on a T2 confirmed signal turns SOLID → CAUTION (Copilot pattern).
  2. No condition, many positives: SOLID stays (ManageEngine pattern).
  3. `continuity_risk` on an unverified T0 signal, on a look-step `observed` concern, and on a
     `coverage` signal: SOLID stays (Postfix pattern).
  4. `no_accountable_party` on the `unverified()` register signal with a register check holding
     results: HOLLOW kept. With no register results, a `legal_name`, or a degraded read: the signal
     keeps today's unquoted shape, `prove()` drops it, and guard behaves as today.
  5. `no_accountable_party` on a comply "no legal notice" signal: HOLLOW kept.
  6. `assurance_mismatch` on two qualifying reasons keeps HOLLOW; on one, it does not.
  7. A proven blocker keeps HOLLOW when the rubric says green (reconcile exemption).
  8. A blocking tag on a verdict whose raw label was CAUTION leaves it CAUTION (no upgrade).
  9. Existing guard, reconcile, majority-vote and lifecycle tests pass unchanged.

No UI change.

## Slices (each ends demoable)

1. **Baseline, then tag only:** `flask evaluate` (40) and `flask stability` (fragile ids) on this
   branch first; then the condition field, raw label, prompt table; `evaluate` prints conditions. No
   label changes. Demo: `--only 2,26,21` shows the tags.
2. **Conditional push after prove** (decisions 3, 4, 7) with tests 1–3. Demo: `--only 2,9,18,26,27`.
3. **Blocking keep and absences, then the after run** (decisions 5, 6) with tests 4–8; then
   `evaluate` and `stability` again, compared with slice 1's baseline against the success bar. Demo:
   `--only 10,11,21,35`.

## Out of scope (not sure enough to change)

- Realigning evidence tiers to the framework (registers T3, community T1): re-weights every score; no
  evidence it fixes a miss.
- Making the failed-run fallback always Yellow: today's provisional label can be a correct Red (end of
  life cap).
- The framework's Green bar and blocking evidence minimum (see Problem).
- "No certification" as an absence, and `enterprise_gap` from absence.
- Widening PR #2's legal-notice check beyond DACH / German-language sites.
- Tags on the losing votes; coverage / decision-critical dimensions; a numeric rule replacing the
  rubric; UI display of conditions.
- Editing `docs/flagging-framework.md`.

## Open questions

- PR #2 is still open. If review changes `judge()`'s vote selection, `comply.py`'s legal checks or the
  prove node, this spec is re-checked against the merged version before `/plan`.
- Cost of the before/after runs (two `evaluate` + two `stability` passes over 9 ids × 3); the owner may
  trim them to a smaller id set.

## Debate record

Reviewer: one fresh subagent, given only the spec, the request and the framework, against `main`.
Every finding was re-checked against the code before applying, then the spec was re-based onto PR #2
on the owner's instruction and re-checked against that code.

Settled (applied above):
- The bar excluded the absence signal it was meant to rescue (register signal is T0 `unverified`) →
  bar now admits accepted absences.
- A "finished" register check does not prove a search ran (Tavily skip/error returns `[]`) → requires
  non-empty check sources.
- `ReadResult.degraded` only marks a failed read model call → first replaced by `page.via_archive`;
  after re-basing, decision 6 uses `degraded` again, for the one thing it does mark (a failed read
  leaves an empty `legal_name`).
- The Problem row for 21/35 named the wrong path → it now names exclude + re-judge.
- A post-prove settle could not restore a HOLLOW that guard had already demoted → keep the chosen
  vote's raw label; settle once.
- `reconcile()` would still demote a proven HOLLOW → explicit exemption + test 7.
- Look-step concerns are T0 `observed` and would pass the bar → bar limited to `claim_id` signals +
  test 3.
- The prompt already holds the boundary and impact lines (more so after PR #2); the invented renames
  rule went beyond §6 → only the key table is added.
- Printing via `verdict_record()` would leak conditions into the analyze JSON; a field without a
  default breaks saved runs → decision 9 + default.
- The compliance (certification) absence exceeds framework §7 → dropped.
- One run per side is too noisy; `flask stability` exists → added to the success bar.
- "Can prove reach the checks?" → yes, `ctx.handle.run.checks`.
- Unmerged PR #2 touches the same code → owner chose to branch from it; spec re-based (votes, coverage
  signals, comply absences, baseline on this branch).

Plan debate (second reviewer, over the three plans; spec items applied here):
- The register ladder's third step is an open-web search → only all-register-domain results count.
- `assurance_mismatch` needs two tags but the prompt never asked for two → its table line names the
  parts.
- A mis-tagged green reason could push SOLID → CAUTION → reasons must have direction −1.
- Absences counted for every blocking key → only `no_accountable_party` and `assurance_mismatch`.
- Address / founding-year claims also switch off the register absence → stated in decision 6.
- `stability` does not compare with expected labels → by-hand comparison; same model and settings
  on both sides.

Rejected: none.

Open: none blocking; see Open questions.
