"""Doubao (豆包) normalization adapter — adapter layer only.

Safety boundary: this module NEVER opens, logs into, or operates a Doubao
account, and never collects, scrapes, or makes network requests. It only
normalizes an already-archived raw record (obtained through an authorized
path, to be verified per engine surface) into the frozen 11-column CSV row
plus a sidecar dict. Unknown platform facts (API citation structure, Web/App
citation rendering, thinking/body separability, model-version identifiers,
sampling terms, crawler UA) stay UNKNOWN until verified from public docs;
nothing here assumes them.

Implements agents/15-engines.md sections 2-7 for the pilot surfaces
``doubao-web-zh`` and ``doubao-app-zh`` (kept separate, never merged).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CSV_COLUMNS = (
    "run_id", "engine", "prompt_id", "brand_mentioned", "brand_cited",
    "position", "recommended", "shortlisted", "cited_words",
    "total_citations", "all_brand_mentions",
)

# Frozen surface registry (15-engines.md section 4). Mode surfaces
# (search/thinking on/off) must be registered explicitly by the caller via
# ``extra_allowed_engines``; free-form engine strings are quarantined so a
# typo can never silently merge or split a facet.
ALLOWED_ENGINES = frozenset({"doubao-web-zh", "doubao-app-zh"})

INVALID_STATUSES = frozenset(
    {"refused", "empty", "truncated", "filtered", "collection_failed"}
)

_TRACKING_PARAMS = frozenset(
    {"fbclid", "gclid", "spm", "from", "ref", "source"}
)
_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[._\-][A-Za-z0-9]+)*")


class QuarantineError(ValueError):
    """Run must be isolated (not written to CSV) with a recorded reason."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class BrandConfig:
    """Pre-registered alias table and owned-source registry (section 6.1).

    ``aliases`` maps canonical brand_id -> aliases (Chinese/English names,
    short forms, parent/subsidiary names), registered before sampling.
    ``owned_domains`` / ``verified_platform_accounts`` decide brand_cited;
    third-party reposts of brand content never count.
    """

    target_brand_id: str
    aliases: Mapping[str, Sequence[str]]
    owned_domains: Sequence[str] = ()
    verified_platform_accounts: Sequence[tuple[str, str]] = ()
    alias_table_version: str = ""
    coding_rule_version: str = ""

    def validate(self) -> None:
        if self.target_brand_id not in self.aliases:
            raise QuarantineError("target_brand_not_in_alias_table")
        if not self.alias_table_version or not self.coding_rule_version:
            raise QuarantineError("unversioned_alias_or_coding_rules")
        seen: dict[str, str] = {}
        for brand_id, names in self.aliases.items():
            if not names:
                raise QuarantineError(f"empty_alias_list:{brand_id}")
            for name in names:
                key = name.strip().casefold()
                if not key:
                    raise QuarantineError(f"blank_alias:{brand_id}")
                if key in seen and seen[key] != brand_id:
                    raise QuarantineError(f"ambiguous_alias:{name}")
                seen[key] = brand_id


@dataclass(frozen=True)
class NormalizedRun:
    run_id: str
    engine: str
    prompt_id: str
    brand_mentioned: int
    brand_cited: int
    position: Optional[int]
    recommended: int
    shortlisted: int
    cited_words: int
    total_citations: int
    all_brand_mentions: int
    sidecar_data: Mapping[str, Any] = field(default_factory=dict)

    def csv_row(self) -> dict[str, Any]:
        """11-column row; position empty when not mentioned (section 2)."""
        return {
            "run_id": self.run_id,
            "engine": self.engine,
            "prompt_id": self.prompt_id,
            "brand_mentioned": self.brand_mentioned,
            "brand_cited": self.brand_cited,
            "position": "" if self.position is None else self.position,
            "recommended": self.recommended,
            "shortlisted": self.shortlisted,
            "cited_words": self.cited_words,
            "total_citations": self.total_citations,
            "all_brand_mentions": self.all_brand_mentions,
        }

    def sidecar(self) -> dict[str, Any]:
        return {"run_id": self.run_id, **dict(self.sidecar_data)}


def raw_hash(raw: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_url(url: str) -> str:
    """Canonical form for citation de-duplication (section 5.1)."""
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        pass
    port = parts.port
    netloc = host
    if port and not (
        (scheme == "https" and port == 443)
        or (scheme == "http" and port == 80)
    ):
        netloc = f"{host}:{port}"
    path = re.sub(r"/+$", "", parts.path) or "/"
    query = urlencode(sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ))
    return urlunsplit((scheme, netloc, path, query, ""))


