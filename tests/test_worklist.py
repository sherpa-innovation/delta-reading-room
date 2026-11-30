from datetime import UTC, datetime, timedelta

import pytest

from reading_room.worklist import CLAIM_TIMEOUT, READING_TARGETS, Priority, Study, claim, late, ordered

NOW = datetime(2026, 11, 27, 9, 0)


def _study(accession, priority=Priority.ROUTINE, minutes_ago=10, modality="CT", **kw):
    return Study(accession, modality, priority, NOW - timedelta(minutes=minutes_ago), **kw)


def test_the_most_urgent_comes_first_then_the_longest_waiting():
    studies = [_study("A", minutes_ago=50), _study("B", Priority.STAT, minutes_ago=1), _study("C", minutes_ago=90)]
    assert [s.accession for s in ordered(studies, NOW)] == ["B", "C", "A"]


def test_a_claimed_study_leaves_the_list_until_its_claim_times_out():
    held = _study("A", claimed_by="dr-lee", claimed_at=NOW - timedelta(minutes=5))
    stale = _study("B", claimed_by="dr-lee", claimed_at=NOW - CLAIM_TIMEOUT)
    assert [s.accession for s in ordered([held, stale], NOW)] == ["B"]


def test_the_list_filters_by_modality():
    assert [s.accession for s in ordered([_study("A"), _study("B", modality="MR")], NOW, modality="MR")] == ["B"]


def test_another_radiologists_live_claim_is_refused():
    held = claim(_study("A"), "dr-lee", NOW)
    with pytest.raises(ValueError, match="being read by dr-lee"):
        claim(held, "dr-osei", NOW + timedelta(minutes=1))
    assert claim(held, "dr-osei", NOW + CLAIM_TIMEOUT).claimed_by == "dr-osei"


def test_a_claim_needs_a_radiologist():
    with pytest.raises(ValueError):
        claim(_study("A"), " ", NOW)


def test_a_stat_study_is_late_only_after_fifteen_minutes():
    """Checks AC-1, AC-5, AC-10: STAT's 15-minute target, the strict `>` boundary, and the
    just-under/at/over cases."""
    just_under = _study("A", Priority.STAT, minutes_ago=14)
    exactly_at = _study("A", Priority.STAT, minutes_ago=15)
    just_over = _study("A", Priority.STAT, minutes_ago=16)
    assert late([just_under], NOW) == []
    assert late([exactly_at], NOW) == []
    assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


def test_an_urgent_study_is_late_only_after_an_hour():
    """Checks AC-1, AC-5, AC-10: URGENT's 60-minute target, the strict `>` boundary, and the
    just-under/at/over cases."""
    just_under = _study("A", Priority.URGENT, minutes_ago=59)
    exactly_at = _study("A", Priority.URGENT, minutes_ago=60)
    just_over = _study("A", Priority.URGENT, minutes_ago=61)
    assert late([just_under], NOW) == []
    assert late([exactly_at], NOW) == []
    assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


def test_a_routine_study_is_late_only_after_a_day():
    """Checks AC-1, AC-5, AC-10: ROUTINE's 24-hour target, the strict `>` boundary, and the
    just-under/at/over cases."""
    just_under = _study("A", Priority.ROUTINE, minutes_ago=1439)
    exactly_at = _study("A", Priority.ROUTINE, minutes_ago=1440)
    just_over = _study("A", Priority.ROUTINE, minutes_ago=1441)
    assert late([just_under], NOW) == []
    assert late([exactly_at], NOW) == []
    assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


def test_a_live_claimed_study_can_still_be_late():
    """Checks AC-2, AC-3, AC-7, AC-8: claim state is ignored and the caller's full study
    list, not `ordered()`'s filtered output, is used for a live-claimed, already-late study."""
    study = _study(
        "A",
        Priority.STAT,
        minutes_ago=20,
        claimed_by="dr-lee",
        claimed_at=NOW - timedelta(minutes=1),
    )
    assert study.claimed(NOW) is True
    assert late([study], NOW) == [(study, timedelta(minutes=5))]


def test_late_studies_are_sorted_worst_first_then_worklist_order():
    """Checks AC-4, AC-6, AC-11: most-overdue first, ties kept in `ordered()`'s own
    unchanged order (priority, then received_at)."""
    a = _study("A", Priority.STAT, minutes_ago=20)
    b = _study("B", Priority.URGENT, minutes_ago=65)
    c = _study("C", Priority.STAT, minutes_ago=100)
    # b is listed before a here, but a (STAT) must still sort before b (URGENT) in the
    # result: a sort keyed only on -overdue, relying on input-order stability for ties,
    # would wrongly keep b before a.
    assert late([b, a, c], NOW) == [
        (c, timedelta(minutes=85)),
        (a, timedelta(minutes=5)),
        (b, timedelta(minutes=5)),
    ]


def test_a_priority_without_a_target_raises(monkeypatch):
    """Checks AC-1, AC-9: a priority missing from the targets mapping raises `ValueError`
    naming it, rather than being read as not late."""
    monkeypatch.delitem(READING_TARGETS, Priority.URGENT)
    study = _study("A", Priority.URGENT, minutes_ago=90)
    with pytest.raises(ValueError, match="URGENT"):
        late([study], NOW)


def test_late_does_not_mask_a_timezone_mismatch():
    """Checks AC-12: a time-zone-awareness mismatch between `now` and `received_at`
    raises `TypeError`, unmodified and uncaught, the same as `Study.claimed`."""
    aware_now = NOW.replace(tzinfo=UTC)
    study = _study("A", Priority.STAT, minutes_ago=20)
    with pytest.raises(TypeError):
        late([study], aware_now)
