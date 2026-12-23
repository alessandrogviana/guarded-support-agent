import sys

import pytest

from scenarios import run


def test_there_are_enough_scenarios_and_every_id_is_unique():
    ids = [s["id"] for s in run.load()]
    assert len(ids) >= 30
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(("report", "code"), [(None, 0), ("old report", 1)])
def test_check_compares_with_the_saved_report(monkeypatch, tmp_path, report, code):
    monkeypatch.setattr(sys, "argv", ["run", "--check"])
    if report:
        (tmp_path / "report.md").write_text(report)
        scenarios = run.load()
        monkeypatch.setattr(run, "load", lambda: scenarios)
        monkeypatch.setattr(run, "HERE", tmp_path)
    assert run.main() == code
