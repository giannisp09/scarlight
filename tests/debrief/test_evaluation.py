import copy
import json

import pytest

from scarlight_review import evaluation, provider, report


def test_offline_demo_has_real_citation_and_unknown_duration(monkeypatch):
    monkeypatch.setattr(provider, "generate", lambda *_: pytest.fail("The demo must remain offline"))
    sample = evaluation.demo_report()
    assert "access_logging = disabled" in report.render_markdown(sample)
    assert "duration is unknown" in json.dumps(sample)
    assert sample["findings"][0]["citations"][0]["status"] == "citation matched"


def test_replay_preserves_per_case_regressions_and_classifies_quotes(monkeypatch):
    monkeypatch.setattr(provider, "generate", lambda *_: pytest.fail("Scoring must remain offline"))
    result = evaluation.score_recordings()
    assert result["totals"]["v1"] == {
        "correct": 3, "expected": 3, "unsupported": 2, "citations_matched": 6, "citations_total": 7,
    }
    assert result["totals"]["v2"] == {
        "correct": 2, "expected": 3, "unsupported": 1, "citations_matched": 3, "citations_total": 3,
    }
    assert result["skill_diff"].startswith("--- v1.md")
    assert "two-services / v2 | 1/2" in evaluation.render_scores(result)


def test_changed_draft_requires_fresh_finding_classification(monkeypatch):
    read = evaluation._read
    modified = copy.deepcopy(read("recordings.json"))
    modified["cases"]["two-services"]["v1"]["open_questions"] = []
    monkeypatch.setattr(evaluation, "_read", lambda name: modified if name == "recordings.json" else read(name))
    with pytest.raises(ValueError, match="fresh adjudication"):
        evaluation.score_recordings()
