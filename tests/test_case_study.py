"""Keep the case study honest: expected answers match the engine, and results are never filled in by code."""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "case_study"
sys.path.insert(0, str(ROOT / "scripts"))
from expected_answers import build  # noqa: E402

DOCUMENTS = sorted([*CASE.rglob("*.md"), *ROOT.glob("*.md"), *(ROOT / "scripts").glob("*.md")])


def test_expected_answers_match_the_engine(db):
    """If this fails, run: python scripts/expected_answers.py"""
    assert (CASE / "expected_answers.md").read_text(encoding="utf-8") == build(db)


def test_figures_in_the_test_prompts_match_the_expected_answers():
    prompts = (CASE / "test_prompts.md").read_text(encoding="utf-8")
    expected = (CASE / "expected_answers.md").read_text(encoding="utf-8")
    for in_prompts, in_expected in [
        ("33 facade activities slipped", "33 of 33 facade activities slipped"),
        ("all 33 are already completed", "33 of them are already completed"),
        ("244 of 290 links", "| links_broken_by_dates | warning | 244 |"),
        ("107 MEP activities slipped", "107 of 135 MEP activities slipped"),
        ("A0257 or A0288", "| A0288 |"),
    ]:
        assert in_prompts in prompts and in_expected in expected


def test_runs_log_has_the_agreed_columns():
    with (CASE / "runs_log.csv").open(encoding="utf-8") as file:
        header = next(csv.reader(file))
    assert header == [
        "run_id", "prompt_id", "date", "plan_shown (y/n)", "tools_called", "correct (y/n)", "wrong_numbers",
        "unverified_citations", "credits_estimated", "credits_used", "minutes", "human_interventions", "notes"]


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda p: p.name)
def test_links_between_documents_work(path):
    text = path.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#\s]+)\)", text):
        if not target.startswith("http") and target != "x":
            assert (path.parent / target).exists(), target
