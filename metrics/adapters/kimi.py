"""Kimi archived-answer extraction (offline, no API calls).

UNKNOWN until verified against Kimi's public docs: whether the API
supports web search, whether it returns structured citations (URL /
title / span attribution), how the web surface displays citations,
whether reasoning is separable from the body, which field carries the
model version, and the sampling terms. Extraction therefore accepts
several archived shapes defensively and invents nothing; see
normalize.extract_archived. Faces: kimi-api-zh / kimi-web-zh, with
-search / -thinking suffixes as separate faces.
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
    """Build a RawRun from one archived Kimi response payload."""
    if surface not in SURFACES:
        raise ValueError(f"unknown Kimi surface: {surface!r}")
    face = f"kimi-{surface}-zh" + (f"-{mode_suffix}" if mode_suffix else "")
    return extract_archived(payload, engine_face=face, prompt_id=prompt_id, **meta)
