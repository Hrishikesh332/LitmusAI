# Plan: framework conditions in the backend judge

Spec: `docs/spec/2026-11-27-judge-conditions.md`, all slices and decisions 2–9.
Branch: `feat/judge-conditions` (cut from `origin/compliance-checks-and-taste`).
Run everything from `backend/`. Tests: `.venv/bin/python -m pytest -q` (67 pass at start).
Lint: `.venv/bin/ruff check .` (1 pre-existing error, `agent/judge.py:317` B905, fixed in step 5).
CLI: `.venv/bin/flask --app app <command>`.

No new dependency or external API.

The steps run in order in three phases, one per spec slice; each phase ends with a demo.

## Phase A: baseline, then condition tags (no label change) — spec slice 1

0. **Run budget and clean settings (owner gate).**
   - The owner approves the run budget (2 × 40 `evaluate` + 2 × 9 ids × 3 `stability`, in steps 1
     and 16) or names a trimmed id set.
   - Model: Claude through Claude Code only. `backend/.env` has `CLAUDE_CODE_OAUTH_TOKEN` set,
     no `MODEL` line (default `claude-opus-5-5`), and `NEBIUS_API_KEY` commented out. Record the model
     and `CASE_TIME_LIMIT` in "Baseline" below; step 16 must use the same values.
   - Done: approval and settings are written in "Baseline"; `git status --short backend` shows no
     code changes.

1. **Baseline runs (no code change).**
   - Commands:
     `.venv/bin/flask --app app evaluate "../data/hackathon_40_solutions_commented (1).csv"`
     `.venv/bin/flask --app app stability "../data/hackathon_40_solutions_commented (1).csv" --only 2,9,10,11,18,21,26,27,35`
     (check `stability`'s argument form with `--help` first; it is defined next to `evaluate` in
     `app.py`).
   - Done: both reports exist under `data/eval/`; their paths and the printed agreement lines are
     copied into "Baseline" below, plus a per-id table for the nine stability ids: majority colour
     (`label` in the stability report) vs the CSV's expected `overall`. If credits or time run out,
     stop and tell the owner. Do not change code to work around it.

2. **Condition type and impact lookup.**
   - `models.py`: add after `Flag`:
     `Condition = Literal["none", "core_promise_failure", "deception", "unacceptable_exposure",
     "no_viable_lifecycle", "no_accountable_party", "assurance_mismatch", "superseded",
     "licence_ambiguity", "unmitigated_incident", "continuity_risk", "capacity_gap",
     "enterprise_gap", "unconfirmed_exposure", "material_gap"]` and
     `Impact = Literal["advisory", "conditional", "blocking"]`.
     `Reason`: add `condition: Condition = "none"`. `Verdict`: add `raw_label: Label | None = None`.
   - `agent/score.py`: add `IMPACT_OF: dict[Condition, Impact]` with the six blocking keys, the eight
     conditional keys and `none → advisory` (lists in spec decision 2).
   - Test (`tests/test_rules.py`): `test_every_condition_has_an_impact`: `set(IMPACT_OF) ==
     set(get_args(Condition))`, and the counts are 6 blocking, 8 conditional, 1 advisory.
     `test_saved_reasons_without_condition_still_load`: `Reason.model_validate({...no condition...})
     .condition == "none"`; same for a `Verdict` without `raw_label`.
   - Done: both tests pass.

3. **Judge returns a condition per reason.**
   - `agent/judge.py` `JudgedReason`: add
     `condition: Condition = Field(default="none", description="The framework condition this reason meets, or none when it is advisory or green")`.
     In `judge()`, pass `condition=item.condition` when building each `Reason`.
   - Test: `test_judged_reason_condition_defaults_to_none`: `JudgedReason(signal_id="S1", text="t",
     direction=1, importance="low", flag="green").condition == "none"`.
   - Done: test passes; the existing majority and guard tests still pass.