def _host_of(url: str) -> str:
    host = (urlsplit(url.strip()).hostname or "").lower()
    try:
        return host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return host


def _is_owned_host(host: str, owned_domains: Iterable[str]) -> bool:
    for domain in owned_domains:
        d = domain.strip().lower().lstrip(".")
        try:
            d = d.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            pass
        if host == d or host.endswith("." + d):
            return True
    return False


def count_cited_words(segments: Sequence[str]) -> int:
    """Frozen Chinese unit (section 6.2): Han chars + Latin/digit tokens.

    Chinese-surface PAWC is comparable only within Chinese surfaces, never
    against English-surface PAWC (reporting discipline).
    """
    total = 0
    for segment in segments:
        total += len(_HAN_RE.findall(segment))
        total += len(_TOKEN_RE.findall(_HAN_RE.sub(" ", segment)))
    return total


def _alias_pattern(alias: str) -> re.Pattern[str]:
    # Latin/digit aliases need boundaries so "GEO" does not hit "GEOLOGY";
    # Han aliases match as substrings (no word spacing in Chinese).
    if _HAN_RE.search(alias):
        return re.compile(re.escape(alias), re.IGNORECASE)
    return re.compile(
        r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


def brand_order_in_body(
    body_text: str, aliases: Mapping[str, Sequence[str]]
) -> list[str]:
    """Distinct brand_ids in first-mention order, body text only.

    Overlapping alias hits resolve to the longest alias at the earliest
    offset, so a short alias inside a longer brand name cannot double-count.
    """
    hits: list[tuple[int, int, str]] = []  # (start, -length, brand_id)
    for brand_id, names in aliases.items():
        for name in names:
            for match in _alias_pattern(name.strip()).finditer(body_text):
                hits.append((match.start(), -(match.end() - match.start()),
                             brand_id))
    hits.sort()
    order: list[str] = []
    occupied_until = -1
    for start, neg_len, brand_id in hits:
        if start < occupied_until:
            continue  # inside an already-claimed longer alias span
        occupied_until = start - neg_len
        if brand_id not in order:
            order.append(brand_id)
    return order


def _citation_key(citation: Mapping[str, Any]) -> str:
    url = str(citation.get("url") or "").strip()
    if url:
        return "url:" + normalize_url(url)
    return "meta:{}|{}|{}".format(
        str(citation.get("platform") or "").strip().casefold(),
        str(citation.get("account_id") or "").strip().casefold(),
        str(citation.get("title") or "").strip().casefold(),
    )


def normalize_doubao_run(
    raw: Mapping[str, Any],
    config: BrandConfig,
    *,
    extra_allowed_engines: Iterable[str] = (),
) -> NormalizedRun:
    """Normalize one archived raw record, or raise QuarantineError.

    ``recommended`` / ``shortlisted`` must be explicit coder judgements in
    ``raw`` (negated/conditional phrasing is a coding decision, section
    5.1); this adapter deliberately does not infer them from keywords.
    """
    config.validate()

    status = str(raw.get("status") or "ok")
    if status in INVALID_STATUSES:
        raise QuarantineError(f"invalid_run:{status}")
    if status != "ok":
        raise QuarantineError(f"unknown_status:{status}")

    engine = str(raw.get("engine") or "")
    if engine not in ALLOWED_ENGINES | set(extra_allowed_engines):
        raise QuarantineError(f"unregistered_engine:{engine or 'missing'}")

    prompt_id = str(raw.get("prompt_id") or "").strip()
    if not prompt_id:
        raise QuarantineError("missing_prompt_id")

    body_text = raw.get("body_text")
    if not isinstance(body_text, str) or not body_text.strip():
        raise QuarantineError("invalid_run:empty")

    for flag in ("recommended", "shortlisted"):
        if not isinstance(raw.get(flag), bool):
            raise QuarantineError(f"missing_coder_judgement:{flag}")

    # Mention / position / distinct-brand count: body only. Thinking text,
    # citation lists, search queries, suggestions and disclaimers in ``raw``
    # are never scanned (section 5.1).
    order = brand_order_in_body(body_text, config.aliases)
    mentioned = config.target_brand_id in order
    position = order.index(config.target_brand_id) + 1 if mentioned else None

    citations = raw.get("citations") or []
    if not isinstance(citations, list) or not all(
        isinstance(c, Mapping) for c in citations
    ):
        raise QuarantineError("malformed_citations")
    deduped: dict[str, Mapping[str, Any]] = {}
    for citation in citations:
        deduped.setdefault(_citation_key(citation), citation)
    total_citations = len(deduped)

    verified = {
        (str(p).strip().casefold(), str(a).strip().casefold())
        for p, a in config.verified_platform_accounts
    }
    brand_cited = 0
    platforms: list[str] = []
    for citation in deduped.values():
        platform = str(citation.get("platform") or "").strip()
        if platform and platform not in platforms:
            platforms.append(platform)
        url = str(citation.get("url") or "").strip()
        account_key = (
            platform.casefold(),
            str(citation.get("account_id") or "").strip().casefold(),
        )
        if (url and _is_owned_host(_host_of(url), config.owned_domains)) or (
            account_key[0] and account_key in verified
        ):
            brand_cited = 1

    if brand_cited:
        segments = raw.get("cited_segments")
        if segments is None:
            # Citation markers cannot be mapped to body segments: PAWC is
            # not calculable for this run; never estimate cited_words.
            raise QuarantineError("cited_words_unmappable")
        if not isinstance(segments, list) or not all(
            isinstance(s, str) for s in segments
        ):
            raise QuarantineError("malformed_cited_segments")
        cited_words = count_cited_words(segments)
    else:
        cited_words = 0

    recommended = int(raw["recommended"])
    shortlisted = int(raw["shortlisted"])

    # Section 7 consistency rules (defence in depth; most are structural).
    if mentioned != (position is not None):
        raise QuarantineError("mention_position_mismatch")
    if position is not None and position > len(order):
        raise QuarantineError("position_exceeds_brand_count")
    if recommended and not mentioned:
        raise QuarantineError("recommended_without_mention")
    if shortlisted and not mentioned:
        raise QuarantineError("shortlisted_without_mention")
    if cited_words > 0 and not brand_cited:
        raise QuarantineError("cited_words_without_citation")
    if brand_cited and total_citations < 1:
        raise QuarantineError("brand_cited_without_citations")

    digest = raw_hash(raw)
    run_id = str(raw.get("run_id") or "").strip() or (
        f"doubao-{digest[:16]}-{prompt_id}"
    )

    sidecar = {
        "engine": engine,
        "surface": "app" if "-app-" in engine else "web",
        "lang": "zh",
        "pilot": True,  # pilot surface until delivery feasibility verified
        "model_version": raw.get("model_version"),  # UNKNOWN if absent
        "prompt_set_version": raw.get("prompt_set_version"),
        "collected_at": raw.get("collected_at"),
        "collection_method": raw.get("collection_method"),
        "login_state": raw.get("login_state"),
        "ip_region": raw.get("ip_region"),
        "search_mode": raw.get("search_mode"),
        "thinking_mode": raw.get("thinking_mode"),
        "citation_mode": "citations" if total_citations else "none",
        "citation_platforms": platforms,
        "alias_table_version": config.alias_table_version,
        "coding_rule_version": config.coding_rule_version,
        "coder": raw.get("coder"),
        "raw_hash": digest,
    }

    return NormalizedRun(
        run_id=run_id,
        engine=engine,
        prompt_id=prompt_id,
        brand_mentioned=int(mentioned),
        brand_cited=brand_cited,
        position=position,
        recommended=recommended,
        shortlisted=shortlisted,
        cited_words=cited_words,
        total_citations=total_citations,
        all_brand_mentions=len(order),
        sidecar_data=sidecar,
    )


def normalize_batch(
    raws: Iterable[Mapping[str, Any]],
    config: BrandConfig,
    *,
    extra_allowed_engines: Iterable[str] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (csv_rows, sidecars, quarantined).

    Quarantined runs never enter the CSV and are never coded as zero
    mentions; their count and reasons belong in the disclosure block, and
    denominators contain valid runs only (section 7.5). Duplicate run_ids
    are quarantined rather than silently overwriting a sample.
    """
    rows: list[dict[str, Any]] = []
    sidecars: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    seen_run_ids: set[str] = set()
    extra = tuple(extra_allowed_engines)
    for raw in raws:
        try:
            run = normalize_doubao_run(
                raw, config, extra_allowed_engines=extra
            )
        except QuarantineError as exc:
            quarantined.append(
                {"reason": exc.reason, "raw_hash": raw_hash(raw)}
            )
            continue
        if run.run_id in seen_run_ids:
            quarantined.append(
                {"reason": f"duplicate_run_id:{run.run_id}",
                 "raw_hash": raw_hash(raw)}
            )
            continue
        seen_run_ids.add(run.run_id)
        rows.append(run.csv_row())
        sidecars.append(run.sidecar())
    return rows, sidecars, quarantined
