"""Cross-provider report (evaluation/provider_report.py) on the committed run files."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from evaluation import provider_report as pr


def test_columns_are_separate_and_groq_is_partial() -> None:
    res = pr.build()
    cols = res["columns"]
    assert set(cols["gemini"]) == {"G-0", "G-1", "G-2"}
    assert all(cols["gemini"][c]["all55"]["n"] == 55 for c in cols["gemini"])
    assert all("partial" in cols["groq"][c]["status"] for c in cols["groq"])
    assert "gemini" not in {d["generator"].split(":")[0] for d in cols["local"].values()}
    assert "groq" not in res["paired_g2_minus_g1"]  # Groq takes part in no statistic


def test_render_has_no_user_study_section_and_labels_groq() -> None:
    md = pr.render(pr.build())
    assert "user study" not in md.lower()
    assert "not part of any comparison" in md
    assert "Threats to validity" in md


def test_failed_judge_runs_are_excluded_and_listed() -> None:
    j = pr.provider_extra.judge_section()
    for rid, f in (j.get("failed_runs") or {}).items():
        assert f["status"].startswith("failed")
        assert rid not in (j.get("manifests") or {})
