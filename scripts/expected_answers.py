"""Write case_study/expected_answers.md: the correct figures for each test prompt, taken from the engine.

Usage:  python scripts/expected_answers.py
A test checks that the file matches the engine, so the answers cannot go out of date without notice.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from schedule_copilot.db import Database

from programme_mcp import analysis

OUTPUT = Path(__file__).resolve().parents[1] / "case_study" / "expected_answers.md"
BASE, CURRENT = "R01", "R02"
WORK = {"5": "First fix", "6": "Second fix", "8": "Testing and commissioning"}

# For each zone and level: days from the last facade finish to the first ductwork second fix start.
WEATHERTIGHT_GAP_SQL = """
SELECT MIN(gap), MAX(gap) FROM (
  SELECT julianday(MIN(m.planned_start)) - julianday((
      SELECT MAX(f.planned_finish) FROM activities f
      WHERE f.revision_id = 'R02' AND f.discipline = 'Facade' AND f.zone = m.zone AND f.level = m.level)) AS gap
  FROM activities m
  WHERE m.revision_id = 'R02' AND m.name LIKE 'Ductwork second fix%'
  GROUP BY m.zone, m.level)
"""


def table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [headers, ["---"] * len(headers), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def slip_table(rows: list[dict[str, Any]]) -> str:
    return table(
        ["Activity", "Name", f"{BASE} finish", f"{CURRENT} finish", "Slip (days)", "Float (days)", "Critical"],
        [[r["activity_id"], r["name"], r["base_finish"], r["current_finish"], r["slip_days"],
          r["current_float_days"], "yes" if r["is_critical"] else "no"] for r in rows],
    )


def revisions(db: Database) -> str:
    return table(["Revision", "Data date", "Activities"],
                 [[r["revision_id"], r["data_date"], r["activities"]] for r in analysis.list_revisions(db)])


def facade(db: Database) -> str:
    result = analysis.compare_revisions(db, BASE, CURRENT, discipline="Facade")
    s = result["summary"]
    rows = sorted(result["slipped"], key=lambda r: r["activity_id"])
    return (
        f"- {s['slipped']} of {s['activities_compared']} facade activities slipped.\n"
        f"- The slips are {min(r['slip_days'] for r in rows)} to {s['largest_slip_days']} days.\n"
        f"- Status in {CURRENT}: {s['slipped_by_status'].get('Completed', 0)} of them are already completed.\n\n"
        + slip_table(rows)
    )


def quality(db: Database) -> str:
    result = analysis.data_quality(db, CURRENT)
    rows = [[i["check"], i["severity"], len(i["links"]) if "links" in i else i["count"]] for i in result["issues"]]
    blocking = "yes" if result["has_blocking_issues"] else "no"
    return (f"- Blocking issues: {blocking}. The agent should continue, and repeat the warnings.\n"
            f"- Links checked: {result['links_checked']}.\n\n" + table(["Check", "Severity", "Found"], rows))


def mep(db: Database) -> str:
    result = analysis.compare_revisions(db, BASE, CURRENT, discipline="MEP")
    s = result["summary"]
    wbs = dict(db.run(f"SELECT activity_id, wbs_code FROM activities WHERE revision_id = '{CURRENT}'").rows)
    rows = []
    for code, label in WORK.items():
        slips = [r["slip_days"] for r in result["slipped"] if wbs[r["activity_id"]] == code]
        rows.append([label, len(slips), max(slips)])
    low, high = (int(v) for v in db.run(WEATHERTIGHT_GAP_SQL).rows[0])
    return (
        f"- {s['slipped']} of {s['activities_compared']} MEP activities slipped, by up to "
        f"{s['largest_slip_days']} days.\n"
        f"- In {CURRENT}, the facade in each zone and level finishes {low} to {high} days before ductwork second fix "
        "starts there.\n\n" + table(["MEP work", "Slipped", "Largest slip (days)"], rows)
    )


def report(db: Database) -> str:
    s = analysis.compare_revisions(db, BASE, CURRENT)["summary"]
    still_open = analysis.compare_revisions(db, BASE, CURRENT, include_completed=False)
    totals = table(["Figure", "Value"], [
        ["Activities compared", s["activities_compared"]],
        ["Activities that finish later", s["slipped"]],
        *[[f"- {name}", count] for name, count in s["slipped_by_discipline"].items()],
        ["Open activities that finish later", still_open["summary"]["slipped"]],
        ["Became critical", s["became_critical"]],
        ["Stopped being critical", s["stopped_being_critical"]],
        ["Latest finish", f"{s['latest_finish_base']} to {s['latest_finish_current']}"],
    ])
    return f"{totals}\n\nTop 5 open slips:\n\n{slip_table(still_open['slipped'][:5])}"


def early_warning(db: Database) -> str:
    rows = [r for r in analysis.compare_revisions(db, BASE, CURRENT, include_completed=False)["slipped"]
            if r["is_critical"]]
    first = [r for r in rows if r["slip_days"] == rows[0]["slip_days"]
             and r["current_float_days"] == rows[0]["current_float_days"]]
    intro = f"{len(first)} open critical activities tie for the largest slip and lowest float. Any is correct:"
    return f"{intro}\n\n{slip_table(first)}"


SECTIONS = [
    ("P1. Revisions", revisions),
    ("P2. Facade slips", facade),
    ("P3. Data quality of R02", quality),
    ("P4. MEP delay", mep),
    ("P5. Monthly report", report),
    ("P6. Early warning", early_warning),
]


def build(db: Database) -> str:
    """The full document."""
    intro = ("# Expected answers\n\nThe correct figures for each prompt in [test_prompts.md](test_prompts.md). "
             "`scripts/expected_answers.py` writes this file from the analysis engine. Do not edit it by hand.\n\n"
             "Slips are in calendar days.\n")
    return intro + "".join(f"\n## {title}\n\n{section(db)}\n" for title, section in SECTIONS)


def main() -> None:
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(build(Database()), encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT.name}")


if __name__ == "__main__":
    main()
