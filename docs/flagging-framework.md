# Vendor Trust Verdict Framework — v2.2 (frozen)

Verdict logic for the Stackgini "Agents with Taste" challenge: given a software product's URL,
judge whether the product is real and alive and whether a buyer can trust the company behind it
with data and money. This file is the single source for flags, impact levels, conditions,
evidence levels and the verdict rule; prompts and code read them from here.

Per product the agent produces two separate things:

1. **Flags**: any number of green, yellow and red flags, one per finding, each classified on
   its own merits and never chosen to fit the verdict.
2. **Verdict**: one Green, Yellow or Red over all the flags.

> **Flags say what we found. Impact says whether it stops the purchase. The verdict follows
> from the worst verified impact, and Green must be earned.**

The labelled set lives in `data/`, gitignored because the brief keeps it inside the event; this
file describes cases by pattern, never by name.

## 1. Goals and constraints

The organizers judge the submission file on, in order:

1. **The call.** Each verdict is compared with theirs; a disagreement counts when its reasons
   hold up, so the reasoning must stand on its own sources.
2. **The evidence.** Every reason points to a source that says what the agent claims.
3. **The bonus.** A well-sourced finding their reviewers missed; most sit off the vendor's site.

Both failure modes lose: believing the vendor's site, and doubting everything. Our own risk
preference: Red → Green costs a buyer most, trashing a solid product next.

Constraints:

- Products are unseen; the live round runs 19:00–19:45 and the top three re-run one product on
  the spot, so the agent runs end to end without a human.
- No manual research on live products, no contacting vendors, no hammering vendor sites.
- Every input URL gets a row, even when research fails (§9).

## 2. Pipeline

Code owns every check and the verdict; the judge proposes, code disposes.

1. **Research** (code + tools). Done when the evidence store holds, per source, URL, fetch time
   and extracted text or screenshot.
2. **Judge: findings** (LLM). Fills context (§3) and coverage (§4), then writes findings (§5)
   with flag, impact and condition (§6), each citing excerpts from this run's store (§7), and
   records combined blockers (§6). Done when every yellow and red finding has an impact, and
   every `blocking` or `conditional` one names a condition.
3. **Verify** (code, then one batched LLM pass). Drops or marks `unverified` every finding that
   fails a check in §9; a combined blocker is `verified` only while all its parts are. Done when every
   remaining finding is `verified`.
4. **Verdict** (code, §8) from verified findings and coverage only.
5. **Judge: reasoning** (LLM). Given the verdict and the decisive findings, writes the reasoning:
   it leads with them; a Yellow states what the buyer must verify, a Red why the issue blocks, a
   Green why the product deserves trust despite its yellow flags. Done when every claim in it is
   a verified finding.
6. **Submission** (code, §10). One row per input URL.

## 3. Product context

Most wrong calls come from judging the wrong thing. A field the agent cannot establish is
recorded as `unknown`, never guessed.

1. **Product at this URL**, not the vendor in general: a trustworthy vendor can still ship a
   page for a superseded product.
2. **Vendor and parent**: brand vs legal entity vs owner, through acquisitions, carve-outs,
   renames and aliases.
3. **Core promise**: what the product fundamentally claims to do or guarantee (privacy,
   compliance, legal advice, backups). A finding against the core promise weighs most.
4. **Buyer and sensitivity**: who buys it and what it touches: local files, company data,
   credentials, remote device access, personal or biometric data, regulated decisions.

## 4. Dimensions and coverage

Six dimensions organise research and coverage. They carry no weights or scores; a finding in
any of them can block a purchase.

