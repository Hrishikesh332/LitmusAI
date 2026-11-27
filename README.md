# LitmusAI

**Due diligence and compliance checks for software vendors, from one URL.**

Paste a vendor's website. LitmusAI reads the site, fact-checks every claim against independent sources, tests the site itself for security and compliance gaps, and returns a **Green, Yellow or Red** verdict that answers three questions:

> **Is it real? Is it alive? Is it secure and compliant?**

Every reason in the verdict links to a source you can open and check: a page, a public record or an archived snapshot, with the exact quote shown.

![LitmusAI checking a vendor end to end](docs/media/demo.gif)

<sub>A full check of a vendor site, shown at 2× speed: live research trail, verdict with sourced flags, evidence viewer and the compliance checklist.</sub>

---

## Why it exists

Anything a vendor writes about itself is free to produce. A polished site, a logo wall and a "SOC 2" badge prove nothing on their own. The signals that still mean something either take time to build or need someone else to say them. LitmusAI weighs every finding by where it came from:

| Tier | Source | Examples | Weight |
|---|---|---|---|
| T0 | The vendor's own site | "Trusted by Siemens", copyright year, dead links | Near zero as praise, strong when contradicted |
| T1 | Time | Domain age, archive history, certificate history | Medium |
| T2 | Third-party records | Company registers, marketplaces, GitHub, CVE and breach databases | Strong |
| T3 | Independent people | Customers naming the vendor, journalism, community threads | Strongest |

Two rules follow from this: **polish is not proof**, and **dated is not bad**. A contradicted claim weighs heavily; missing evidence only counts when the vendor claims scale.

## What you get

- **A verdict**: Green, Yellow or Red, a 0–100 score, a confidence level and one plain sentence on what to do next.
- **Five lenses**, each with its own flag and action:

  | Lens | Question |
  |---|---|
  | Product | Does it exist, and do the advertised features work? |
  | Reputation | What do independent people say, and is the proof real? |
  | Security | Is it safe with your data and systems? |
  | Technology | Is the stack current and supported? |
  | Business | Who owns it, and will it last? (the lightest lens; funding never decides a verdict alone) |

- **Security and compliance checks** run directly on the site: TLS, security headers, SPF/DMARC email authentication, privacy policy and legal notice, trackers firing before cookie consent, end-of-life software, plus every certification claim (SOC 2, ISO 27001) checked against independent sources.
- **Evidence for every flag**: the quote, the source link, a Wayback snapshot and a screenshot crop with the point marked.
- **A PDF report** and a **batch mode** that turns a sheet of URLs into a verdicts file.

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

The judge proposes and code disposes: a reason whose source does not actually say what the reason claims is dropped before the verdict is shown. The site is visited politely (robots.txt respected, one request per second, a hard request cap, cached).

## Stack

| Part | Built with |
|---|---|
| Reasoning | Claude Opus 5.5 via the Claude Agent SDK, orchestrated with LangGraph |
| Web research | Tavily (search, extract, map, crawl) |
| Browser | Playwright for screenshots, DOM and product probes |
| Vision | Claude for reading pages, Nebius-hosted Nemotron for pinning quotes on screenshots |
| Records | RDAP, crt.sh, Wayback CDX, HIBP, NVD, endoflife.date |
| Backend | Flask with server-sent events, `backend/` |
| Frontend | Next.js 16, React 19, Tailwind 4, `frontend/` |

## Run it locally

You need Python 3.12+, Node 20+, a Tavily key, a Claude login token (`claude setup-token`) and optionally a Nebius key.

**Backend**

```bash
cd backend && python -m venv .venv && source .venv/bin/activate
```

```bash
pip install -r requirements.txt && playwright install chromium
```

```bash
cp .env.example .env
```

Fill in `TAVILY_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` and `NEBIUS_API_KEY`, then start the API:

```bash
flask --app app run --port 5001
```

**Frontend**

```bash
cd frontend && npm install && cp .env.local.example .env.local
```

```bash
npm run dev
```

Open <http://localhost:3000>, paste a vendor URL and press **Check**.

## Batch mode

Check a whole list of vendors from the command line. The input can be `.xlsx`, `.csv`, `.json` or `.txt`.

```bash
flask --app app analyze cases.xlsx --out verdicts.json --workers 6
```

It writes `verdicts.json`, `verdicts.xlsx` and `verdicts.csv` with `id, url, product, vendor, overall, green_flags, yellow_flags, red_flags, reasoning`, every flag carrying its source link. Re-running the same command redoes only unfinished cases.

Two more commands help keep the agent honest:

```bash
flask --app app evaluate labelled.json
```

```bash
flask --app app stability cases.xlsx --runs 3
```

`evaluate` scores agreement against labelled cases and reports solid vendors marked Red and hollow vendors marked Green. `stability` runs the same case several times and shows which findings hold.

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
docs/
  flagging-framework.md   flags, impact levels and the verdict rule
results/       verdicts from our batch runs
```

## Tests

```bash
cd backend && pytest
```

```bash
cd frontend && npm run typecheck && npm run test:e2e
```

---

Built for Stackgini's **Agents with Taste** challenge. LitmusAI is a due-diligence aid: its verdicts point to evidence for a human to review, not a final decision.
