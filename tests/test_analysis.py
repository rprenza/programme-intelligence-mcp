"""Tests for the analysis engine.

Facts about the sample data are checked against separate SQL, or against values in PLAN.md.
"""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from conftest import act, link

from programme_mcp import analysis as an

JOIN = ("FROM activities a JOIN activities b USING (activity_id) "
        "WHERE a.revision_id = 'R01' AND b.revision_id = 'R02' ")
SLIP = "CAST(julianday(b.planned_finish) - julianday(a.planned_finish) AS INT)"


def ids(rows):
    return [r["activity_id"] for r in rows]


def issue(result, check):
    return next((i for i in result["issues"] if i["check"] == check), None)


# -- compare_revisions -----------------------------------------------------------------------


def test_slips_match_independent_sql(db):
    expected = dict(db.run(f"SELECT activity_id, {SLIP} {JOIN} AND {SLIP} >= 1").rows)
    result = an.compare_revisions(db, "R01", "R02")
    assert {r["activity_id"]: r["slip_days"] for r in result["slipped"]} == expected
    assert len(result["slipped"]) == 185


def test_summary_matches_known_facts(db):
    s = an.compare_revisions(db, "R01", "R02")["summary"]
    assert s["activities_compared"] == 291
    assert s["slipped_by_discipline"] == {"Architectural": 43, "Facade": 33, "MEP": 107, "Management": 2}
    assert s["slipped_by_status"] == {"Completed": 46, "In progress": 6, "Not started": 133}
    assert sum(s["slipped_by_zone"].values()) == s["slipped"] == 185
    assert s["largest_slip_days"] == 21 and len(s["largest_slip_activity_ids"]) == 14
    assert (s["became_critical"], s["stopped_being_critical"]) == (105, 52)
    assert (s["latest_finish_base"], s["latest_finish_current"]) == ("2027-12-30", "2028-01-14")


def test_criticality_changes_match_independent_sql(db):
    result = an.compare_revisions(db, "R01", "R02")
    for key, old, new in (("became_critical", 0, 1), ("stopped_being_critical", 1, 0)):
        rows = db.run(f"SELECT activity_id {JOIN} AND a.is_critical = {old} AND b.is_critical = {new} "
                      "ORDER BY activity_id").rows
        assert ids(result[key]) == [r[0] for r in rows]


def test_float_erosion_matches_independent_sql(db):
    result = an.compare_revisions(db, "R01", "R02", min_float_drop_days=10)
    expected = dict(db.run(f"SELECT activity_id, a.total_float_days - b.total_float_days {JOIN} "
                           "AND a.total_float_days - b.total_float_days >= 10").rows)
    assert {r["activity_id"]: r["float_drop_days"] for r in result["float_erosion"]} == expected
    drops = [r["float_drop_days"] for r in result["float_erosion"]]
    assert drops == sorted(drops, reverse=True)


def test_filters_apply_to_lists_and_summary(db):
    result = an.compare_revisions(db, "R01", "R02", discipline="facade", zone="north")
    assert result["filters"]["discipline"] == "Facade"
    assert result["slipped"]
    assert {(r["discipline"], r["zone"]) for r in result["slipped"]} == {("Facade", "North")}
    assert result["summary"]["slipped"] == len(result["slipped"])


def test_min_slip_days_is_inclusive(db):
    result = an.compare_revisions(db, "R01", "R02", min_slip_days=21)
    assert len(result["slipped"]) == db.run(f"SELECT COUNT(*) {JOIN} AND {SLIP} >= 21").rows[0][0] == 14


def test_slips_are_sorted_by_slip_then_float_then_id(db):
    rows = an.compare_revisions(db, "R01", "R02")["slipped"]
    keys = [(-r["slip_days"], r["current_float_days"], r["activity_id"]) for r in rows]
    assert keys == sorted(keys)


def test_every_diff_row_can_be_cited(db):
    result = an.compare_revisions(db, "R01", "R02")
    for key in ("slipped", "became_critical", "stopped_being_critical", "float_erosion"):
        assert all(r["activity_id"] and r["revision_id"] == "R02" and r["base_revision_id"] == "R01"
                   for r in result[key])


