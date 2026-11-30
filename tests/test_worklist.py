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


# AC-1, AC-5, AC-10: STAT's 15-minute target, strict `>`, boundary just-under/at/over.
def test_a_stat_study_is_late_only_after_fifteen_minutes():
    just_under = _study("A", Priority.STAT, minutes_ago=14)
    exactly_at = _study("A", Priority.STAT, minutes_ago=15)
    just_over = _study("A", Priority.STAT, minutes_ago=16)
    assert late([just_under], NOW) == []
    assert late([exactly_at], NOW) == []
    assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


# AC-1, AC-5, AC-10: URGENT's 60-minute target, strict `>`, boundary just-under/at/over.
def test_an_urgent_study_is_late_only_after_an_hour():
    just_under = _study("A", Priority.URGENT, minutes_ago=59)
    exactly_at = _study("A", Priority.URGENT, minutes_ago=60)
    just_over = _study("A", Priority.URGENT, minutes_ago=61)
    assert late([just_under], NOW) == []
    assert late([exactly_at], NOW) == []
    assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


# AC-1, AC-5, AC-10: ROUTINE's 24-hour target, strict `>`, boundary just-under/at/over.
def test_a_routine_study_is_late_only_after_a_day():
    just_under = _study("A", Priority.ROUTINE, minutes_ago=1439)
    exactly_at = _study("A", Priority.ROUTINE, minutes_ago=1440)
    just_over = _study("A", Priority.ROUTINE, minutes_ago=1441)
    assert late([just_under], NOW) == []
    assert late([exactly_at], NOW) == []
    assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


# AC-2, AC-3, AC-8: claim state is ignored; a live-claimed, unread study is still late
# when the caller's full study list is passed in, not `ordered()`'s filtered output.
def test_a_live_claimed_study_can_still_be_late():
    study = _study(
        "A",
        Priority.STAT,
        minutes_ago=20,
        claimed_by="dr-lee",
        claimed_at=NOW - timedelta(minutes=1),
    )
    assert study.claimed(NOW) is True
    assert late([study], NOW) == [(study, timedelta(minutes=5))]


# AC-4, AC-11: most-overdue first; ties on overdue amount keep `ordered()`'s own order
# (higher priority first).
def test_late_studies_are_sorted_worst_first_then_worklist_order():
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


# AC-1, AC-9: a priority with no entry in the targets mapping raises `ValueError`
# naming the unrecognised priority, rather than being read as not late.
def test_a_priority_without_a_target_raises(monkeypatch):
    monkeypatch.delitem(READING_TARGETS, Priority.URGENT)
    study = _study("A", Priority.URGENT, minutes_ago=90)
    with pytest.raises(ValueError, match="URGENT"):
        late([study], NOW)


# AC-12: a time-zone-awareness mismatch between `now` and `received_at` raises
# `TypeError`, unmodified and uncaught, the same as `Study.claimed`.
def test_late_does_not_mask_a_timezone_mismatch():
    aware_now = NOW.replace(tzinfo=UTC)
    study = _study("A", Priority.STAT, minutes_ago=20)
    with pytest.raises(TypeError):
        late([study], aware_now)


# The tests below each name the single acceptance criterion (AC-n) they verify, in
# addition to the scenario tests above; none renames, replaces or weakens an existing
# test, and none changes `ordered()`/`claim()`'s own five tests above.


def test_reading_targets_are_fixed_and_exhaustive_ac1():
    assert READING_TARGETS == {
        Priority.STAT: timedelta(minutes=15),
        Priority.URGENT: timedelta(minutes=60),
        Priority.ROUTINE: timedelta(hours=24),
    }
    assert set(READING_TARGETS) == set(Priority)


def test_late_ignores_claim_state_ac2():
    claimed = _study("A", Priority.STAT, minutes_ago=20, claimed_by="dr-lee", claimed_at=NOW - timedelta(minutes=1))
    unclaimed = _study("B", Priority.STAT, minutes_ago=20)
    assert claimed.claimed(NOW) is True
    [(_, claimed_overdue)] = late([claimed], NOW)
    [(_, unclaimed_overdue)] = late([unclaimed], NOW)
    assert claimed_overdue == unclaimed_overdue == timedelta(minutes=5)


def test_late_takes_the_full_study_list_not_ordereds_output_ac3():
    claimed = _study("A", Priority.STAT, minutes_ago=20, claimed_by="dr-lee", claimed_at=NOW - timedelta(minutes=1))
    assert claimed not in ordered([claimed], NOW)
    assert [study for study, _ in late([claimed], NOW)] == [claimed]


