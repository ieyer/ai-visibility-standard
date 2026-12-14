# AI Visibility Standard — measure what AI engines actually say about your brand

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#quick-start)
[![Tests](https://img.shields.io/badge/tests-offline%20unittest-lightgrey.svg)](#quick-start)

**Most "GEO tools" check whether your website is *ready* for AI. This standard measures the *result*: how often ChatGPT, Gemini, Perplexity and friends actually mention, cite and recommend your brand — with confidence intervals, per engine, per language.**

Open methodology, open formulas, open code. Anyone can audit, reproduce, or refute it.

> 中文版：[README.zh.md](README.zh.md) · Whitepaper: [whitepaper/](whitepaper/) · Live free check: https://www.negency.com/en/audit/

## Why this exists

| | Typical readiness checker | This standard (v2) |
|---|---|---|
| What it measures | Your website's artifacts (robots.txt, schema, llms.txt) | AI answers themselves: mentions, citations, rank, accuracy |
| Score | One blended 0–100 number, weights hidden | No blended score — an 8-dimension profile, each with bootstrap 95% CI |
| Engines | Mixed together | Reported per engine / model / language / surface (cross-engine domain overlap is only Jaccard ≈ 0.10–0.25) |
| Uncertainty | None | Every ratio ships with `n` and a 95% CI; changes inside the noise floor are not reported as movement |
| Sampling | One-off snapshot | Frozen, versioned prompt sets; ≥7 samples per prompt per day; full disclosure block in every report |

## The three layers

- **Layer A — binary gates** (pass/fail, no score): AI crawler access, server-side rendering, reachability, entity consistency, contact & trust, answerable content.
- **Layer B — outcome profile** (8 dimensions, each with CI): mention rate & share of voice, citation share & quality, citation influence, position & recommendation, factual accuracy, sentiment & narrative, retrieval eligibility & evidence density, third-party mention footprint.
- **Layer C — conditional dimensions**: conversion & traffic, agentic-commerce readiness, freshness & latency. Measured only when applicable — marked N/A, never scored 0.

Full specification: [STANDARD.md](STANDARD.md).

## Quick start

Zero dependencies. Python 3.10+.

```bash
git clone https://github.com/ieyer/ai-visibility-standard
cd ai-visibility-standard

# 1) Audit a website against the Layer A gates
python -m audit_engine example.com

# 2) Compute Layer B outcome metrics from sampled AI answers (CSV)
python -m metrics examples/synthetic_runs.csv --by-engine

# 3) Run the offline test suite
python -m unittest discover -s tests -v
```

Output is JSON. Every metric carries `value`, `n` (denominator) and `ci95`. Empty samples return `null` — this code never invents a number.

## Repository layout

```
├── STANDARD.md      The standard: layers A/B/C, sampling discipline, gap→fix mapping
├── whitepaper/      Whitepaper v1.1 (Chinese full text, English executive summary)
├── audit_engine/    Layer A gate checker (pure standard library)
├── metrics/         Layer B outcome metrics + bootstrap CI (pure standard library)
├── examples/        Synthetic sample data (60 rows, fully fictional, fixed seed)
└── tests/           Offline tests (audit engine + metrics)
```

## Honest limits

- Example data is synthetic — this repo contains no real panel measurements.
- `audit_engine` is a readiness hygiene check (Layer A). It is **not** a proxy for visibility; that is exactly the confusion v2 was written to end.
- The standard guarantees method, not rankings. Anyone promising you a guaranteed AI ranking is selling something else.

## Contributing

Issues and PRs welcome — especially: new engine samplers, translations of the standard, and reproductions that *disagree* with our numbers. See [CONTRIBUTING.md](CONTRIBUTING.md).

If this methodology is useful to you, a ⭐ star helps other GEO practitioners find it.

## License

MIT. Built by [Negency](https://www.negency.com) — AI visibility measurement for brands going global.