def test_added_removed_and_undated_activities(make_db):
    small = make_db(
        [
            act("A0001", "2026-01-01", "2026-01-05", rev="T1"),
            act("A0002", "2026-01-01", "2026-01-05", rev="T1"),
            act("A0003", "2026-01-01", None, rev="T1"),
            act("A0004", "2026-01-01", "2026-01-09", tf=None, rev="T1"),
            act("A0001", "2026-01-01", "2026-01-03", rev="T2"),
            act("A0003", "2026-01-01", "2026-01-05", rev="T2"),
            act("A0004", "2026-01-01", "2026-01-10", tf=None, rev="T2"),
            act("A0005", "2026-01-01", "2026-01-05", rev="T2"),
        ],
        revisions=(("T1", "2026-01-01", "a"), ("T2", "2026-02-01", "b")),
    )
    result = an.compare_revisions(small, "T1", "T2")
    assert result["added_activity_ids"] == ["A0005"]
    assert result["removed_activity_ids"] == ["A0002"]
    assert result["not_comparable_activity_ids"] == ["A0003"]
    assert result["summary"]["finishing_earlier"] == 1
    assert ids(result["slipped"]) == ["A0004"] and result["slipped"][0]["float_drop_days"] is None


def test_no_slips_gives_an_empty_result(db):
    result = an.compare_revisions(db, "R01", "R02", min_slip_days=999)
    assert result["slipped"] == [] and result["summary"]["largest_slip_days"] == 0


@pytest.mark.parametrize(("kwargs", "hint"), [
    ({"base": "R99", "current": "R02"}, "R01, R02"),
    ({"base": "R01", "current": "R02; DROP TABLE activities"}, "R01, R02"),
    ({"base": "R02", "current": "R01"}, "older revision"),
    ({"base": "R01", "current": "R01"}, "older revision"),
    ({"base": "R01", "current": "R02", "discipline": "Plumbing"}, "Facade"),
    ({"base": "R01", "current": "R02", "zone": "West"}, "North"),
    ({"base": "R01", "current": "R02", "min_slip_days": 0}, "min_slip_days=1"),
])
def test_bad_compare_arguments_give_a_useful_hint(db, kwargs, hint):
    with pytest.raises(an.AnalysisError) as err:
        an.compare_revisions(db, **kwargs)
    assert hint in err.value.hint


# -- critical_path ---------------------------------------------------------------------------


@pytest.mark.parametrize(("rev", "critical", "segments", "longest"),
                         [("R01", 124, 67, 7), ("R02", 177, 68, 11)])
def test_sample_critical_path_is_fragmented(db, rev, critical, segments, longest):
    result = an.critical_path(db, rev)
    assert result["critical_activities"] == critical
    assert result["segment_count"] == segments
    assert result["is_continuous"] is False
    assert "separate segments" in result["warnings"][0]
    lengths = [s["length"] for s in result["segments"]]
    assert lengths[0] == longest and lengths == sorted(lengths, reverse=True)
    assert sum(lengths) == critical


def test_segments_follow_the_links(db):
    pairs = set(db.run("SELECT pred_id, succ_id FROM relationships WHERE revision_id = 'R02'").rows)
    for segment in an.critical_path(db, "R02")["segments"]:
        chain = ids(segment["activities"])
        assert all(pair in pairs for pair in zip(chain, chain[1:], strict=False))


def test_continuous_path_with_a_branch(make_db):
    small = make_db(
        [
            act("A0001", "2026-01-01", "2026-01-05"),
            act("A0002", "2026-01-07", "2026-01-10"),
            act("A0003", "2026-01-05", "2026-01-10"),
            act("A0004", "2026-01-10", "2026-01-15"),
            act("A0005", "2026-01-05", "2026-01-06", tf=9),
        ],
        [link("A0001", "A0002"), link("A0001", "A0003"), link("A0002", "A0004"), link("A0003", "A0004"),
         link("A0001", "A0005")],
    )
    result = an.critical_path(small, "T1")
    assert result["is_continuous"] is True and result["warnings"] == []
    assert ids(result["segments"][0]["activities"]) == ["A0001", "A0003", "A0002", "A0004"]


def test_critical_path_survives_a_loop(broken_db):
    result = an.critical_path(broken_db, "T1")
    assert sum(s["length"] for s in result["segments"]) == result["critical_activities"] == 8