4. **Prompt key table.**
   - `prompts/judge.md`, directly under "How we judge" step 3 (the impact list): add a table of the 14
     keys, `Key | Impact | Meaning`, each meaning one line from framework §6, then one sentence:
     "Set `condition` on every yellow and red reason to the key it meets; use `none` when it is
     advisory, and always for green reasons." The `assurance_mismatch` row's meaning names its parts
     (privacy policy, identifiable entity or team, confirming customer) and ends "tag each missing part
     as its own reason". Add no other rule and do not touch the Output section.
   - Test: `test_judge_prompt_names_every_condition`: every non-`none` key of `Condition` appears in
     `prompt("judge")` (`services.claude.prompt`).
   - Done: test passes.

5. **Keep the chosen vote's raw label.**
   - `agent/judge.py` `judge()`: change `zip(outputs, votes)` to `zip(outputs, votes, strict=True)`
     (clears the lint error) and add `raw_label=output.label` to the returned `Verdict`.
   - `provisional()` leaves `raw_label` unset (`None`).
   - Test: there is no offline test of `judge()` (it calls the model); covered by step 7's demo and
     the settle tests in steps 9 and 13.
   - Done: `.venv/bin/ruff check .` reports no errors.

6. **Conditions in the eval printout only.**
   - `app.py` `evaluate`: when building each row, add
     `"conditions": [r.condition for r in run.verdict.reasons] if run.verdict else []`.
     In the MISS printout, replace the reasons loop with
     `for reason, condition in zip(row["record"].get("reasons", []), row["conditions"]):` and print
     `f"     {reason.get('flag', '?'):6} {condition:22} {reason['text']}"`. Both lists come from
     `run.verdict.reasons` in order (`verdict_record()`'s reason dicts, `app.py:116-128`, carry no
     `signal_id`). Do not touch `verdict_record()` or `sheet_row()`.
   - Test: existing `test_api.py` and sheet tests pass unchanged (they prove the sheet and the analyze
     JSON did not change).
   - Done: full suite and ruff pass.

7. **Demo A.**
   - Command: `.venv/bin/flask --app app evaluate "../data/hackathon_40_solutions_commented (1).csv" --only 2,26,21`
   - Done: the run completes; the eval report JSON (`data/eval/report-*.json`) has a `conditions`
     list for ids 2, 26, 21, with at least one non-`none` key across them (read from the JSON, since
     the printout shows conditions only on misses). Labels are expected to match the baseline for
     these ids (no label logic changed); record any difference in "Results" as run-to-run noise.

## Phase B: conditional push after prove — spec slice 2

