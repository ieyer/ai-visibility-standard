# Engine adapters — Kimi / DeepSeek (China panel, offline)

Normalization layer only: archived raw answers in, the existing
11-column runs CSV + sidecar JSONL out. **No live API calls, no
login, no scraping.** Collection happens outside this package, under
each engine's terms and authorization, verified per face first.

## Faces (frozen registry, append-only)

`kimi-api-zh`, `kimi-web-zh`, `deepseek-api-zh`, `deepseek-web-zh`,
each optionally suffixed `-search`, `-thinking`, or
`-search-thinking`. Search/thinking modes are separate faces; never
mix them. Model version goes to the sidecar, not the face name — but
a model-version change means a new face and a bridge round before the
series continues. Chinese-panel numbers are reported per face and are
never merged with Western-engine numbers or into a mixed total.

## Usage (offline)

```bash
python -m metrics.adapters.normalize \
  --input archived.jsonl --config brand.json \
  --out-csv runs.csv --out-sidecar sidecar.jsonl \
  --out-quarantine quarantine.jsonl
python -m metrics runs.csv --by-engine
```

- `archived.jsonl`: one flat record per run — `engine` (registered
  face), `prompt_id`, `body`, optional `reasoning`, `citations`
  (`url` / `title` / `attributed_text`), `model_version`,
  `search_mode`, `thinking_mode`, `status`, human `coding`, and
  disclosure fields (`collected_at`, `login_state`, `ip_region`,
  `prompt_set_version`).
- `brand.json`: `canonical`, `aliases`, `owned_domains`,
  `owned_url_prefixes` (pre-verified brand-owned platform accounts),
  `competitors` (canonical → aliases), `alias_table_version`.
  Register aliases before sampling; changing the table means
  re-coding archived raw answers and bridging.
- Library use: `metrics.adapters.kimi.extract_raw(payload, ...)` /
  `deepseek.extract_raw(...)` for archived API-shaped payloads, then
  `normalize_batch(...)`.

## Coding discipline

- Mentions, position, recommendation and shortlist come from the
  answer **body** only — never reasoning traces, citation lists,
  follow-up suggestions or disclaimers. A brand appearing only in
  citations is a ghost citation (`brand_mentioned=0, brand_cited=1`).
- `position` is the rank among distinct brands first mentioned in the
  body, not a character offset or citation index.
- `brand_cited` requires a brand-owned domain or a pre-verified
  brand-owned platform account; third-party reposts do not count.
  Citations are de-duplicated by normalized URL.
- `cited_words` (Chinese faces) = Han characters + Latin/digit
  tokens over spans explicitly attributed to a brand citation. If a
  face gives no span attribution, PAWC is marked not computable in
  the sidecar — never estimated. Chinese-face PAWC is never compared
  directly with English-face PAWC.
- Recommendation/shortlist: human coding wins; rule heuristics
  (negated and conditional sentences code 0) fill gaps and are marked
  `coder=rule-v1` for audit and sampled double-coding.
- Invalid runs (refusal, empty, truncated, filtered, collection
  failure) and consistency violations are quarantined with reasons
  and excluded from denominators — never coded as zero mentions.
  Report quarantine counts in the disclosure block.
- No-citation faces: B2 is "not applicable", reported separately,
  never merged with citation faces. B1/B4 still apply.
- B3/B5–B8 are not computed by this layer; the sidecar only archives
  raw material (citation platforms, spans) for those workflows. No
  proxy variables under existing metric names.

## UNKNOWN — verify against public docs before reporting

Per engine/face: web-search support in the API; structured citation
return (URL/title/span mapping); web citation display form;
reasoning/body separability; model-version identifier; sampling
authorization and terms; crawler UA for the Layer-A China checklist.
Until a face's citation return is verified, keep
`--citation-mode unknown` (sidecar `b2_status` stays unverified).
Sample at least 7 runs per prompt per day (8 for citation analysis)
or label results "insufficient sample, for reference only".