# -- drivers_of ------------------------------------------------------------------------------


def test_drivers_on_sample_data_flag_unreliable_links(db):
    result = an.drivers_of(db, "A0139", "R02")
    assert ids(result["drivers"]) == ["A0138", "A0137", "A0136"]
    assert [d["driver_level"] for d in result["drivers"]] == [1, 2, 3]
    for d in result["drivers"]:
        assert d["logic_consistent"] is (d["gap_days"] >= 0)
    assert "do not match the planned dates" in result["warnings"][0]


def test_drivers_choose_zero_or_least_float(make_db):
    small = make_db(
        [
            act("A0001", "2026-01-01", "2026-01-05", tf=8),
            act("A0002", "2026-01-01", "2026-01-04", tf=3),
            act("A0003", "2026-01-05", "2026-01-08", tf=-2),
            act("A0004", "2026-01-05", "2026-01-08", tf=0),
            act("A0005", "2026-01-05", "2026-01-08", tf=4),
            act("A0006", "2026-01-10", "2026-01-12", tf=0),
        ],
        [link("A0001", "A0003"), link("A0002", "A0003"), link("A0003", "A0006", lag=2),
         link("A0004", "A0006"), link("A0005", "A0006")],
    )
    result = an.drivers_of(small, "A0006", "T1")
    assert [(d["activity_id"], d["driver_level"], d["gap_days"]) for d in result["drivers"]] == [
        ("A0003", 1, 0), ("A0004", 1, 2), ("A0002", 2, 1)]
    assert result["warnings"] == []
    assert ids(an.drivers_of(small, "A0006", "T1", max_levels=1)["drivers"]) == ["A0003", "A0004"]


def test_first_activity_has_no_drivers(db):
    assert an.drivers_of(db, "A0001", "R02")["drivers"] == []


def test_drivers_stop_in_a_loop(broken_db):
    found = ids(an.drivers_of(broken_db, "A0003", "T1", max_levels=10)["drivers"])
    assert len(found) == len(set(found)) and "A0003" not in found


@pytest.mark.parametrize(("aid", "levels"), [("A9999", 3), ("", 3), ("A0001", 0)])
def test_bad_driver_arguments(db, aid, levels):
    with pytest.raises(an.AnalysisError):
        an.drivers_of(db, aid, "R02", max_levels=levels)


@pytest.mark.parametrize(("kind", "lag", "gap"), [
    ("FS", 0, 1), ("FS", 3, -2), ("SS", 0, 5), ("FF", 0, 6), ("SF", 0, 10), ("XX", 0, None), ("FS", None, 1)])
def test_link_gap_for_each_link_type(kind, lag, gap):
    rows = {"P": {"planned_start": "2026-01-01", "planned_finish": "2026-01-05"},
            "S": {"planned_start": "2026-01-06", "planned_finish": "2026-01-11"}}
    assert an._link_gap({"pred_id": "P", "succ_id": "S", "link_type": kind, "lag_days": lag}, rows) == gap


# -- data_quality ----------------------------------------------------------------------------


def test_broken_fixture_reports_every_fault(broken_db):
    result = an.data_quality(broken_db, "T1")
    expected = {
        "missing_dates": ["A0006", "A0008"],
        "duplicate_ids": ["A0002"],
        "finish_before_start": ["A0007"],
        "circular_logic": ["A0003", "A0004", "A0005"],
        "unknown_link_ends": ["A9999"],
        "no_predecessor": ["A0001"],
        "no_successor": ["A0008"],
    }
    for check, affected in expected.items():
        assert issue(result, check)["activity_ids"] == affected, check
    assert result["has_blocking_issues"] is True and result["blocking_checks_failed"] == 4
    assert issue(result, "circular_logic")["loops"] == [["A0003", "A0004", "A0005"]]


def test_two_loops_and_a_self_link_are_separate(make_db):
    names = ["A0001", "A0002", "A0003", "A0004", "A0005", "A0006"]
    small = make_db(
        [act(n, "2026-01-01", "2026-01-02") for n in names],
        [link("A0001", "A0002"), link("A0002", "A0001"), link("A0002", "A0003"), link("A0003", "A0004"),
         link("A0004", "A0005"), link("A0005", "A0004"), link("A0006", "A0006")],
    )
    loops = issue(an.data_quality(small, "T1"), "circular_logic")["loops"]
    assert loops == [["A0001", "A0002"], ["A0004", "A0005"], ["A0006"]]


