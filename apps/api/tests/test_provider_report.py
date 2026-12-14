"""Cross-provider report (evaluation/provider_report.py) on the committed run files."""

import sys
from pathlib import Path

import pytest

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


def test_render_marks_study_not_run_and_lists_missing_readings() -> None:
    res = pr.build()
    res["figures"] = ["fig1_retrieval_headline27.png"]
    md = pr.render(res)
    # No user-study results section: the study is listed only as a reading we do not have.
    assert "## user study" not in md.lower()
    assert "User study: not run (future work)" in md
    assert "not part of any comparison" in md
    assert "Threats to validity" in md
    # Groq counts come from results, not from typed text.
    assert pr.provider_extra.groq_done(res) in md
    assert "## Readings we do not have" in md
    assert f"]({pr.provider_extra.FIG_LINK}fig1_retrieval_headline27.png)" in md


def test_research_figures_are_300_dpi_pngs(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from evaluation import research_figures

    names = research_figures.make(pr.build(), tmp_path)
    assert len(names) >= 5
    for name in names:
        data = (tmp_path / name).read_bytes()
        assert data[:8] == bytes.fromhex("89504e470d0a1a0a") and len(data) > 10_000
        i = data.index(b"pHYs")  # 300 dpi = 11811 pixels per metre
        assert int.from_bytes(data[i + 4 : i + 8], "big") == 11811


def test_failed_judge_runs_are_excluded_and_listed() -> None:
    j = pr.provider_extra.judge_section()
    for rid, f in (j.get("failed_runs") or {}).items():
        assert f["status"].startswith("failed")
        assert rid not in (j.get("manifests") or {})
