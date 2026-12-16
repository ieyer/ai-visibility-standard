"""Engine normalization adapters (offline only).

Adapters turn *archived* raw answers (collected under authorization,
outside this package) into the 11-column runs CSV consumed by
``metrics.metrics`` plus a sidecar JSONL with disclosure fields.
They never call a live API, log in, or scrape.
"""

from .normalize import (
    CSV_COLUMNS,
    ENGINE_FACES,
    BrandConfig,
    Citation,
    NormalizeResult,
    QuarantinedRun,
    RawRun,
    normalize_batch,
    normalize_run,
    validate_engine_face,
    validate_row,
    write_csv,
    write_quarantine_jsonl,
    write_sidecar_jsonl,
)

__all__ = [
    "CSV_COLUMNS",
    "ENGINE_FACES",
    "BrandConfig",
    "Citation",
    "NormalizeResult",
    "QuarantinedRun",
    "RawRun",
    "normalize_batch",
    "normalize_run",
    "validate_engine_face",
    "validate_row",
    "write_csv",
    "write_quarantine_jsonl",
    "write_sidecar_jsonl",
]