@pytest.mark.parametrize(("rev", "broken"), [("R01", 287), ("R02", 244)])
def test_sample_data_has_warnings_but_no_blocking_issues(db, rev, broken):
    result = an.data_quality(db, rev)
    assert result["has_blocking_issues"] is False
    assert issue(result, "no_predecessor")["activity_ids"] == ["A0001"]
    assert issue(result, "no_successor")["activity_ids"] == ["A0291"]
    assert len(issue(result, "links_broken_by_dates")["links"]) == broken


# -- lookahead -------------------------------------------------------------------------------


def test_lookahead_matches_independent_sql(db):
    result = an.lookahead(db, "R02", weeks=4)
    rows = db.run(
        "SELECT activity_id FROM activities WHERE revision_id = 'R02' AND status <> 'Completed' AND "
        "(planned_start BETWEEN '2026-11-02' AND '2026-11-30' OR "
        "planned_finish BETWEEN '2026-11-02' AND '2026-11-30')"
    ).rows
    assert (result["data_date"], result["window_end"]) == ("2026-11-02", "2026-11-30")
    assert sorted(ids(result["activities"])) == sorted(r[0] for r in rows)
    assert result["summary"]["activities"] == len(rows) > 0


def test_lookahead_window_edges_are_inclusive(make_db):
    small = make_db([
        act("A0001", "2026-01-08", "2026-01-20"),  # starts on the last day
        act("A0002", "2026-01-09", "2026-01-20"),  # one day too late
        act("A0003", "2025-12-01", "2026-01-01"),  # finishes on the data date
        act("A0004", "2025-12-01", "2026-01-05", status="Completed"),
        act("A0005", None, "2026-01-02"),
    ])
    assert ids(an.lookahead(small, "T1", weeks=1)["activities"]) == ["A0005", "A0003", "A0001"]


@pytest.mark.parametrize("weeks", [0, -1, 53])
def test_lookahead_rejects_bad_weeks(db, weeks):
    with pytest.raises(an.AnalysisError):
        an.lookahead(db, "R02", weeks=weeks)


def test_lookahead_needs_a_data_date(make_db):
    small = make_db([act("A0001", "2026-01-08", "2026-01-20")], revisions=(("T1", None, "x"),))
    with pytest.raises(an.AnalysisError, match="data date"):
        an.lookahead(small, "T1")


# -- every function --------------------------------------------------------------------------

CALLS = {
    "compare_revisions": lambda d: an.compare_revisions(d, "R01", "R02"),
    "critical_path": lambda d: an.critical_path(d, "R02"),
    "drivers_of": lambda d: an.drivers_of(d, "A0288", "R02"),
    "data_quality": lambda d: an.data_quality(d, "R02"),
    "lookahead": lambda d: an.lookahead(d, "R02"),
}


@pytest.mark.parametrize("name", CALLS)
def test_output_is_json_deterministic_and_fast(db, name):
    start = time.perf_counter()
    first = json.dumps(CALLS[name](db))
    elapsed = time.perf_counter() - start
    assert first == json.dumps(CALLS[name](db))
    assert elapsed < 0.5


@pytest.mark.parametrize("call", [
    lambda d: an.critical_path(d, "nope"), lambda d: an.data_quality(d, "nope"),
    lambda d: an.lookahead(d, "nope"), lambda d: an.drivers_of(d, "A0001", "nope"),
])
def test_unknown_revision_lists_the_valid_ones(db, call):
    with pytest.raises(an.AnalysisError) as err:
        call(db)
    assert "R01, R02" in err.value.hint


def test_empty_revision_does_not_crash(make_db):
    empty = make_db([])
    assert an.critical_path(empty, "T1")["segments"] == []
    assert an.data_quality(empty, "T1")["issues"] == []
    assert an.lookahead(empty, "T1")["activities"] == []


def test_database_is_read_only(db):
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.con.execute("DELETE FROM activities")