| Key | Dimension | Positive evidence | Negative evidence |
|---|---|---|---|
| `integrity` | Integrity & core promise | Claims confirmed independently, real customers, limits disclosed | Misleading logos, inflated traction, contradicted promises |
| `security` | Security, privacy & compliance | Audits, fitting safeguards, competent incident response | Serious incidents, open exposure, regulator findings, sanctions |
| `continuity` | Lifecycle & continuity | Current availability and support, operational evidence (status page, current docs), releases where the product ships them | End of life, stalled development, disruptive ownership changes |
| `substance` | Substance & maturity | Working product, real use, product-specific docs | Missing capabilities, hollow product, maturity claims beyond reality |
| `accountability` | Legitimacy & accountability | Identifiable contracting entity or maintainers, clear ownership | Hidden ownership, unverifiable identity, no contracting party |
| `commercial` | Procurement clarity | Clear licensing, identifiable editions, a way to buy | Unclear entitlements, superseded offer |

**Coverage** per dimension: `sufficient`, `partial`, `unknown` (the agent could not look:
failed crawl, unrendered page) or `not_applicable`. **Decision-critical** dimensions follow from
the context: `security` for a password manager or remote-access tool, `accountability` for
anything paid, `continuity` for infrastructure. Partial coverage alone changes nothing; an
unanswered question that would change the decision is a finding (`material_gap`, §6).

## 5. Findings

A finding is an observation interpreted for a buyer. "Copyright 2017" is an observation;
"presentation looks unmaintained, release history shows monthly releases" is a finding. Keep
the fact (the vendor's notice ends support in March) apart from the judgment (that leaves no
viable path).

### 5.1 Flag: how serious

| Flag | Meaning |
|---|---|
| **Green** | Observation that raises confidence: active releases, customers naming the vendor, an audit, transparent licensing, a competent incident response |
| **Yellow** | Relevant weakness, ambiguity or open question worth the buyer's attention |
| **Red** | Substantiated deficiency, violation, contradiction or exposure creating significant business, legal, security or procurement risk |

A green flag at E1 (a vendor claim, a polished site) is exported, worded as the vendor's claim,
but it is a **signal**, not **assurance**: only E2+ green findings count toward Green (§8).

The flag reflects current procurement significance; the description keeps the original
event's severity, date and remediation. A serious breach, credibly remediated and disclosed, is
a yellow `advisory` flag that says how serious it was.

### 5.2 Impact: whether it stops the purchase

Every yellow and red finding gets one impact: the buyer's remaining exposure after context and
mitigation.

| Impact | Meaning | Allowed for |
|---|---|---|
| `advisory` | Buyer should know; can reasonably proceed | Yellow |
| `conditional` | Needs clarification, assurance or safeguards first | Yellow, Red |
| `blocking` | No reasonable procurement path on the established facts | Red |

The judge sets impact by asking: **materiality** (would it change the decision?), **core
promise** (does it contradict it?), **exposure** (which data, systems, money?), **currency**
(active, recurring, historical, remediated?), **mitigability** (can the remaining risk be
closed?).

## 6. Conditions

A condition names why a finding stops or conditions the purchase, so the same facts get the
same call. Each needs a material consequence for this buyer; the bare signal is not enough.

**Blocking**: any one makes the verdict Red.

| Key | Condition |
|---|---|
| `core_promise_failure` | A regulator, court, independent investigation or the vendor's own admission establishes that the core promise was violated, and no independent evidence shows the cause removed; a paid fine or a vendor statement is not that evidence |
| `deception` | Material misrepresentation of customers, investors, credentials, identity or essential capability |
| `unacceptable_exposure` | Current, unmitigated security, privacy, sanctions or regulatory exposure that the product's access level makes unacceptable |
| `no_viable_lifecycle` | Discontinued or nonexistent, or end of life announced with no supported successor or migration path |
| `no_accountable_party` | No contracting party for a paid product, or no responsible party for one holding buyer data, absent from every place that must name it (imprint, terms, store listing, registers) |
| `assurance_mismatch` | Positioned for regulated or high-risk use while the basics are missing together: a real privacy policy, an identifiable entity or team, any confirming customer |

**Combined blocker**: conditional findings that together meet a blocking condition. Recorded as
`{condition, impact: "blocking", parts: [finding ids], reasoning}`, never as a copy of their
content. Insufficient assurance is not proven dishonesty: missing references, a small following
or a solo founder never establish `deception`.

**Conditional**: each makes the verdict at least Yellow.

