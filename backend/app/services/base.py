"""Shared service plumbing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.schemas.common import Envelope, Meta


@dataclass(slots=True)
class ServiceResult[T]:
    """A payload plus its provenance, ready to be wrapped in an envelope."""

    data: T
    meta: Meta

    def to_envelope(self) -> Envelope[T]:
        return Envelope(data=self.data, meta=self.meta)


def utcnow() -> datetime:
    return datetime.now(UTC)