def test_late_returns_overdue_tuples_sorted_worst_first_ac4():
    a = _study("A", Priority.STAT, minutes_ago=20)
    c = _study("C", Priority.STAT, minutes_ago=100)
    result = late([a, c], NOW)
    assert result == [(c, timedelta(minutes=85)), (a, timedelta(minutes=5))]
    assert all(isinstance(overdue, timedelta) for _, overdue in result)


def test_study_exactly_at_its_target_is_not_late_ac5():
    exactly_at = _study("A", Priority.URGENT, minutes_ago=60)
    assert late([exactly_at], NOW) == []


def test_ordered_contract_is_unchanged_ac6():
    import inspect

    assert set(inspect.signature(ordered).parameters) == {"studies", "now", "modality"}
    claimed = _study("A", claimed_by="dr-lee", claimed_at=NOW - timedelta(minutes=1))
    waiting = _study("B", Priority.STAT, minutes_ago=1)
    assert [s.accession for s in ordered([claimed, waiting], NOW)] == ["B"]


def test_new_tests_were_added_without_weakening_the_protected_ones_ac7():
    # This can only catch a test being renamed, removed, or gutted down to a body with
    # no `assert`/`pytest.raises` at all (e.g. replaced with `pass`): it cannot verify
    # that a protected test's *assertions* still check the right thing, which is the
    # platform's own enforced `protect_tests` check's job, not something re-derivable
    # from inside a single pytest test. It lists every one of the five original tests
    # and all seven scenario tests named in the comment above, not a subset of either.
    import inspect

    original_tests = {
        "test_the_most_urgent_comes_first_then_the_longest_waiting",
        "test_a_claimed_study_leaves_the_list_until_its_claim_times_out",
        "test_the_list_filters_by_modality",
        "test_another_radiologists_live_claim_is_refused",
        "test_a_claim_needs_a_radiologist",
    }
    scenario_tests = {
        "test_a_stat_study_is_late_only_after_fifteen_minutes",
        "test_an_urgent_study_is_late_only_after_an_hour",
        "test_a_routine_study_is_late_only_after_a_day",
        "test_a_live_claimed_study_can_still_be_late",
        "test_late_studies_are_sorted_worst_first_then_worklist_order",
        "test_a_priority_without_a_target_raises",
        "test_late_does_not_mask_a_timezone_mismatch",
    }
    assert original_tests <= set(globals())
    assert scenario_tests <= set(globals())
    for name in original_tests | scenario_tests:
        source = inspect.getsource(globals()[name])
        assert "assert" in source or "pytest.raises" in source, f"{name} has no assertion left"


def test_live_claimed_overdue_study_is_reported_late_ac8():
    study = _study("A", Priority.STAT, minutes_ago=20, claimed_by="dr-lee", claimed_at=NOW - timedelta(minutes=1))
    assert study.claimed(NOW) is True
    assert late([study], NOW) == [(study, timedelta(minutes=5))]


def test_unrecognised_priority_raises_value_error_naming_it_ac9(monkeypatch):
    monkeypatch.delitem(READING_TARGETS, Priority.STAT)
    study = _study("A", Priority.STAT, minutes_ago=30)
    with pytest.raises(ValueError, match="STAT"):
        late([study], NOW)


def test_boundary_just_under_at_over_target_for_every_priority_ac10():
    for priority, target_minutes in (
        (Priority.STAT, 15),
        (Priority.URGENT, 60),
        (Priority.ROUTINE, 1440),
    ):
        just_under = _study("A", priority, minutes_ago=target_minutes - 1)
        exactly_at = _study("A", priority, minutes_ago=target_minutes)
        just_over = _study("A", priority, minutes_ago=target_minutes + 1)
        assert late([just_under], NOW) == []
        assert late([exactly_at], NOW) == []
        assert late([just_over], NOW) == [(just_over, timedelta(minutes=1))]


def test_most_overdue_study_sorts_first_with_worklist_tiebreak_ac11():
    a = _study("A", Priority.STAT, minutes_ago=20)
    b = _study("B", Priority.URGENT, minutes_ago=65)
    c = _study("C", Priority.STAT, minutes_ago=100)
    assert late([b, a, c], NOW) == [
        (c, timedelta(minutes=85)),
        (a, timedelta(minutes=5)),
        (b, timedelta(minutes=5)),
    ]


def test_timezone_mismatch_type_error_is_not_masked_ac12():
    aware_now = NOW.replace(tzinfo=UTC)
    study = _study("A", Priority.STAT, minutes_ago=20)
    with pytest.raises(TypeError):
        late([study], aware_now)
