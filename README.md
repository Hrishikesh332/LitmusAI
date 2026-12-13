# LitmusAI

**Due diligence on a software vendor, from one URL.**

Paste a vendor's website. LitmusAI reads it, checks every claim against independent sources, tests the site for security and compliance gaps, and returns a **Green, Yellow or Red** verdict on three questions:

> **Is it real? Is it alive? Is it secure and compliant?**

Every reason links to evidence you can open: a page, a public record or an archived snapshot, with the exact quote.

![LitmusAI checking a vendor end to end](docs/media/demo.gif)

<sub>A full check at 2× speed: research trail, verdict, evidence viewer and compliance checklist.</sub>

## What you get

- **A verdict:** Green, Yellow or Red, a 0–100 score, a confidence level and one sentence on what to do next.
- **Five lenses**, each with its own flag and action:

  | Lens | Question |
  |---|---|
  | Product | Does it exist, and do the advertised features work? |
  | Reputation | What do independent people say, and is the proof real? |
  | Security | Is it safe with your data and systems? |
  | Technology | Is the stack current and supported? |
  | Business | Who owns it, and will it last? The lightest lens: funding never decides a verdict alone. |

- **Site checks:** TLS, security headers, SPF and DMARC, privacy policy, legal notice, trackers that fire before cookie consent, and end-of-life software.
- **Claim checks:** customers, numbers and certifications such as SOC 2 and ISO 27001, each searched on independent sources.
- **Evidence for every flag:** the quote, the source link, a Wayback snapshot and a screenshot with the spot marked.
- **A PDF report**, and a batch mode for a whole sheet of URLs.

## How it judges

Anything a vendor writes about itself is free to produce, so every finding is weighed by where it came from:

| Source | Examples | Weight |
|---|---|---|
| The vendor's own site | "Trusted by Siemens", copyright year, dead links | Near zero as praise, strong when contradicted |
| Time | Domain age, archive history, certificate history | Medium |
| Third-party records | Company registers, marketplaces, GitHub, CVE and breach databases | Strong |
| Independent people | Customers naming the vendor, journalism, community threads | Strongest |

**Polish is not proof, and dated is not bad.** A contradicted claim weighs heavily. Missing evidence only counts when the vendor claims scale. The full rules are in [docs/flagging-framework.md](docs/flagging-framework.md).

## How it works

```
URL
 ├─ Capture    screenshots, DOM map, links, robots, sitemap, security.txt
 │
 ├─ in parallel
 │   ├─ Read       map the domain, extract key pages, pull claims with exact quotes
 │   ├─ Look       vision over the page: copyright, logos, badges, stats, testimonials
 │   ├─ Facts      domain age, archive history, certificates, breaches, CVEs
 │   ├─ Probe      is there a real product: login, app, API, status page, docs
 │   ├─ Stack      technology fingerprint and end-of-life versions
 │   └─ Comply     TLS, headers, email auth, privacy, consent, legal notice
 │
 ├─ Verify     every claim searched on independent sources, quote checked in code
 ├─ Judge      a prosecutor and a defender argue, a judge weighs both, code guardrails apply
 ├─ Prove      every cited source re-fetched, quote found, same company, archive link
 └─ Audit      a final fact-check of the verdict's wording
```

The judge proposes and code disposes: a reason whose source does not say what the reason claims is dropped before the verdict is shown. The vendor's site is visited politely: robots.txt is respected, requests are a second apart, capped at 40 and cached.

Built with Claude Opus 5.5 through the Claude Agent SDK, LangGraph, Tavily, Playwright, Flask and Next.js 16. Records come from RDAP, crt.sh, the Wayback Machine, Have I Been Pwned, NVD and endoflife.date.

## Run it locally

You need Python 3.12+, Node 20+ and these keys in `backend/.env`:

| Variable | Needed | What it is |
|---|---|---|
| `TAVILY_API_KEY` | Yes | Tavily key for web research |
| `ANTHROPIC_API_KEY` | One of these two | Anthropic API key, billed per use |
| `CLAUDE_CODE_OAUTH_TOKEN` | One of these two | Claude subscription token, printed by `claude setup-token` |
| `NEBIUS_API_KEY` | Optional | Marks the quoted spot on screenshots |

Set only one of the two Claude variables. If both are set, the token is used.

**Backend**

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && playwright install chromium
cp .env.example .env    # then add your keys
flask --app app run --port 5001
```

**Frontend**, in a second terminal

```bash
cd frontend
npm install && cp .env.local.example .env.local
npm run dev
```

Open <http://localhost:3000>, paste a vendor URL and press **Check**.

> The API has no login or rate limit. Run it on your own machine, and add both before exposing it to a network.

## Batch mode

Check a list of vendors from the command line. The input can be `.xlsx`, `.csv` or `.json` with a `url` column, or a `.txt` with one URL per line.

```bash
flask --app app analyze cases.xlsx --out verdicts.json --workers 6
```

It writes `verdicts.json`, `verdicts.xlsx` and `verdicts.csv`, every flag with its source link. Running it again redoes only the unfinished cases.

```bash
flask --app app evaluate labelled.json          # agreement with labelled cases
flask --app app stability cases.xlsx --runs 3   # which findings hold across repeat runs
```

## API

| Method | Route | Returns |
|---|---|---|
| POST | `/api/runs` with `{ "url": ... }` | `{ run_id }` |
| GET | `/api/runs/<run_id>/events` | Live progress as server-sent events |
| GET | `/api/runs/<run_id>` | The full run and verdict |
| GET | `/api/runs/<run_id>/report.pdf` | The PDF report |
| POST | `/api/runs/<run_id>/cancel` | Stops a run |

## Project layout

```
backend/
  agent/       pipeline steps: read, look, facts, probe, stack, comply, verify, judge, evidence, audit
  services/    browser, Tavily, Claude, Nebius, Wayback, public records
  prompts/     one prompt per step, including prosecutor, defender and judge
  tests/       API, batch, lens and rule tests
frontend/
  app/         the portal and the run page
  components/  research trail, scorecard, lenses, evidence viewer, checks
docs/flagging-framework.md   flags, impact levels and the verdict rule
results.csv                  our verdicts for the ten Stackgini challenge products
```

## Tests

```bash
cd backend && pytest
```

```bash
cd frontend && npm run typecheck
```

With both servers running, `npm run test:e2e` walks the portal in a browser.

---

Built for Stackgini's **Agents with Taste** challenge. LitmusAI is a due-diligence aid: its verdicts point to evidence for a person to review, not a final decision.
