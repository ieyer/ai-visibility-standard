# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
where a version number is published. Historical entries below use the version
names as published in the README and whitepaper (Standard v2, Whitepaper v1.1,
v1 audit engine); no release tag or date is claimed where the source documents
do not state one — such dates are marked `UNKNOWN`.

## [Unreleased]

### Added

- This changelog.
- Added `--format {json,csv,md,markdown}`, `--lang {zh,en}` and `--output` to both CLIs (`audit_engine`, `metrics`); JSON output and schema unchanged, CSV is a long table with append-only columns.
- 新增评分解释层 explain-v1（`metrics/explain.py`，可选、默认不改变现有输出）：9 指标补齐分子/分母/公式/分母口径/方向/CI 宽度/状态（含 `None` 原因）/解读/误读警告/单条敏感度，PAWC 给词数与位置折扣拆解，附逐题拆解与 Markdown 渲染；不合成综合总分。新增 `tests/test_explain.py` 覆盖审计复算、None 与真实 0 分离、状态降级、逐引擎不混合与向后兼容。

## [Standard v2 / Whitepaper v1.1] - 2026-11-25

Whitepaper v1.1 published 2026-11-25 (Chinese full text, English executive
summary; 54 references). It proposes the Negency AI Visibility Standard v2 and
open-sources its methodology and reference implementation in this repository
(MIT). The whitepaper is a living document: the standard is frozen at
publication date, and revisions with a changelog follow when the evidence
updates.

### Added

- **Standard v2 — outcome measurement instead of readiness checking.** No
  blended total score; an 8-dimension profile, each dimension reported with
  bootstrap 95% confidence intervals, per engine / model / language / surface.
- **Layer A — binary gates** (pass/fail, unscored): A1 AI crawler access,
  A2 server-side rendering, A3 basic reachability, A4 entity consistency,
  A5 contact and trust, A6 answerable content. `llms.txt`, JSON-LD, FAQ blocks
  and summary boxes are advisory items, not gates.
- **Layer B — eight outcome dimensions** (each with CI): B1 mention rate &
  share of voice, B2 citation share & quality (incl. ghost-citation rate),
  B3 citation influence (absorption), B4 position & recommendation,
  B5 factual accuracy, B6 sentiment & narrative, B7 retrieval eligibility &
  evidence density, B8 third-party mention footprint.
- **Layer C — conditional dimensions**: C1 conversion & traffic,
  C2 agentic-commerce readiness, C3 freshness & latency. Applicability is
  tested first; not-applicable is marked N/A, never scored 0.
- **China engine panel (pilot, scored separately)**: Doubao, DeepSeek, Qwen,
  Yuanbao, Kimi, ERNIE Bot; app and web sampled separately. Delivery
  feasibility was unverified at publication, so the panel is labelled a pilot,
  not a committed service.
- **Five design principles**: measure outcomes, not artifacts; every number
  carries uncertainty; per engine / language / surface, never blended; every
  gap maps to a remediation action; guarantee method, not results.
- **Sampling discipline** (a report that violates it is invalid): frozen,
  versioned prompt sets; ≥7 samples per prompt per day; bootstrap 95% CI on
  every ratio; per-engine / per-model-version / per-language / per-surface
  reporting; a full disclosure block in every report (prompt-set hash, engine
  and model versions, collection surface, sample count, date, denominator
  definitions). Changes inside the noise floor are not reported as movement.
- **`STANDARD.md`** — full specification: Layers A/B/C, sampling discipline,
  gap→fix mapping.
- **`whitepaper/`** — Whitepaper v1.1: `whitepaper-zh.md` (Chinese full text,
  54 references) and `whitepaper-en.md` (English executive summary, contents,
  key figures). Online edition and PDFs:
  https://www.negency.com/zh/reports/ai-visibility-whitepaper/
- **`metrics/`** — Layer B outcome metrics + bootstrap CI (pure standard
  library, zero dependencies, Python 3.10+): mention rate, share of voice,
  citation share, ghost-citation rate, PAWC, etc. CLI:
  `python -m metrics examples/synthetic_runs.csv [--by-engine] [--engine <name>]`.
  Output is JSON; every metric carries `value`, `n` (denominator) and `ci95`;
  empty samples return `null` — this code never invents a number.
- **`examples/`** — synthetic sample data (60 rows, fully fictional, fixed
  seed, reproducible via `generate_synthetic.py`). This repository contains no
  real panel measurements.
- **`tests/`** — offline test suite (audit engine 7 tests + metrics 13 tests),
  no network access: `python -m unittest discover -s tests -v`.
- **Bilingual README** — English `README.md` and Chinese `README.zh.md`.
- **Whitepaper v1.1 revision log (2026-11-25)**: format and content rework —
  real cover, mobile table scroll containers, contents anchor navigation,
  reference-card formatting, 5 key-figure charts, the 21.9% disclosure block,
  §1.5 condensed into a 5-group standards map, a citation-count definitions
  table in §2.3, "first-week three actions" and a v2 sample report in
  Chapter 4, a "Negency view" in every chapter; sign-off moved out of the body
  into a footer colophon. The 54 references and key figures were unchanged.
- Motivating evidence recorded in the whitepaper: on 2026-11-24 Negency's own
  website scored 100/100 on the v1 audit, while the 2026-11-23 weekly panel
  snapshot (16 prompts × 2 engines × 1 run = 32 samples) showed a 21.9%
  mention rate — a readiness score does not predict being mentioned, cited or
  recommended.

### Changed

- **The v1 audit engine is demoted, not discarded.** `audit_engine/` (see the
  v1 entry below) becomes the automated Layer A gate check in v2; it is no
  longer a proxy for visibility. v1 categories map to v2 as: crawler access →
  A1 gate; machine-readable surface → A3 gate (sitemap), with `llms.txt` and
  schema demoted to advisory; entity & content structure → A4 gate + B7
  evidence density; performance & basics → A3 gate; trust & contact → A5 gate
  (social links demoted to a binary item).
- The free v1 check is retained as an entry tool, but its output becomes
  "Layer A gate results + Layer B sampled snapshot (small sample, intervals
  labelled)" instead of a 0–100 score.

### Removed

- **The blended 0–100 total score.** v1's "total score 100" does not exist in
  v2; a single number with hidden weights hides which dimension is weak.

## [v1 audit engine] - UNKNOWN

The v1 "readiness hygiene" audit that v2 supersedes as a standard. Its
publication date is not stated in the README or whitepaper, so it is recorded
here as `UNKNOWN` rather than guessed.

### Added

- **`audit_engine/`** — standalone v1 audit engine (pure standard library):
  `run_audit(domain)`, ~30 signals, five-category weighted scoring; CLI
  `python -m audit_engine example.com` outputs JSON with `total_score`
  (0–100), five category sub-scores, `top_issues` (5 most severe) and
  `fetched_at`; an unreachable site returns `total_score: null` with an error
  note instead of raising.
- Provenance: taken from the Negency website repository (NegencyPro, commit
  `f9721f2`, `core/audit.py`); the only change is removing the Django
  dependency (standard-library `datetime` instead) — scoring logic and
  behaviour are identical.

### Deprecated

- Using the v1 score as a measure of AI visibility. It checks whether a
  website is *ready* to be read, not whether AI engines actually mention,
  cite and recommend the brand; see Standard v2 above.