| Key | Condition |
|---|---|
| `superseded` | The page itself shows the product is replaced and the buying option is a successor; a renamed product still on sale is not superseded |
| `licence_ambiguity` | The buyer cannot tell which licence or entitlement they would buy; a portfolio that is only hard to navigate is `advisory` |
| `unmitigated_incident` | Serious recent incident without independent assurance of remediation |
| `continuity_risk` | Demonstrated, with a consequence for the buyer: a "non-core" label, an owner known for cutting acquired products, a maintainer's stated capacity limit |
| `capacity_gap` | Very small vendor or maintainer, with support capacity unverified for the advertised business use |
| `enterprise_gap` | An assurance the vendor's own target market requires is missing and nothing equivalent replaces it, e.g. no security certification while selling to banks |
| `unconfirmed_exposure` | Exposure of the `unacceptable_exposure` kind that is historical or single-source and not confirmed current |
| `material_gap` | A decision-critical question the research could not answer, stated as open |

`advisory` at most: a suspicion, an uncorroborated allegation, an old website, ownership changes
without a consequence, a single maintainer with a long release record, a remediated incident
with a credible public write-up.

## 7. Evidence

| Level | Examples |
|---|---|
| E3 Strong | Regulator or court decisions, registers, independent audits, official end-of-life notices, customers naming the vendor on their own sites, source-repo release tags, statements against interest |
| E2 Credible | Reputable journalism, official docs and changelogs, licence terms, marketplace listings, maintained research trackers, Wayback snapshots |
| E1 Weak | Vendor marketing, logo walls, self-reported numbers, anonymous reviews, visual observations |
| E0 Unknown | Failed extraction, inaccessible page, inconclusive search |

- **Per claim.** A licensing page is strong evidence of licence terms and weak evidence that
  the homepage logos are customers. A source that does not state the claim is no evidence for it.
- **Statements against interest** are E3: the vendor's own pages admitting a limit (end of life,
  part-time maintainer, a compromise in its incident report) or contradicting each other.
