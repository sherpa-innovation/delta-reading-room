"""The studies waiting to be read, most urgent first, and claiming one to read."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import IntEnum


class Priority(IntEnum):
    """Lower reads first."""

    STAT = 0
    URGENT = 1
    ROUTINE = 2


# How long a claimed study stays with its radiologist before it returns to the list.
CLAIM_TIMEOUT = timedelta(minutes=30)

# How long a study may wait, by priority, before it is late.
READING_TARGETS = {
    Priority.STAT: timedelta(minutes=15),
    Priority.URGENT: timedelta(minutes=60),
    Priority.ROUTINE: timedelta(hours=24),
}


@dataclass(frozen=True)
class Study:
    accession: str
    modality: str  # "CT", "MR", "CR"
    priority: Priority
    received_at: datetime
    claimed_by: str | None = None
    claimed_at: datetime | None = None

    def claimed(self, now: datetime) -> bool:
        return self.claimed_by is not None and self.claimed_at is not None and now - self.claimed_at < CLAIM_TIMEOUT


def ordered(studies: list[Study], now: datetime, *, modality: str | None = None) -> list[Study]:
    """Unclaimed studies (or ones whose claim timed out), most urgent first, then the longest waiting."""

    waiting = [s for s in studies if not s.claimed(now) and (modality is None or s.modality == modality)]
    return sorted(waiting, key=lambda s: (s.priority, s.received_at))


def late(studies: list[Study], now: datetime) -> list[tuple[Study, timedelta]]:
    """Studies waiting longer than their priority's reading target, most overdue first."""

    overdue = []
    for study in studies:
        try:
            target = READING_TARGETS[study.priority]
        except KeyError:
            raise ValueError(f"no reading target for priority {study.priority!r}") from None
        amount_overdue = now - study.received_at - target
        if amount_overdue > timedelta(0):
            overdue.append((study, amount_overdue))
    return sorted(overdue, key=lambda pair: (-pair[1], pair[0].priority, pair[0].received_at))


def claim(study: Study, radiologist: str, now: datetime) -> Study:
    """The study, claimed by `radiologist`. Refused while another radiologist holds a live claim."""

    if not radiologist.strip():
        raise ValueError("a claim needs a radiologist")
    if study.claimed(now) and study.claimed_by != radiologist:
        raise ValueError(f"{study.accession} is being read by {study.claimed_by}")
    return replace(study, claimed_by=radiologist, claimed_at=now)
