"""DeepSeek archived-answer extraction (offline, no API calls).

UNKNOWN until verified against DeepSeek's public docs: whether the
API supports web search, whether it returns citation sources at all,
how the web surface displays citations, which field carries the model
version, and the sampling terms. If a face returns no citations it is
a no-citation face: B2 is not applicable there and must not be merged
with citation faces (pass search_mode="off" / citation_mode="none").

Reasoning traces, when present in the archive, are kept separate in
RawRun.reasoning and are never coded as mentions. Thinking mode is a
separate face (deepseek-*-zh-thinking), never mixed with non-thinking
samples. Faces: deepseek-api-zh / deepseek-web-zh.
"""

from __future__ import annotations

from .normalize import RawRun, extract_archived

SURFACES = ("api", "web")


def extract_raw(
    payload: dict,
    *,
    surface: str = "api",
    prompt_id: str,
    mode_suffix: str = "",
    **meta: object,
) -> RawRun:
    """Build a RawRun from one archived DeepSeek response payload."""
    if surface not in SURFACES:
        raise ValueError(f"unknown DeepSeek surface: {surface!r}")
    face = f"deepseek-{surface}-zh" + (f"-{mode_suffix}" if mode_suffix else "")
    return extract_archived(payload, engine_face=face, prompt_id=prompt_id, **meta)
