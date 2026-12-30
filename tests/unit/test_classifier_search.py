import pytest

from osu_skill_lab.analysis.classifier import FAMILIES, TAGS
from osu_skill_lab.application.catalogue import search_terms


def test_search_operators_and_quoted_tags() -> None:
    assert search_terms('Artist "map name" stars>=7 AR<9.5 tag="Spaced Streams" -tag=tech') == (
        ["Artist", "map name"],
        [("stars", ">=", 7.0), ("ar", "<", 9.5)],
        ["spaced streams", "-tech"],
    )
    assert search_terms("don't #1 sr=5")[0] == ["don't", "#1"]
    with pytest.raises(ValueError):
        search_terms("stars>=bad")
    with pytest.raises(ValueError):
        search_terms('tag="spaced streams')


def test_families_use_model_vocabulary() -> None:
    assert len(set(TAGS)) == 58
    for parent, subtypes in FAMILIES.items():
        assert parent in TAGS and set(subtypes) <= set(TAGS)
