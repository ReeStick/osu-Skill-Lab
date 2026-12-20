from tests.reference.skill_quality import interval_metrics, ranking_metrics


def test_duplicate_candidates_and_unknown_grades() -> None:
    assert interval_metrics([(100, 200), (100, 200)], [(100, 200)]) == (1, 1, 0, 0.5, 1.0, 2 / 3)
    assert ranking_metrics([1, 2], {1: 2}, k=2) == (None, None)
    assert ranking_metrics([1, 2], {1: 2, 2: 0}, k=2) == (0.5, 1.0)
    precision, ndcg = ranking_metrics([2, 1], {1: 2, 2: 0}, k=2)
    assert precision == 0.5 and ndcg is not None and 0 < ndcg < 1