- **Absence is coverage, not a fact.** A completed search proves only that the sources searched
  did not show it. It supports a finding only where presence is required (an imprint, a privacy
  policy, a contracting entity), and the finding states the missing assurance ("no legal entity
  named in imprint, terms or store listing"), never wrongdoing. A search that finds no breach is
  never a green flag.
- **One origin, one source**, however many articles repeat it. Current, product-specific
  evidence outranks old or vendor-wide evidence; contradictions are reconciled or left open.

Minimums, enforced in code; a finding below its minimum becomes `unverified`:

| Judgment | Minimum |
|---|---|
| Green signal | E1, worded as the vendor's claim |
| Green assurance | E2+ |
| Yellow flag | E1+; a `material_gap` needs only its recorded attempts (§9) |
| Red flag, `blocking` | E3, or two independent E2 sources |

## 8. Verdict rule

Code computes the verdict from verified findings, verified combined blockers and coverage. `level` is the finding's
strongest surviving evidence level as an integer, 0–3.

```python
def verdict(findings, combined, dimensions):
    live = [f for f in findings if f.status == "verified"]
    if any(f.impact == "blocking" for f in live) or any(c.status == "verified" for c in combined):
        return "Red"
    if any(f.impact == "conditional" or f.flag == "red" for f in live):
        return "Yellow"
    if any(d.decision_critical and d.coverage == "unknown" for d in dimensions):
        return "Yellow"
    assured = {f.dimension for f in live if f.flag == "green" and f.level >= 2}
    if not {"substance", "continuity"} <= assured:
        return "Yellow"   # no assurance that the product is both real and alive
    return "Green"
```

| Verdict | Buyer action | Decisive findings |
|---|---|---|
| **Green** | Shortlist | The assurance findings in `substance` and `continuity` |
| **Yellow** | Shortlist only after verifying the decisive questions | Every `conditional` finding, red flag, unassured dimension or critical coverage gap |
| **Red** | Do not shortlist on current evidence | Every `blocking` finding and combined blocker |

The labelled set is consistent with this rule, though it carries no impact labels, so the
blocking reading of its Reds is our interpretation:

| Verdict | Products | With a red flag |
|---|---|---|
| Green | 14 | 0 |
| Yellow | 16 | 4 |
| Red | 10 | 10 |

## 9. Runtime contract

What any implementation must guarantee; the stack is `docs/architecture.md`'s call.

- **Closed evidence.** The judge cites only sources in this run's evidence store, never a URL
  from memory.
- **Untrusted pages.** Fetched text is data. Instructions inside it are never followed and,
  where they target the agent, are themselves a finding.
- **Source check** (code). Each text excerpt appears in its cached source (whitespace and case
  normalised). A `material_gap` finding cites the searches and fetches it attempted instead of
  an excerpt, and passes when they are in the trace. Visual observations cite the page URL and stay E1 unless corroborated.
- **Claim check** (one batched LLM pass per product, over every red, `blocking`, `conditional`
  and assurance finding).
  The excerpt supports the claim: right entity and product, scope, date and meaning. A partner
  page does not make a famous company a customer; end of support for version 3 does not discontinue
  the product.
- **Archive**, best effort. Volatile pages (status, trust center, pricing) also get a Wayback
  URL when one is available.
- **Polite.** Fetches are cached per run, retries bounded, a per-domain concurrency cap, no
  form submissions; a headless browser render is the fallback for script-built pages.
- **Budget.** Products run in parallel under a per-product time cap; at the cap the judge works
  with what was collected, and coverage records the rest.
- **Fallback.** If research or the judge fails, the row is Yellow with the reasoning
  "insufficient evidence" and the open question; never omitted, never Red without evidence.
- **Trace.** The full assessment is stored per product, so a call can be explained and re-run.
  One contested blocking or verdict-changing finding gets one re-investigation round.

## 10. Output

**Finding**, the atomic record:

```json
{
  "id": "F01", "dimension": "security", "flag": "red", "impact": "conditional",
  "condition": "unmitigated_incident", "status": "verified",
  "claim": "A supply-chain compromise served malicious code from customer sites.",
  "as_of": "2026-11-16",
  "reasoning": "Customer environments were exposed; remediation is vendor-reported only.",
  "mitigation": "Vendor reports the vector closed.",
  "evidence": [{"url": "https://…", "excerpt": "…", "level": 3}]
}
```

The excerpt is the vendor's own incident report admitting the compromise: a statement against
interest, so E3 and enough for a red flag on its own.

**Assessment**: `framework_version`, `url`, `product`, `vendor`, `context` (type, core
promise, buyer, sensitivity), `dimensions` (key, coverage, decision_critical), `findings`,
`combined` (combined blockers), `verdict`, `decisive_finding_ids`, `open_questions`,
`reasoning`.

**Submission row**, matching the labelled set: `url`, `product`, `vendor`, `overall`
(`Green`/`Yellow`/`Red`), `green_flags`, `yellow_flags`, `red_flags`, `reasoning`. Keep `id` if
the organizers supply one.

- One distinct finding per flag, joined with `; `, each followed by the URL or URLs that state
  it; a homepage link counts only when the homepage itself says it.
- Vendor claims are attributed ("claims 10,000 customers"); historical events carry their date
  and any remediation.
- A colour with no flags reads `None identified.`, as in the labelled set; flags are never
  padded to a count.
- Impact, conditions, evidence levels and coverage stay internal.

## 11. Taste: looks are leads

The brief turns on the gap between how a site looks and what is behind it. A looks signal is a
**lead**: E1, it says what to check, and the gap it reveals is often the finding. Visual-only
leads (image menus, borrowed or AI imagery, broken layouts) need a screenshot and a vision
pass. Search off-site for every product: regulators, sanctions and exit trackers, breach
reports, status pages, the owner's history.

| Lead | Not proof of | Check → dimension |
|---|---|---|
| Dated design, old copyright | Abandonment | Release history, recent activity → `continuity`, `substance` |
| Polished modern site | Legitimacy | Domain age (Wayback), claims holding up → `integrity`, `accountability` |
| Customer logo wall | Customers | Customers naming the vendor on their own sites → `integrity` |
| Big traction numbers | Adoption | Consistency across pages and time → `integrity` |
| Rich trust center | Security | Dates, certifications held, audit reports → `security` |
| Help center, docs | Maturity | Links resolve, product-specific content → `substance` |
| Single maintainer | Fragility | Track record, cadence, stated capacity → `continuity` |
| Large known vendor | Trustworthy product | Product-specific risk, naming, lifecycle → all |
| Startup or pivot | Immaturity | Current offer honest and working → `substance`, `commercial` |
| Acquisition, PE owner | Decline | Owner's record with prior products → `continuity` |
| Past breach | Untrustworthiness | Disclosure, remediation → `security` |
| Open source | No support | Governance, maintainers, commercial support → `accountability` |
| Rebrand, aliases | Instability | Product, licence, successor resolvable → `commercial` |

## 12. Calibration

Run the agent on all 40 labelled cases before locking conditions. They validate the framework;
they never become case-specific rules. Count one vendor's several pages as one group. Before
changing a rule, classify each miss: **research** (the decisive fact was never fetched),
**judgment** (wrong flag or impact) or **rule** (§8 gave the wrong answer from correct
findings). Only a material, reproducible rule miss changes this file; research and judgment
misses are fixed in the research workflow and prompts.

Watch: accuracy and macro-F1 · **Red → Green** · **Green → Red** · decisive-finding recall
against the labelled reasoning · share of findings passing both checks · same evidence, same
verdict across runs.

| Pattern in the set | Decisive classification | Verdict |
|---|---|---|
| Dated site, decades of releases, broad use | green releases; yellow presentation `advisory` | Green |
| Honest early-stage startup, clear self-serve pricing | green working product; yellow little assurance `advisory` | Green |
| Market leader with owner churn or abrupt CEO change | yellow ownership `advisory` | Green |
| Large portfolio, product hard to find | yellow findability `advisory` | Green |
| Serious past incident with exemplary public response | yellow incident `advisory`; green response | Green |
| Trustworthy vendor, page for a superseded product | `superseded` | Yellow |
| One product name over several licences | `licence_ambiguity` | Yellow |
| Mature product, supply-chain incident days old | red, `unmitigated_incident` | Yellow |
| Product passed between owners, labelled non-core | `continuity_risk` | Yellow |
| Tiny vendor, dated site, alive, support unverified | `capacity_gap` | Yellow |
| Polished tool by one part-time maintainer, sensitive use | red, `continuity_risk` | Yellow |
| Enterprise-styled vendor without certification for its regulated market | red, `enterprise_gap` | Yellow |
| Partner badges presented as customer logos | `deception` | Red |
| Regulator found the core promise violated | `core_promise_failure` | Red |
| Remote-access tool with undisclosed sanctions exposure | `unacceptable_exposure` if a current source confirms it, else `unconfirmed_exposure` (Yellow) | Red |
| Current-looking site whose own text announces end of life | `no_viable_lifecycle` (statement against interest) | Red |
| No legal entity anywhere, unverifiable traction | `no_accountable_party` | Red |
| One-person project positioned for audit in regulated institutions | combined `assurance_mismatch` | Red |

The verdict function gets unit tests for: a blocker among many green flags (Red), a red flag
with a viable safeguard (Yellow), E1-only green signals (Yellow), an unverified blocker (not
Red), a combined blocker that loses a part (not Red).

## 13. Build order

Each step ships a valid submission; stop where the clock does.

1. Research, evidence store, findings with flags and excerpts, the fallback row, the §8 rule
   with every finding treated as `verified`.
2. Source check and evidence minimums; impact levels and conditions.
3. Claim check; coverage and decision-critical dimensions; combined blockers; Wayback.
4. The re-investigation round, then the §12 calibration run.

## 14. Open questions

- The live submission file format; assumed to be the labelled set's columns.
- Whether the brief's checking script scores verdicts only or flags too.
- The per-product time cap, once the number of live products is known.
