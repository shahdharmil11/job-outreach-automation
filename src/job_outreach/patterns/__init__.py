"""Email patterns: render, infer from known addresses, generate candidates. Pure, no I/O."""

from job_outreach.patterns.core import (
    PATTERN_CATALOG,
    InferenceResult,
    Sample,
    candidate_address,
    infer_pattern,
    normalize_name,
    render,
)

__all__ = [
    "PATTERN_CATALOG",
    "InferenceResult",
    "Sample",
    "candidate_address",
    "infer_pattern",
    "normalize_name",
    "render",
]
