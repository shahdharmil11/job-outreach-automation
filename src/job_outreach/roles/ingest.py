"""Batch ingest of raw Jobright items into the DB through `Repo`. Per-item errors never abort."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from job_outreach.models import Role, ValidationError
from job_outreach.store import Repo

from .normalize import normalize_raw
from .scoring import Prefs, score_role

FRESH_FOR = timedelta(hours=24)


@dataclass
class IngestReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    skipped_reasons: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "created": self.created,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "skipped": self.skipped,
            "skipped_reasons": self.skipped_reasons,
            "errors": self.errors,
        }


def ingest_roles(
    repo: Repo,
    raws: list[dict[str, Any]],
    now: datetime | None = None,
    prefs: Prefs | None = None,
) -> IngestReport:
    now = now or datetime.now(UTC)
    report = IngestReport()
    batch: dict[str, dict[str, Any]] = {}
    for i, raw in enumerate(raws):
        try:
            if not isinstance(raw, dict):
                raise ValidationError(f"expected an object, got {type(raw).__name__}")
            data = normalize_raw(raw, now)
        except ValidationError as exc:
            report.errors.append(f"item {i}: {exc}")
            continue
        key = f"{data['source']}:{data['source_job_id']}"
        if key in batch:  # same role twice in one batch: merge, liked wins
            data = {**batch[key], **{k: v for k, v in data.items() if v is not None}}
        batch[key] = data

    for key, data in batch.items():
        posted = data.get("posted_at")
        if posted and not data.get("liked") and now - datetime.fromisoformat(posted) > FRESH_FOR:
            report.skipped += 1
            report.skipped_reasons.append(
                f"{data['source_job_id']}: posted over 24h ago, not liked"
            )
            continue
        try:
            existing = repo.get(Role, key)
            liked = bool(data.get("liked") or (existing and existing.liked))
            data["score"], data["score_reason"] = score_role({**data, "liked": liked}, prefs)
            if liked:
                data["liked"] = True
            saved = repo.upsert(Role, data)
        except ValidationError as exc:
            report.errors.append(f"{data['source_job_id']}: {exc}")
            continue
        if existing is None:
            report.created += 1
        elif saved == existing:
            report.unchanged += 1
        else:
            report.updated += 1
    return report
