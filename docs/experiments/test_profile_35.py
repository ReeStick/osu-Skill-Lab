"""Synthetic fixtures only. Neither player responses nor held-out maps are opened."""

import pytest

from docs.experiments.echo_profile_35 import TAGS, cohort, combine, match_tag
from docs.experiments.metrics_35 import score_panel


def test_direct_only_unique_and_screened():
    vote = dict(mid=2, sid=1, tag=22, votes=3)
    snapshot = dict(tag=22, rows=[vote])
    row = dict(sid=1, mid=2, md5="a" * 32, sha256="b" * 64, sr=5, analysis_id=4)
    seen = []

    def select(rows, blocked=()):
        return list(match_tag(snapshot, 22, {2: rows}, blocked, seen.extend))

    assert not select([row], {1})
    assert not select([row, row])
    assert not select([dict(row, sid=9)])
    direct = select([row])
    assert seen == [(1, 2, "a" * 32)]
    result = combine(direct)
    assert "analysis_id" not in result[0]
    assert result[0]["cohort"] == cohort(1)
    assert result[0]["positive"] == [dict(tag="jumps", tag_id=22, votes=3)]
    with pytest.raises(ValueError):
        combine(direct * 2)
    assert not combine([direct[0], dict(direct[0], mid=9)])
    for invalid in [dict(vote, votes=0), dict(vote, tag=5), dict(vote, votes=True)]:
        snapshot["rows"] = [invalid]
        with pytest.raises(ValueError):
            select([row])


def test_macro_needs_direct_negatives_and_correct_inputs():
    tags = tuple(TAGS.values())
    panel = [dict(id=i, sha256=str(i)) for i in range(20)]
    answers = {str(i): {t.title(): "yes" if i < 10 else "no" for t in tags} for i in range(20)}
    export = dict(round=35, mode="NoMod", maps=panel, answers=answers)
    reports = {
        i: dict(
            source_sha256=str(i),
            configuration_sha256="v",
            tech=dict(is_candidate=i < 10),
            candidate_roles={t: "primary" if i < 10 else "secondary" for t in tags if t != "tech"},
        )
        for i in range(20)
    }
    assert score_panel(export, panel, reports) == (1, 1, 1, 1)
    answers["10"]["Reading"] = "unsure"
    assert score_panel(export, panel, reports) is None
    del answers["10"]["Reading"]
    assert score_panel(export, panel, reports) is None
    reports[1]["source_sha256"] = "wrong"
    with pytest.raises(ValueError):
        score_panel(export, panel, reports)
