"""Normalize archived Kimi / DeepSeek answers into the metrics CSV schema.

Scope and discipline (see STANDARD.md, China panel):

- Offline only. Input is an archived raw answer collected under
  authorization; this module never calls an API, logs in, or scrapes.
- Output rows use the existing 11-column schema unchanged, so
  ``python -m metrics runs.csv --by-engine`` works as-is. Disclosure and
  extension fields go to a sidecar JSONL keyed by ``run_id``.
- Mention / position / recommendation / shortlist are coded from the
  answer *body* only. Reasoning traces, citation lists, follow-up
  suggestions and disclaimers never count as mentions.
- ``cited_words`` for Chinese faces is frozen as: Han character count +
  Latin/digit token count, over body spans explicitly attributed to a
  brand citation. Chinese-face PAWC must never be compared directly
  with English-face PAWC.
- Invalid runs (refusal, empty, truncated, filtered, collection
  failure) are quarantined with reasons; they never enter the CSV and
  are never coded as zero mentions.
- Whether each engine API returns structured citations is UNKNOWN
  until verified against public docs; until then the sidecar marks
  ``b2_status`` as unverified and B2 must not be reported as settled.

Zero dependencies, Python 3.10+.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

CSV_COLUMNS = (
    "run_id",
    "engine",
    "prompt_id",
    "brand_mentioned",
    "brand_cited",
    "position",
    "recommended",
    "shortlisted",
    "cited_words",
    "total_citations",
    "all_brand_mentions",
)

# Frozen face registry: <engine>-<surface>-<lang>. Model version never
# enters the face name (it goes to the sidecar), but a model-version
# change means a new face and requires a bridge round before the
# series can continue. Names are append-only; renaming breaks series.
ENGINE_FACES = {
    "kimi-api-zh": {"engine": "kimi", "surface": "api", "lang": "zh"},
    "kimi-web-zh": {"engine": "kimi", "surface": "web", "lang": "zh"},
    "deepseek-api-zh": {"engine": "deepseek", "surface": "api", "lang": "zh"},
    "deepseek-web-zh": {"engine": "deepseek", "surface": "web", "lang": "zh"},
}

# Search / thinking modes are separate faces, never mixed into one face.
_FACE_SUFFIXES = ("", "-search", "-thinking", "-search-thinking")

INVALID_STATUSES = {"refused", "empty", "truncated", "filtered", "failed"}

_NO_CITATION_MODES = {"off", "none", "no_citation", "disabled"}

# Citation-source platform labels for the China panel sidecar.
_PLATFORM_BY_HOST_SUFFIX = (
    ("mp.weixin.qq.com", "wechat_official_account"),
    ("baijiahao.baidu.com", "baijiahao"),
    ("baike.baidu.com", "baidu_baike"),
    ("douyin.com", "douyin"),
    ("toutiao.com", "toutiao"),
    ("zhihu.com", "zhihu"),
    ("sohu.com", "sohu"),
    ("bilibili.com", "bilibili"),
    ("csdn.net", "csdn"),
)

_REFERENCE_TAIL_RE = re.compile(
    r"\n\s*(?:#{1,6}\s*)?(?:参考资料|引用来源|参考来源|来源列表|References)\s*[:：]?\s*\n",
    re.IGNORECASE,
)
_HAN_RE = re.compile(r"[㐀-䶿一-鿿]")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
_SENTENCE_SPLIT_RE = re.compile(r"[。！？!?\n]+")

_RECOMMEND_MARKERS = ("推荐", "首选", "建议选择", "建议选", "值得买", "值得入手", "优先考虑")
_RECOMMEND_NEGATIONS = ("不推荐", "不建议", "不要选", "别选", "避免", "慎选", "不值得")
_RECOMMEND_CONDITIONALS = ("如果", "预算充足", "预算允许", "可选", "可考虑", "也可以")
_SHORTLIST_MARKERS = ("对比", "候选", "入围", "短名单", "备选", "几款", "以下几")


def validate_engine_face(name: str) -> dict | None:
    """Return face metadata for a registered face name, else None."""
    for base, meta in ENGINE_FACES.items():
        for suffix in _FACE_SUFFIXES:
            if name == base + suffix:
                return {**meta, "face": name, "mode_suffix": suffix.lstrip("-")}
    return None


@dataclass
class BrandConfig:
    """Pre-registered brand / alias / owned-source table (versioned).

    Changing this table is a coding-rule change: archived raw answers
    must be re-coded and bridged, not silently continued.
    """

    canonical: str
    aliases: tuple[str, ...] = ()
    owned_domains: tuple[str, ...] = ()
    # Pre-verified brand-owned platform accounts, as URL prefixes.
    # Third-party reposts of brand content do NOT count as brand cited.
    owned_url_prefixes: tuple[str, ...] = ()
    # Competitor canonical name -> aliases, for position / SoV coding.
    competitors: dict[str, tuple[str, ...]] = field(default_factory=dict)
    alias_table_version: str = "aliases-v1"

    @classmethod
    def from_dict(cls, data: dict) -> "BrandConfig":
        return cls(
            canonical=data["canonical"],
            aliases=tuple(data.get("aliases", ())),
            owned_domains=tuple(d.lower() for d in data.get("owned_domains", ())),
            owned_url_prefixes=tuple(data.get("owned_url_prefixes", ())),
            competitors={
                name: tuple(aliases)
                for name, aliases in data.get("competitors", {}).items()
            },
            alias_table_version=data.get("alias_table_version", "aliases-v1"),
        )

    def all_brands(self) -> dict[str, tuple[str, ...]]:
        brands = {self.canonical: (self.canonical, *self.aliases)}
        for name, aliases in self.competitors.items():
            brands[name] = (name, *aliases)
        return brands

    def target_aliases(self) -> tuple[str, ...]:
        return (self.canonical, *self.aliases)


@dataclass
class Citation:
    url: str = ""
    title: str = ""
    platform: str = ""
    # Body span explicitly attributed to this citation. Only this counts
    # toward cited_words; a source snippet is not an attributed span.
    attributed_text: str = ""
    snippet: str = ""


@dataclass
class RawRun:
    """One archived raw answer: one prompt x one face x one sample."""

    engine: str
    prompt_id: str
    body: str
    reasoning: str = ""  # stored, never coded
    citations: list[Citation] = field(default_factory=list)
    model_version: str = "unknown"
    prompt_set_version: str = ""
    collected_at: str = ""
    collection_method: str = "archived_response"
    login_state: str = "unknown"
    ip_region: str = "unknown"
    search_mode: str = "unknown"
    thinking_mode: str = "unknown"
    status: str = "ok"  # ok | refused | empty | truncated | filtered | failed
    # Human coding, e.g. {"recommended": 1, "shortlisted": 0, "coder": "alice"}.
    # Missing flags fall back to rule heuristics (coder="rule-v1").
    coding: dict = field(default_factory=dict)
    run_id: str = ""


@dataclass
class NormalizedRun:
    row: dict
    sidecar: dict


@dataclass
class QuarantinedRun:
    run_id: str
    engine: str
    prompt_id: str
    reasons: list[str]
    raw_hash: str


@dataclass
class NormalizeResult:
    rows: list[dict] = field(default_factory=list)
    sidecars: list[dict] = field(default_factory=list)
    quarantined: list[QuarantinedRun] = field(default_factory=list)
# --- text / URL helpers -------------------------------------------------


def normalize_url(url: str) -> str:
    """Canonical form for citation de-duplication."""
    parsed = urlparse(url.strip())
    if not parsed.netloc:
        return url.strip().rstrip("/")
    query = urlencode(
        [(k, v) for k, v in parse_qsl(parsed.query) if not k.startswith("utm_")]
    )
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            "",
            query,
            "",
        )
    )


def citation_platform(url: str) -> str:
    host = urlparse(url).netloc.lower()
    for suffix, label in _PLATFORM_BY_HOST_SUFFIX:
        if host == suffix or host.endswith("." + suffix):
            return label
    return host or "unknown"


def count_cited_units(text: str) -> int:
    """Chinese cited_words unit: Han characters + Latin/digit tokens."""
    return len(_HAN_RE.findall(text)) + len(_TOKEN_RE.findall(text))


def strip_reference_tail(body: str) -> tuple[str, bool]:
    """Drop a trailing reference-list section from the body, if present.

    Brands appearing only in the reference list are ghost citations,
    not mentions. Returns (body, stripped).
    """
    match = _REFERENCE_TAIL_RE.search(body)
    if match and match.start() > 0:
        return body[: match.start()].rstrip(), True
    return body, False


def find_brand_order(body: str, config: BrandConfig) -> list[str]:
    """Distinct brands in order of first body mention (alias-normalized)."""
    lowered = body.lower()
    first_offset: dict[str, int] = {}
    for canonical, aliases in config.all_brands().items():
        offsets = [
            lowered.find(alias.lower())
            for alias in aliases
            if alias and lowered.find(alias.lower()) >= 0
        ]
        if offsets:
            first_offset[canonical] = min(offsets)
    # Deterministic tie-break on canonical name for identical offsets.
    return sorted(first_offset, key=lambda name: (first_offset[name], name))


def _sentences_with_alias(body: str, aliases: tuple[str, ...]) -> list[str]:
    lowered_aliases = [a.lower() for a in aliases if a]
    return [
        sentence
        for sentence in _SENTENCE_SPLIT_RE.split(body)
        if any(alias in sentence.lower() for alias in lowered_aliases)
    ]


def suggest_recommended(body: str, aliases: tuple[str, ...]) -> int:
    """Rule heuristic only; human coding overrides it.

    Negated ("不推荐") and conditional ("预算充足可选") sentences do
    not count as an explicit recommendation.
    """
    for sentence in _sentences_with_alias(body, aliases):
        if any(marker in sentence for marker in _RECOMMEND_NEGATIONS):
            continue
        if not any(marker in sentence for marker in _RECOMMEND_MARKERS):
            continue
        strong = "首选" in sentence or "强烈推荐" in sentence
        if not strong and any(m in sentence for m in _RECOMMEND_CONDITIONALS):
            continue
        return 1
    return 0


def suggest_shortlisted(body: str, aliases: tuple[str, ...]) -> int:
    """Rule heuristic only; human coding overrides it."""
    for sentence in _sentences_with_alias(body, aliases):
        if any(marker in sentence for marker in _SHORTLIST_MARKERS):
            return 1
    return 0


def is_owned_citation(citation: Citation, config: BrandConfig) -> bool:
    if citation.url and any(
        citation.url.startswith(prefix) for prefix in config.owned_url_prefixes
    ):
        return True
    host = urlparse(citation.url).netloc.lower()
    return any(
        host == domain or host.endswith("." + domain)
        for domain in config.owned_domains
    )


def dedupe_citations(citations: list[Citation]) -> list[Citation]:
    seen: dict[str, Citation] = {}
    for citation in citations:
        if citation.url:
            key = "url:" + normalize_url(citation.url)
        else:
            key = f"title:{citation.platform}:{citation.title}"
        existing = seen.get(key)
        if existing is None:
            seen[key] = citation
        elif not existing.attributed_text and citation.attributed_text:
            # Same source cited twice: keep the attributed span.
            seen[key] = citation
    return list(seen.values())


def raw_hash(raw: RawRun) -> str:
    payload = {
        "engine": raw.engine,
        "prompt_id": raw.prompt_id,
        "body": raw.body,
        "reasoning": raw.reasoning,
        "citations": [vars(c) for c in raw.citations],
        "model_version": raw.model_version,
        "collected_at": raw.collected_at,
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _default_run_id(raw: RawRun, digest: str) -> str:
    prompt = re.sub(r"[^A-Za-z0-9_-]+", "-", raw.prompt_id)
    return f"{raw.engine}-{prompt}-{digest[:12]}"
# --- validation (STANDARD section 7) ------------------------------------


def validate_row(row: dict) -> list[str]:
    """Semantic consistency checks; any failure quarantines the run."""
    errors: list[str] = []
    for flag in ("brand_mentioned", "brand_cited", "recommended", "shortlisted"):
        if row[flag] not in (0, 1):
            errors.append(f"{flag}_not_binary")
    for count in ("cited_words", "total_citations", "all_brand_mentions"):
        if not isinstance(row[count], int) or row[count] < 0:
            errors.append(f"{count}_invalid")
    position = row["position"]
    if row["brand_mentioned"] == 1:
        if position is None or position < 1:
            errors.append("mentioned_without_position")
        elif position > row["all_brand_mentions"]:
            errors.append("position_exceeds_all_brand_mentions")
    elif position is not None:
        errors.append("position_without_mention")
    if row["recommended"] == 1 and row["brand_mentioned"] != 1:
        errors.append("recommended_without_mention")
    if row["shortlisted"] == 1 and row["brand_mentioned"] != 1:
        errors.append("shortlisted_without_mention")
    if row["cited_words"] > 0 and row["brand_cited"] != 1:
        errors.append("cited_words_without_brand_citation")
    if row["brand_cited"] == 1 and row["total_citations"] < 1:
        errors.append("brand_cited_without_citations")
    return errors


# --- core normalization ---------------------------------------------------


def normalize_run(
    raw: RawRun,
    config: BrandConfig,
    *,
    coding_rule_version: str = "cn-panel-v1",
    citation_mode: str = "unknown",  # unknown | verified | none
    expected_model_version: str | None = None,
) -> NormalizedRun | QuarantinedRun:
    digest = raw_hash(raw)
    run_id = raw.run_id or _default_run_id(raw, digest)

    def quarantine(reasons: list[str]) -> QuarantinedRun:
        return QuarantinedRun(run_id, raw.engine, raw.prompt_id, reasons, digest)

    face = validate_engine_face(raw.engine)
    if face is None:
        return quarantine(["unregistered_engine_face"])
    if raw.status in INVALID_STATUSES:
        return quarantine([f"invalid_run_{raw.status}"])
    if raw.status != "ok":
        return quarantine([f"unknown_status_{raw.status}"])
    if not raw.body.strip():
        return quarantine(["invalid_run_empty"])
    if (
        expected_model_version
        and raw.model_version != "unknown"
        and raw.model_version != expected_model_version
    ):
        # Model-version change = new face; bridge before continuing.
        return quarantine(["model_version_changed_new_face_required"])

    body, tail_stripped = strip_reference_tail(raw.body)
    brand_order = find_brand_order(body, config)
    mentioned = config.canonical in brand_order
    position = brand_order.index(config.canonical) + 1 if mentioned else None

    citations = dedupe_citations(raw.citations)
    brand_citations = [c for c in citations if is_owned_citation(c, config)]
    brand_cited = 1 if brand_citations else 0
    attributed_spans = {
        c.attributed_text.strip() for c in brand_citations if c.attributed_text.strip()
    }
    cited_words = sum(count_cited_units(span) for span in attributed_spans)

    coding = raw.coding or {}
    heuristic_used = False
    if "recommended" in coding:
        recommended = int(coding["recommended"])
    elif mentioned:
        recommended = suggest_recommended(body, config.target_aliases())
        heuristic_used = True
    else:
        recommended = 0
    if "shortlisted" in coding:
        shortlisted = int(coding["shortlisted"])
    elif mentioned:
        shortlisted = suggest_shortlisted(body, config.target_aliases())
        heuristic_used = True
    else:
        shortlisted = 0
    coder = coding.get("coder") or ("rule-v1" if heuristic_used else "human-unspecified")

    row = {
        "run_id": run_id,
        "engine": raw.engine,
        "prompt_id": raw.prompt_id,
        "brand_mentioned": 1 if mentioned else 0,
        "brand_cited": brand_cited,
        "position": position,
        "recommended": recommended,
        "shortlisted": shortlisted,
        "cited_words": cited_words,
        "total_citations": len(citations),
        "all_brand_mentions": len(brand_order),
    }
    errors = validate_row(row)
    if errors:
        return quarantine(errors)

    no_citation_face = (
        citation_mode == "none" or raw.search_mode.lower() in _NO_CITATION_MODES
    )
    warnings: list[str] = []
    pawc_computable = True
    if brand_cited and mentioned and not attributed_spans:
        # Cited but no span-level attribution: never estimate cited_words.
        pawc_computable = False
        warnings.append("brand_cited_without_attributed_span_pawc_not_computable")
    if citation_mode == "unknown" and not no_citation_face:
        warnings.append("face_citation_return_unverified_b2_unknown")
    if coder == "human-unspecified":
        warnings.append("human_coding_without_coder_id")

    sidecar = {
        "run_id": run_id,
        "engine": raw.engine,
        "surface": face["surface"],
        "lang": face["lang"],
        "model_version": raw.model_version,
        "prompt_set_version": raw.prompt_set_version,
        "collected_at": raw.collected_at,
        "collection_method": raw.collection_method,
        "login_state": raw.login_state,
        "ip_region": raw.ip_region,
        "search_mode": raw.search_mode,
        "thinking_mode": raw.thinking_mode,
        "citation_platforms": [
            c.platform or citation_platform(c.url) for c in citations
        ],
        "brand_citation_urls": [c.url for c in brand_citations],
        "b2_applicable": not no_citation_face,
        "b2_status": (
            "not_applicable_no_citation_mode"
            if no_citation_face
            else "unverified_face_citation_return_unknown"
            if citation_mode == "unknown"
            else "ok"
        ),
        "pawc_computable": pawc_computable,
        "cited_words_unit": "han_chars_plus_latin_digit_tokens",
        "reference_tail_stripped": tail_stripped,
        "raw_hash": digest,
        "coder": coder,
        "coding_rule_version": coding_rule_version,
        "alias_table_version": config.alias_table_version,
        "warnings": warnings,
    }
    return NormalizedRun(row=row, sidecar=sidecar)


def normalize_batch(
    raws: list[RawRun],
    config: BrandConfig,
    *,
    coding_rule_version: str = "cn-panel-v1",
    citation_mode: str = "unknown",
    expected_model_versions: dict[str, str] | None = None,
) -> NormalizeResult:
    result = NormalizeResult()
    seen_run_ids: set[str] = set()
    expected = expected_model_versions or {}
    for raw in raws:
        outcome = normalize_run(
            raw,
            config,
            coding_rule_version=coding_rule_version,
            citation_mode=citation_mode,
            expected_model_version=expected.get(raw.engine),
        )
        run_id = outcome.row["run_id"] if isinstance(outcome, NormalizedRun) else outcome.run_id
        if run_id in seen_run_ids:
            result.quarantined.append(
                QuarantinedRun(
                    run_id, raw.engine, raw.prompt_id,
                    ["duplicate_run_id"], raw_hash(raw),
                )
            )
            continue
        seen_run_ids.add(run_id)
        if isinstance(outcome, NormalizedRun):
            result.rows.append(outcome.row)
            result.sidecars.append(outcome.sidecar)
        else:
            result.quarantined.append(outcome)
    return result
# --- archived-payload extraction (shared by kimi.py / deepseek.py) -------
#
# The exact archived shape per engine is UNKNOWN until verified against
# public docs. Extraction therefore accepts several plausible shapes
# (OpenAI-compatible choices[].message, or a flat dict) and never
# invents fields: anything absent stays empty / "unknown".

_CITATION_KEYS = ("citations", "references", "sources", "search_results")


def _content_to_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return ""


def citation_from_dict(item: object) -> Citation:
    if isinstance(item, str):
        return Citation(url=item)
    if not isinstance(item, dict):
        return Citation()
    return Citation(
        url=str(item.get("url") or item.get("link") or item.get("href") or ""),
        title=str(item.get("title") or item.get("name") or ""),
        platform=str(item.get("platform") or ""),
        attributed_text=str(
            item.get("attributed_text") or item.get("quote") or ""
        ),
        snippet=str(item.get("snippet") or ""),
    )


def extract_archived(
    payload: dict,
    *,
    engine_face: str,
    prompt_id: str,
    search_mode: str = "unknown",
    thinking_mode: str | None = None,
    collected_at: str = "",
    collection_method: str = "archived_response",
    login_state: str = "unknown",
    ip_region: str = "unknown",
    prompt_set_version: str = "",
    coding: dict | None = None,
    status: str = "ok",
) -> RawRun:
    if validate_engine_face(engine_face) is None:
        raise ValueError(f"unregistered engine face: {engine_face!r}")
    message: dict = {}
    choices = payload.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        candidate = choices[0].get("message")
        if isinstance(candidate, dict):
            message = candidate
    body = _content_to_text(
        message.get("content", payload.get("body", payload.get("content", "")))
    )
    reasoning = _content_to_text(
        message.get(
            "reasoning_content",
            payload.get("reasoning", payload.get("reasoning_content", "")),
        )
    )
    raw_citations: list = []
    for source in (message, payload):
        for key in _CITATION_KEYS:
            value = source.get(key)
            if isinstance(value, list) and value:
                raw_citations = value
                break
        if raw_citations:
            break
    return RawRun(
        engine=engine_face,
        prompt_id=prompt_id,
        body=body,
        reasoning=reasoning,
        citations=[citation_from_dict(item) for item in raw_citations],
        model_version=str(payload.get("model") or "unknown"),
        prompt_set_version=prompt_set_version,
        collected_at=collected_at,
        collection_method=collection_method,
        login_state=login_state,
        ip_region=ip_region,
        search_mode=search_mode,
        thinking_mode=thinking_mode or ("on" if reasoning else "unknown"),
        status=status,
        coding=coding or {},
    )


def raw_from_flat(data: dict) -> RawRun:
    """Build a RawRun from one flat JSONL record (offline CLI input)."""
    return RawRun(
        engine=str(data["engine"]),
        prompt_id=str(data["prompt_id"]),
        body=str(data.get("body", "")),
        reasoning=str(data.get("reasoning", "")),
        citations=[citation_from_dict(c) for c in data.get("citations", [])],
        model_version=str(data.get("model_version", "unknown")),
        prompt_set_version=str(data.get("prompt_set_version", "")),
        collected_at=str(data.get("collected_at", "")),
        collection_method=str(data.get("collection_method", "archived_response")),
        login_state=str(data.get("login_state", "unknown")),
        ip_region=str(data.get("ip_region", "unknown")),
        search_mode=str(data.get("search_mode", "unknown")),
        thinking_mode=str(data.get("thinking_mode", "unknown")),
        status=str(data.get("status", "ok")),
        coding=data.get("coding") or {},
        run_id=str(data.get("run_id", "")),
    )


# --- writers --------------------------------------------------------------


def write_csv(rows: list[dict], path: str | Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {col: ("" if row[col] is None else row[col]) for col in CSV_COLUMNS}
            )


def _write_jsonl(records: list[dict], path: str | Path) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_sidecar_jsonl(sidecars: list[dict], path: str | Path) -> None:
    _write_jsonl(sidecars, path)


def write_quarantine_jsonl(quarantined: list[QuarantinedRun], path: str | Path) -> None:
    _write_jsonl([vars(item) for item in quarantined], path)


# --- offline CLI ------------------------------------------------------------
#
# python -m metrics.adapters.normalize \
#   --input archived.jsonl --config brand.json \
#   --out-csv runs.csv --out-sidecar sidecar.jsonl \
#   --out-quarantine quarantine.jsonl
#
# Input JSONL records use the flat shape of raw_from_flat(); the config
# JSON follows BrandConfig.from_dict(). No network access anywhere.


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Normalize archived Kimi/DeepSeek answers (offline)."
    )
    parser.add_argument("--input", required=True, help="archived runs, JSONL")
    parser.add_argument("--config", required=True, help="brand/alias config, JSON")
    parser.add_argument("--out-csv", required=True)
    parser.add_argument("--out-sidecar", required=True)
    parser.add_argument("--out-quarantine", required=True)
    parser.add_argument(
        "--citation-mode",
        choices=("unknown", "verified", "none"),
        default="unknown",
        help="keep 'unknown' until the face's citation return is verified",
    )
    args = parser.parse_args(argv)

    config = BrandConfig.from_dict(
        json.loads(Path(args.config).read_text(encoding="utf-8"))
    )
    raws = [
        raw_from_flat(json.loads(line))
        for line in Path(args.input).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    result = normalize_batch(raws, config, citation_mode=args.citation_mode)
    write_csv(result.rows, args.out_csv)
    write_sidecar_jsonl(result.sidecars, args.out_sidecar)
    write_quarantine_jsonl(result.quarantined, args.out_quarantine)
    print(
        json.dumps(
            {
                "rows": len(result.rows),
                "quarantined": len(result.quarantined),
                "engines": sorted({row["engine"] for row in result.rows}),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