8. **Strength bar.**
   - `agent/judge.py`, next to `guard()`:
     ```python
     ABSENCES = {"no legal notice", "no privacy policy", "no register entry"}

     def absence(signal: Signal) -> bool:
         return signal.direction < 0 and any(s.kind == "probe" and s.quote in ABSENCES for s in signal.sources)

     PRESENCE_REQUIRED = {"no_accountable_party", "assurance_mismatch"}

     def qualifies(signal: Signal, condition: Condition) -> bool:
         if signal.coverage:
             return False
         if signal.tier != "T0":
             return signal.status in ("confirmed", "contradicted")
         if signal.status == "observed" and signal.claim_id and signal.direction < 0:
             return True
         return condition in PRESENCE_REQUIRED and absence(signal)
     ```
   - Test `test_strength_bar` (`tests/test_rules.py`, using the file's `signal()` helper):
     - T2 confirmed → qualifies; T2 confirmed with `coverage=True` → not.
     - T0 `unverified` (no `claim_id`) → not.
     - T0 `observed` with `finding_id="F1"`, direction −1 (look-step concern) → not.
     - T0 `observed` with `claim_id="C1"`, direction −1 (statement against interest) → qualifies.
     - T0 `observed`, direction −1, source `Source(url=..., quote="no legal notice", kind="probe")`
       → qualifies for `no_accountable_party` and `assurance_mismatch`; not for `deception` or
       `capacity_gap`.
   - Done: test passes.

9. **Settle function (conditional half).**
   - `agent/judge.py`:
     ```python
     def settle(verdict: Verdict, signals: list[Signal]) -> Label:
         by_id = {s.id: s for s in signals}

         def held(impact: str) -> list[Reason]:
             return [
                 r for r in verdict.reasons
                 if IMPACT_OF[r.condition] == impact and r.direction < 0 and r.signal_id in by_id
                 and qualifies(by_id[r.signal_id], r.condition)
             ]

         if verdict.label == "SOLID" and held("conditional"):
             return "CAUTION"
         return verdict.label
     ```
     (Step 13 adds the blocking branch above the conditional one.)
   - Tests: extend the existing `verdict()` helper in `tests/test_rules.py` (lines 33-45) with
     keyword arguments `label="CAUTION"`, `raw_label=None` and `items: list[Reason] | None = None`
     (prebuilt reasons used instead of the id list). Existing callers stay unchanged.
     - `test_green_reason_never_pushes`: a direction +1 reason tagged `licence_ambiguity` on a T2
       confirmed signal → `SOLID`.
     - `test_proven_licence_ambiguity_turns_solid_to_caution` (spec test 1): reason on a T2 confirmed
       signal, `condition="licence_ambiguity"` → `CAUTION`.
     - `test_no_condition_keeps_solid` (spec test 2): many T2 positives, every reason `none` → `SOLID`.
     - `test_weak_conditional_keeps_solid` (spec test 3): `continuity_risk` on a T0 `unverified`
       signal, on a look-step `observed` concern (`finding_id` set), and on a `coverage` signal →
       `SOLID` in all three.
     - `test_settle_ignores_reasons_without_a_signal`: `signal_id` missing from `signals` → unchanged.
     - `test_provisional_verdict_is_unchanged`: `raw_label=None`, all `none` → unchanged.
   - Done: tests pass.

10. **Settle in the prove node.**
    - `agent/pipeline.py` `prove_node`: after `proven, failed = prove(...)`, add
      `proven = proven.model_copy(update={"label": settle(proven, all_signals(state))})`
      (import `settle` from `agent.judge`). `prove()` has already removed reasons whose sources
      failed, so only proven reasons reach `settle` (decision 3's "survives prove()").
    - Leave `route`, `needs_rejudge` and `audit_node` unchanged. Check that `audit_node`
      (`fact_check`, `plain_verdict`) does not reset `label` (grep `label` in `agent/audit.py` and
      `agent/wording.py`; it returned nothing when this plan was written).
    - Test: `test_api.py` / `test_batch.py` suites pass unchanged.
    - Done: full suite and ruff pass.

11. **Demo B.**
    - Command: `.venv/bin/flask --app app evaluate "../data/hackathon_40_solutions_commented (1).csv" --only 2,9,18,26,27`
    - Done: report written; compared with the baseline for these ids: 2, 9, 18, 27 expected CAUTION,
      26 expected SOLID. Record results in "Results". A miss whose printed condition is wrong is a
      prompt/judgment issue: note it, do not loosen the bar.

## Phase C: blocking keep, provable register absence, after run — spec slice 3

12. **Provable register absence.**
    - `agent/verify.py`:
      - `verify(...)`: add keyword argument `degraded: bool = False`.
      - `unverified(ctx, task, page_url, links, profile, degraded)` (new params): in the
        `elif task.key == "register":` branch, when `links and not profile.legal_name and not degraded`
        and every link is on a register domain,
        `all(host_of(link.url).endswith(tuple(REGISTERS)) for link in links)` (`host_of` from
        `agent.context`, `REGISTERS` from `agent.recipes`; the ladder's third step searches the open
        web, `recipes.py:215`, and must not count):
        ```python
        record = (
            f"Searched company registers for {profile.name or ctx.domain}: "
            f"{len(links)} results ({', '.join(link.url for link in links[:5])}), none showing a registered entity. "
            "Result: no register entry."
        )
        ctx.store.put(page_url, record)
        source = Source(url=page_url, quote="no register entry", kind="probe", title="Company register")
        ```
        otherwise keep today's `Source(url=page_url, quote="", kind="page")`. Statement, tier,
        weight, status (`unverified`) stay as they are, so the score does not move.
      - Call site in `run()` (`verify.py:331`): `unverified(ctx, task, page_url, links, profile, degraded)`.
    - `agent/pipeline.py` `verify_node`: pass `degraded=reading.degraded`.
    - Check: `quote_found("no register entry", ctx.store.get(page_url))` is true after the put (the
      store appends, `context.py` `TextStore.put`), so `source_holds` passes it unchanged.
    - Tests (`tests/test_rules.py` or `tests/test_batch.py`, with a `SimpleNamespace` context holding a
      real `TextStore` and `next_id`, as `test_batch.py`'s `lifecycle_signals` does), spec test 4:
      - `test_register_absence_is_provable_with_results`: register task, `links` non-empty, empty
        `legal_name`, not degraded → source kind `probe`, quote `"no register entry"`, and
        `source_holds(ctx, signal, source)` is true.
      - `test_register_absence_stays_unprovable_without_results`: `links=[]` → quote `""`,
        `source_holds` false. Same with `legal_name="Acme GmbH"`, with `degraded=True`, and with one
        link on a non-register host (e.g. `https://www.crunchbase.com/organization/x`).
      - `test_register_absence_with_a_claim_uses_the_claim_branch`: task with `claim` set → statement
        starts "Vendor claims", unchanged from today.
    - Done: tests pass; existing tests pass (`unverified` callers updated).

13. **Blocking branch in `settle`.**
    - `agent/judge.py` `settle()`, before the conditional check:
      ```python
      blockers = held("blocking")
      combined = [r for r in blockers if r.condition == "assurance_mismatch"]
      blocking = any(r.condition != "assurance_mismatch" for r in blockers) or len(combined) >= 2
      if blocking and verdict.raw_label == "HOLLOW":
          return "HOLLOW"
      ```
      This runs after `guard()`/`reconcile()` (they ran inside `judge()`), so it overrides both. It
      never returns HOLLOW unless the raw label was HOLLOW (no upgrade).
    - Tests (`tests/test_rules.py`, the `verdict()` helper extended in step 9):
      - `test_comply_absence_keeps_hollow` (spec test 5): label CAUTION, raw HOLLOW,
        `no_accountable_party` on a T0 `observed` signal with a probe source quoting
        `"no legal notice"` → `HOLLOW`.
      - `test_assurance_mismatch_needs_two_parts` (spec test 6): two qualifying reasons tagged
        `assurance_mismatch` → `HOLLOW`; one → stays CAUTION.
      - `test_proven_blocker_beats_reconcile` (spec test 7): signals that make `score()` say green,
        `reconcile("HOLLOW", rubric) == "CAUTION"`, verdict label CAUTION, raw HOLLOW, `deception` on
        a T2 `contradicted` signal → `HOLLOW`.
      - `test_blocking_tag_never_upgrades` (spec test 8): raw CAUTION, label CAUTION, qualifying
        `deception` → `CAUTION`; raw SOLID, label SOLID → `SOLID`.
      - `test_absence_counts_only_where_presence_is_required`: absence signal tagged `capacity_gap`
        on a SOLID verdict → `SOLID`; tagged `deception` on raw HOLLOW / label CAUTION → `CAUTION`.
      - `test_register_absence_keeps_hollow` (spec test 4, end to end): signal from
        `unverified(ctx, task, url, links, profile, False)` with register-domain links; verdict label
        CAUTION, raw HOLLOW, one `no_accountable_party` reason (direction −1) carrying
        `signal.sources` → `source_holds` true and `settle(...) == "HOLLOW"`. Mirror with `links=[]`:
        `source_holds` false (prove would drop the reason).
    - Done: tests pass.

14. **Full check.**
    - Commands: `.venv/bin/python -m pytest -q`, `.venv/bin/ruff check .`.
    - Done: all pass (spec test 9: every pre-existing test unchanged), no lint errors.

15. **Demo C.**
    - Command: `.venv/bin/flask --app app evaluate "../data/hackathon_40_solutions_commented (1).csv" --only 10,11,21,35`
    - Done: report written; 10, 11, 21, 35 expected HOLLOW. Record results in "Results" with each
      miss's printed conditions. Known limit, not a bug: if the site states an address, founding year
      or legal entity, the register task takes the claim branch (`recipes.py:199-208`) and no register
      absence is produced; check the run's `verify:register` check before calling a 21/35 miss a
      defect.

16. **After run (spec Success).**
    - Commands: the same `evaluate` (all 40) and `stability` (`--only 2,9,10,11,18,21,26,27,35`) as
      step 1, with the same model and `CASE_TIME_LIMIT` recorded in "Baseline" (or the owner's
      trimmed id set from step 0).
    - Done: a comparison table in "Results" against the baseline: agreement, Solid→HOLLOW count,
      Hollow→SOLID count, per-id majority for the nine fragile ids. The change passes only if
      agreement is not lower, neither error count is higher, and the fragile ids improve or hold. Each
      remaining miss is reviewed against its printed reasons: a miss whose reasons hold up (e.g. 19)
      is noted, not counted as a failure. If the bar is not met, stop and report; do not tune rules to
      the labels.

## Requirement map

| Spec item | Step |
|---|---|
| Run budget (Open questions), same model and settings (Success) | 0, 16 |
| Baseline on this branch (Success) | 1 |
| Decision 2: condition field, derived impact, default `none` | 2, 3 |
| Decision 3: strength bar (direction −1, T1+, `claim_id` statements, no look concerns, no coverage) | 8, 9 |
| Decision 4: conditional pushes SOLID → CAUTION | 9 |
| Decision 5: blocking keeps HOLLOW over guard and reconcile; no upgrade; combined needs two | 13 |
| Decision 6: comply absences count (no change), provable register absence (register domains only), `degraded` guard, presence-required keys only | 8, 12, 13 |
| Decision 7: raw label of the chosen vote; settle once after prove; provisional unchanged; re-judge untouched | 5, 9, 10 |
| Decision 8: key table only | 4 |
| Decision 9: internal; evaluate prints from `run.verdict.reasons` | 6 |
| Spec tests 1–3 | 9 |
| Spec tests 4–8 | 12, 13 |
| Spec test 9: existing tests unchanged | 14 |
| Slice demos | 7, 11, 15 |
| After run vs baseline (Success) | 16 |

## Baseline

(filled in by steps 0 and 1)

## Results

(filled in by steps 7, 11, 15 and 16)

## Deviations

None.

## Debate record

One fresh reviewer over the earlier three slice plans and the spec; each finding re-checked against
the code. The plans were then merged into this one without changing any step; the only reorder puts
the provable register absence (step 12) before the blocking branch (step 13), so the end-to-end test
`test_register_absence_keeps_hollow` sits after both pieces it needs.

Settled (applied to the plan and, where marked, the spec):
- Register ladder step 3 is an open-web search (`recipes.py:215`) → step 12 counts only
  all-register-domain links (spec decision 6).
- `verdict_record()` reasons carry no `signal_id` (`app.py:116-128`) → step 6 zips by position.
- `assurance_mismatch` needs two tags but the prompt never asked → table line names the parts (spec
  decision 8).
- Spec test 4 had no end-to-end test → `test_register_absence_keeps_hollow`.
- `stability` reports only run-to-run agreement → by-hand comparison with the expected label (spec
  Success).
- Run budget is an open question; the model must be pinned for both runs → step 0.
- A mis-tagged green reason could push → `held()` requires direction −1 (spec decision 3).
- Absences counted for every blocking key → presence-required keys only (spec decision 6).
- Address / founding-year claims switch off the register absence → step 15 note (spec decision 6).
- Spec debate record contradicted decision 6 on `degraded` → spec record corrected.
- Duplicate test helper and an Output-section prompt bullet beyond the ask → existing `verdict()`
  helper extended; bullet dropped. Demo check reads the JSON, not the miss printout.

Rejected:
- Dropping the B905 `strict=True` fix as beyond the ask: it is on the line step 5 edits, and ruff
  must pass for the step's done criterion.

Open: run budget (step 0).
