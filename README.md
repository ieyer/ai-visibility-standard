# AI Visibility Standard — measure what AI engines actually say about your brand

[![License: MIT](https://img.shields.io/github/license/ieyer/ai-visibility-standard)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-offline%20unittest-lightgrey.svg)](#quick-start)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#quick-start)

**An open, reproducible standard for measuring brand visibility inside AI answers — for GEO practitioners, brand teams going global, and researchers who need numbers they can defend.**

**Most "GEO tools" check whether your website is *ready* for AI. This standard measures the *result*: how often AI engines actually mention, cite and recommend your brand — with confidence intervals, per engine, per language.**

Open methodology, open formulas, open code. Anyone can audit, reproduce, or refute it — disagreements belong in [Issues](../../issues), with your sample data attached.

> 🌐 [中文版 README](README.zh.md) · 📄 [Whitepaper](whitepaper/) (Chinese full text, English executive summary) · ▶️ **[Try the free live check](https://www.negency.com/en/audit/)** — no install.

## What this repo is / is not

| ✅ This repo is | ❌ This repo is not |
|---|---|
| The **v2 standard** ([STANDARD.md](STANDARD.md), currently Chinese only): Layer A binary gates, Layer B outcome profile, Layer C conditional dimensions, sampling discipline | A turnkey measurement service — **no engine samplers are bundled**; collecting answers from ChatGPT / Gemini / Perplexity etc. is your pipeline (or a contribution) |
| A **v1 readiness checker** (`audit_engine`): ~30 signals in five weighted categories, producing a legacy 0–100 `total_score` | A Layer A gate checker — `audit_engine` does **not** evaluate the A1–A6 pass/fail gates, and its `total_score` is **not** a visibility score (see [The blended-score question](#the-blended-score-question-read-this-before-quoting-a-number)) |
| **Reference code for part of Layer B** (`metrics`): B1, B2 (partial) and B4, computed from *your own* sampled AI answers in CSV form, each metric with `n` and a bootstrap 95% CI | A full Layer B / C implementation — B3 is a note only, B5–B8 and Layer C have no code yet (see [Implementation status](#implementation-status)) |
| A synthetic example dataset (60 rows, fully fictional, fixed seed) so you can see the input and output formats | Real panel data — this repo contains **no real measurements** of any brand or engine |

## Why this exists

| | Typical readiness checker | This standard (v2) |
|---|---|---|
| What it measures | Your website's artifacts (robots.txt, schema, llms.txt) | AI answers themselves: mentions, citations, rank, accuracy |
| Score | One blended 0–100 number, weights hidden | No blended score — an 8-dimension profile, each with bootstrap 95% CI |
| Engines | Mixed together | Reported per engine / model / language / surface (cross-engine domain overlap is only Jaccard ≈ 0.10–0.25) |
| Uncertainty | None | Every ratio ships with `n` and a 95% CI; changes inside the noise floor are not reported as movement |
| Sampling | One-off snapshot | Frozen, versioned prompt sets; ≥7 samples per prompt per day; full disclosure block in every report |
| Who it's for | A quick hygiene pass before launch | Anyone reporting AI visibility to a client, a boss, or a paper reviewer |

The right-hand column describes the **standard**. The code in this repo implements a subset of it — exactly which subset is listed under [Implementation status](#implementation-status), so you never have to guess. The figures above (cross-engine overlap, sampling floor) are specified in [STANDARD.md](STANDARD.md); supporting references are in the [whitepaper](whitepaper/).

## The three layers

- **Layer A — binary gates** (pass/fail, no score): AI crawler access, server-side rendering, reachability, entity consistency, contact & trust, answerable content. → *specified in the standard; no gate-checker code yet.* The bundled `audit_engine` is the older v1 readiness checker that predates these gates — useful hygiene, not a gate verdict.
- **Layer B — outcome profile** (8 dimensions, each with CI): mention rate & share of voice · citation share & quality · citation influence · position & recommendation · factual accuracy · sentiment & narrative · retrieval eligibility & evidence density · third-party mention footprint. → *partially runnable here:* `metrics` implements B1, B2 (partial) and B4 on your sampled answers; B3 is a note only; B5–B8 are specified, not implemented.
- **Layer C — conditional dimensions**: conversion & traffic, agentic-commerce readiness, freshness & latency. Measured only when applicable — **marked N/A, never scored 0**. → *specified in the standard; no reference code yet.*

Full specification: [STANDARD.md](STANDARD.md) (Chinese; translation contributions welcome — see [Contributing](#contributing)).

## Implementation status

| Standard component | Code in this repo |
|---|---|
| Layer A gates (A1–A6, pass/fail) | ❌ Not implemented. `audit_engine` is the v1 checker: ~30 signals, five weighted categories, one 0–100 `total_score`. Several gates (e.g. server-side rendering, entity consistency) have no corresponding check, and some scored signals (llms.txt, JSON-LD) are only recommendations in v2, not gates |
| B1 mention rate & share of voice | ✅ Implemented, with `n` and bootstrap 95% CI |
| B2 citation share & ghost-citation rate | ⚠️ Partial — no citation-source tiering, no co-citation analysis |
| B3 citation influence | ❌ Note only (`b3_note` in the output); needs per-sentence influence scores, outside the current CSV format |
| B4 position & recommendation | ✅ Implemented: PAWC, mean position, Top-3 rate, recommendation rate, shortlist rate |
| B5 factual accuracy · B6 sentiment & narrative · B7 retrieval eligibility & evidence density · B8 third-party footprint | ❌ Specified only — no code, no CSV fields |
| Layer C (C1–C3) | ❌ Specified only |
| Engine samplers / prompt sets / disclosure-block generation | ❌ Not bundled — you collect the answers; this repo standardizes how they are measured |
| Sampling discipline (≥7 samples/prompt/day, per-engine reporting) | ⚠️ Specified, not enforced by the code: `metrics` does not warn on small samples, and its default output pools all engines — always report with `--by-engine` (see Quick start) |

## The blended-score question (read this before quoting a number)

v2 exists to end one specific confusion: a single blended 0–100 "AI visibility score" hides *where* you are weak and carries no uncertainty, so v2 reports an 8-dimension profile with confidence intervals instead — **there is no v2 total score, by design.**

So why does `audit_engine` print a `total_score`? Because it is the **v1** readiness checker, kept as a hygiene tool: it scores website artifacts (bot access, machine-readable surface, entity & content structure, performance basics, trust & contact) with published category weights. Read it as "is anything obviously broken for AI crawlers?", never as "how visible is this brand in AI answers?" — only sampled answers (Layer B) can say that. If you quote the v1 score, quote it as a v1 readiness score, with the date it was fetched (`fetched_at`).

## Quick start

Zero dependencies. Python 3.10+. Steps 2–3 run fully offline; step 1 fetches the target site (homepage as a browser and as AI crawlers, plus robots.txt / llms.txt / sitemap.xml and a few well-known paths).

```bash
git clone https://github.com/ieyer/ai-visibility-standard
cd ai-visibility-standard

# 1) Run the v1 readiness checker on a website (replace with your domain).
#    This is a hygiene check with a legacy 0-100 score - NOT the Layer A
#    gates and NOT a visibility measurement. Needs network access.
python -m audit_engine your-domain.com

# 2) Compute the implemented Layer B metrics (B1, B2 partial, B4) from
#    sampled AI answers in CSV form. The bundled example is synthetic;
#    swap in your own CSV with the same columns (see below).
#    Always use --by-engine (or --engine <name>) for reporting: without
#    it, metrics pools all engines into one "all" summary, which the
#    standard forbids for reported numbers.
python -m metrics examples/synthetic_runs.csv --by-engine

# 3) Run the offline test suite (no network)
python -m unittest discover -s tests -v
```

### Input CSV format (step 2)

One row = one prompt × one engine × one sampling run. Required columns:

```
run_id,engine,prompt_id,brand_mentioned,brand_cited,position,recommended,shortlisted,cited_words,total_citations,all_brand_mentions
```

`brand_mentioned` / `brand_cited` / `recommended` / `shortlisted` are 0/1 flags; `position` is the 1-based position of the first brand mention (empty if not mentioned); `cited_words` is the number of answer words attributed to sentences citing the brand (0 if not cited); `total_citations` and `all_brand_mentions` are per-answer totals. The full column spec is in the docstring at the top of [`metrics/metrics.py`](metrics/metrics.py).

> ⚠️ The bundled example (60 rows: 10 prompts × 2 engines × 3 runs) is **below the standard's sampling floor** of ≥7 samples per prompt per day. It demonstrates format only — its confidence intervals are not reportable measurements.

### What the output looks like

Both commands print JSON.

**Step 1 (`audit_engine`)** — field names below are exact; values are illustrative:

```json
{
  "domain": "your-domain.com",
  "total_score": 72,
  "categories": {
    "robots_access":      { "label_en": "Bot accessibility",        "score": 80, "checks": [ "..." ] },
    "machine_readable":   { "label_en": "Machine-readable surface", "score": 65, "checks": [ "..." ] },
    "entity_structure":   { "label_en": "Entity & content structure", "score": 70, "checks": [ "..." ] },
    "performance_basics": { "label_en": "Performance & basics",     "score": 75, "checks": [ "..." ] },
    "trust_contact":      { "label_en": "Trust & contact",          "score": 60, "checks": [ "..." ] }
  },
  "top_issues": [ { "id": "...", "status": "fail", "detail_en": "...", "category": "..." } ],
  "fetched_at": "2026-01-01T00:00:00+00:00"
}
```

Each check carries `id`, bilingual labels/details and a `status` (`pass` / `warn` / `fail` / `info`); `top_issues` lists up to the 5 most severe `fail`/`warn` checks. If the site is unreachable, you get `"total_score": null` plus `error` / `error_en` instead of an exception. Remember: this score is v1 readiness hygiene, not visibility.

**Step 2 (`metrics --by-engine`)** — one block per engine; field names exact, values illustrative:

```json
{
  "chatgpt": {
    "engine": "chatgpt",
    "n_runs": 30,
    "n_prompts": 10,
    "engines": ["chatgpt"],
    "b1_mention_rate":        { "value": 0.40, "n": 30, "ci95": [0.23, 0.59] },
    "b1_share_of_voice":      { "value": 0.18, "n": 30, "ci95": [0.10, 0.27] },
    "b2_citation_share":      { "value": 0.12, "n": 30, "ci95": [0.06, 0.19] },
    "b2_ghost_citation_rate": { "value": 0.25, "n": 12, "ci95": [0.00, 0.50] },
    "b3_note": "引用影响（吸收度）需逐句影响分，不在本 CSV 口径内；见 STANDARD.md B3。",
    "b4_pawc":                { "value": 9.31, "n": 12, "ci95": [4.02, 15.87] },
    "b4_mean_position":       { "value": 2.40, "n": 12, "ci95": [1.67, 3.25] },
    "b4_top3_rate":           { "value": 0.75, "n": 12, "ci95": [0.50, 1.00] },
    "b4_recommendation_rate": { "value": 0.20, "n": 30, "ci95": [0.07, 0.37] },
    "b4_shortlist_rate":      { "value": 0.30, "n": 30, "ci95": [0.13, 0.47] }
  },
  "perplexity": { "...": "same shape, computed only from perplexity runs" }
}
```

Every metric carries `value`, `n` (its denominator) and `ci95` (bootstrap 95% CI, 10,000 resamples, fixed seed by default) — a number without its sample size and interval is not a result under this standard. Empty samples return `null` with `"ci95": [null, null]`; this code never invents a number.

### Export formats (JSON / CSV / Markdown)

Both CLIs print JSON by default (schema unchanged). Use `--format` to switch
and `--output` to write a file; `--lang zh|en` affects Markdown only. CSV is a
long/tidy table (one row per check / per metric); columns are append-only.
Cells starting with `= + - @` etc. are prefixed with `'` to neutralise
spreadsheet formula injection.

```bash
python -m audit_engine example.com --format md --lang en --output report.md
python -m audit_engine example.com --format csv > checks.csv
python -m metrics examples/synthetic_runs.csv --by-engine --format csv > metrics.csv
python -m metrics examples/synthetic_runs.csv --format md
```

- Audit CSV columns: `domain,fetched_at,total_score,category,category_score,check_id,label_zh,label_en,status,detail,detail_en,is_top_issue,top_issue_rank` (one `status=error` row when the site is unreachable)
- Metrics CSV columns: `engine,n_runs,n_prompts,metric,metric_label_zh,metric_label_en,value,n,ci95_low,ci95_high,note` (9 metrics + a `b3_citation_influence` note row)
- Copying `audit_engine/audit.py` standalone now also requires `audit_engine/export.py`.

## Repository layout

```
├── STANDARD.md      The standard v2: layers A/B/C, sampling discipline, gap→fix mapping (Chinese)
├── whitepaper/      Whitepaper v1.1 (Chinese full text, English executive summary)
├── audit_engine/    v1 readiness checker: ~30 signals, five weighted categories, 0–100 score (pure standard library)
├── metrics/         Layer B reference metrics — B1, B2 (partial), B4 + bootstrap CI (pure standard library)
├── examples/        Synthetic sample data (60 rows, fully fictional, fixed seed; below the sampling floor — format demo only)
└── tests/           Offline tests (audit engine + metrics)
```

## Honest limits

- Example data is synthetic — this repo contains no real panel measurements, and the example's sample size is below the standard's own ≥7-per-prompt floor.
- No engine samplers are bundled. Collecting answers from ChatGPT / Gemini / Perplexity etc. is your pipeline (or a contribution — see below); this repo standardizes how the collected answers are measured.
- `audit_engine` is a v1 readiness hygiene check. It is **not** the Layer A gate evaluation and **not** a proxy for visibility; that confusion is exactly what v2 was written to end.
- Only part of Layer B is implemented (B1, B2 partial, B4). B3 is a note, B5–B8 and Layer C are specification only — see [Implementation status](#implementation-status).
- The code does not enforce the sampling discipline: it will happily compute intervals from too few samples, and without `--by-engine` it pools engines. Reporting discipline is on you until the code catches up.
- The standard guarantees method, not rankings. Anyone promising you a guaranteed AI ranking is selling something else.

## Contributing

Issues and PRs welcome — especially: new engine samplers, a Layer A gate checker, B3/B5–B8 reference implementations, translations of the standard, and reproductions that *disagree* with our numbers (attach the prompt set, sample size, and raw answers so the disagreement is checkable). See [CONTRIBUTING.md](CONTRIBUTING.md).

If this methodology is useful to you, a ⭐ star helps other GEO practitioners find it — and tells us which layer to build next.

## License

MIT. Built by [Negency](https://www.negency.com) — AI visibility measurement for brands going global.
