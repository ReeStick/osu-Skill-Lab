"""Exercise isolation with synthetic identities, without project snapshots."""

import hashlib
from pathlib import Path

import pytest

# The standalone pytest entry point does not put the research scripts on sys.path.
with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from docs.experiments import tag_sets_17 as sets


def data() -> tuple[list[sets.Pack], dict[str, str], sets.Training, sets.History]:
    packs = [
        sets.Pack(id="a", likes=1, entries=[(i, i, f"{i:032x}") for i in range(1, 8)]),
        sets.Pack(id="b", likes=2, entries=[(i, i + 10, f"{i + 10:032x}") for i in range(1, 12)]),
    ]
    tags = {"a": "tech", "b": "slider_tech"}
    trained = {("a", 1, 1): "a" * 64, ("b", 8, 18): "b" * 64}
    prior = sets.History(sid={2}, mid={13}, md5={f"{14:032x}"})
    return packs, tags, trained, prior


QUOTAS = {"tech": 1, "slider_tech": 1}


def test_other_difficulties_in_a_seen_group_are_excluded_across_tags() -> None:
    panels = sets.split(*data(), QUOTAS)
    assert panels == sets.split(*data(), QUOTAS)
    assert {r["sid"] for r in panels["train"]} == {1, 8}
    fresh = [r["sid"] for role in sets.FRESH for r in panels[role]]
    assert sorted(fresh) == [5, 6, 7, 9, 10, 11]
    for rows in panels.values():
        assert {r["tag"] for r in rows} == QUOTAS.keys()


@pytest.mark.parametrize("alias", [(10, 1, "f" * 32), (10, 30, f"{1:032x}")])
def test_conflicting_difficulty_or_checksum_blocks_assignment(alias: tuple[int, int, str]) -> None:
    packs, tags, trained, prior = data()
    packs[1]["entries"].append(alias)
    with pytest.raises(ValueError, match="Ambiguous"):
        sets.split(packs, tags, trained, prior, QUOTAS)


def test_missing_replacement_or_likes_blocks_assignment() -> None:
    packs, tags, trained, prior = data()
    packs[0]["entries"].pop()
    with pytest.raises(ValueError, match="Insufficient"):
        sets.split(packs, tags, trained, prior, QUOTAS)
    packs[0]["likes"] = 0
    with pytest.raises(ValueError, match="Unconfirmed"):
        sets.split(packs, tags, trained, prior, QUOTAS)


def test_reader_rejects_closed_roles_and_changed_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    panels = sets.split(*data(), QUOTAS)
    monkeypatch.setattr(sets, "OUT", tmp_path)
    index = sets.registry(panels)
    (tmp_path / "assigned.json").write_bytes(index)
    monkeypatch.setitem(sets.DIGESTS, "assigned", hashlib.sha256(index).hexdigest())
    monkeypatch.setattr(sets, "REGISTRY", tmp_path / "assigned.json")
    monkeypatch.setattr(sets, "REGISTRY_SHA", hashlib.sha256(index).hexdigest())
    for role, rows in panels.items():
        raw = sets.encode(rows)
        (tmp_path / f"{role}.json").write_bytes(raw)
        monkeypatch.setitem(sets.DIGESTS, role, hashlib.sha256(raw).hexdigest())
    current = tmp_path / "current"
    current.mkdir()
    monkeypatch.setattr(sets, "CURRENT", current)
    for role in sets.CURRENT_DIGESTS:
        (current / f"{role}.json").write_bytes((tmp_path / f"{role}.json").read_bytes())
        monkeypatch.setitem(sets.CURRENT_DIGESTS, role, sets.DIGESTS[role])
    for role in ("train", "test"):
        assert [r["tag"] for r in sets.development(role, "tech")] == ["tech"]
    for role in ("validation", "replacement", "unknown"):
        with pytest.raises(ValueError, match="Expected"):
            sets.development(role, "tech")
    (current / "validation.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="Unexpected snapshot"):
        sets.development("test", "tech")


def test_outside_sources_checked_without_reading_holdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    panels = sets.split(*data(), QUOTAS)
    panels["extra"] = [sets.Entry(tag="tech", pack="a", sid=40, mid=41, md5="e" * 32, sha256=None)]
    index = sets.registry(panels)
    (tmp_path / "assigned.json").write_bytes(index)
    monkeypatch.setattr(sets, "REGISTRY", tmp_path / "assigned.json")
    monkeypatch.setattr(sets, "REGISTRY_SHA", hashlib.sha256(index).hexdigest())
    sets.check_external([(50, 60, "c" * 32)])
    for role in panels:
        row = panels[role][0]
        for item in ((row["sid"], 60, "c" * 32), (50, row["mid"], "c" * 32), (50, 60, row["md5"])):
            with pytest.raises(ValueError, match="overlaps"):
                sets.check_external([item])
    with pytest.raises(ValueError, match="Incomplete"):
        sets.check_external([(0, 60, "c" * 32)])
