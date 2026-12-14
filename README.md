# Negency AI Visibility Standard v2 — Reference Implementation

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)

The **reference implementation** of the standard defined in the *Negency AI Visibility Whitepaper*: methodology public, formulas public, code public — anyone can audit, reproduce, or refute it.

> Whitepaper v1.1 published 2026-11-25: full Chinese text in [whitepaper/whitepaper-zh.md](whitepaper/whitepaper-zh.md), English executive summary in [whitepaper/whitepaper-en.md](whitepaper/whitepaper-en.md); online version and PDF at https://www.negency.com/zh/reports/ai-visibility-whitepaper/. The full standard is in [STANDARD.md](STANDARD.md) (Chinese).

## The standard at a glance

v2 moves AI-visibility measurement from "website readiness checks" to "outcome measurement inside AI answers". There is no blended total score — only a profile with confidence intervals.

**Five design principles**: measure outcomes, not artifacts; every number carries uncertainty; per engine, per language, per surface — never blended; every gap maps to a remediation action; guarantee the method, not the result.

| Layer | Contents | Scoring |
|---|---|---|
| A | Binary gates: crawler access, server-side rendering, basic reachability, consistent entity identity, contact & trust, answerable content | Pass / fail, no score |
| B | Eight outcome dimensions: mention rate & share of voice, citation share & quality, citation influence, position & recommendation, factual accuracy, sentiment & narrative, retrieval eligibility & evidence density, third-party mention footprint | Each with bootstrap 95% CI |
| C | Conditional dimensions: conversion & traffic, agentic-commerce readiness, freshness & latency | Applicability first; not-applicable is labelled, never scored 0 |

**Sampling discipline** (violating it invalidates the report): frozen, versioned question panels; ≥7 samples per question per day; bootstrap 95% CI on every ratio; reporting per engine, model version, language, and surface; every report ships a full disclosure block (panel hash, engine & model versions, collection surface, sample count, dates, denominator definitions).

## Repository layout

```
├── STANDARD.md            Full standard (A/B/C layers, sampling discipline, gap→fix mapping)
├── whitepaper/            Whitepaper v1.1 (Chinese full text + English executive summary)
├── audit_engine/          v1 audit engine (standalone, pure stdlib)
│   └── audit.py           run_audit(domain): ~30 signals, five weighted categories
├── metrics/               v2 Layer-B outcome metrics (pure stdlib)
│   └── metrics.py         Mention rate, SoV, citation share, ghost-citation rate, PAWC + bootstrap CI
├── examples/
│   ├── synthetic_runs.csv Synthetic sample data (60 rows, entirely fictional)
│   └── generate_synthetic.py  Fixed-seed generator, reproducible
└── tests/                 Offline tests (7 audit-engine + 13 metrics)
```

## Quick start

Zero dependencies; Python 3.10+ is enough.

**Audit a website** (v1 engine, automated Layer-A gate checks):

```bash
python -m audit_engine example.com
```

JSON output: `total_score` (0–100), five category scores, `top_issues` (the 5 most severe), `fetched_at`. Unreachable sites return `total_score: null` with an error note instead of raising.

**Compute Layer-B metrics** (v2; input is a sampling-runs CSV, format documented at the top of `metrics/metrics.py`):

```bash
python -m metrics examples/synthetic_runs.csv            # all engines pooled
python -m metrics examples/synthetic_runs.csv --by-engine  # per-engine reports
python -m metrics examples/synthetic_runs.csv --engine chatgpt
```

JSON output: every metric carries `value`, `n` (denominator), and `ci95` (bootstrap 95% CI). Empty samples yield `null` — numbers are never fabricated.

**Run the tests** (fully offline):

```bash
python -m unittest discover -s tests -v
```

## Methodology notes

- **No blended total score.** Layer-B dimensions are reported separately; a total with undisclosed weights hides *where* you are weak.
- **No ratio without uncertainty.** Every ratio carries a bootstrap 95% CI; changes inside the noise floor are not reported as "up" or "down".
- **Per-engine reporting.** Cross-engine domain overlap is very low (Jaccard ≈ 0.10–0.25); blended numbers have no measurement meaning.
- **Example data is synthetic.** `examples/synthetic_runs.csv` is fixed-seed generated for demonstration only; this repo contains no real panel measurement data.
- **Role of the v1 engine.** `audit_engine` implements the v1 "readiness hygiene" check; in v2 it is demoted to a Layer-A gate check, no longer a proxy for visibility.

## Related

- Free AI-visibility check (web): https://www.negency.com/en/audit/
- MCP server docs: https://github.com/ieyer/negeny-ai-visibility — run the free check from inside Muse
- Negency: https://www.negency.com

## License

MIT, see [LICENSE](LICENSE).

Negency (Shanghai Entropy Information Technology Co., Ltd.) · https://www.negency.com
