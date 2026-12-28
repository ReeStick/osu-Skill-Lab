from tests.reference.skill_quality import interval_metrics, ranking_metrics, recommendation_metrics


def test_false_recommendations_have_more_weight_than_missed_maps() -> None:
    extra = recommendation_metrics([(True, True), (False, True)])
    missed = recommendation_metrics([(True, True), (True, False), (False, False)])
    assert extra == (0.5, 1, 2 / 3, 5 / 9)
    assert missed == (1, 0.5, 2 / 3, 5 / 6)


def test_sparse_recommendation_panels() -> None:
    assert recommendation_metrics([]) == (None, None, None, None)
    assert recommendation_metrics([(True, True), (True, False)]) == (None, 0.5, None, None)
    assert recommendation_metrics([(False, False), (True, False)]) == (None, 0, 0, 0)
    assert recommendation_metrics([(False, True)]) == (0, None, 0, 0)
    assert recommendation_metrics([(False, False), (True, True)]) == (1, 1, 1, 1)


def test_duplicate_candidates_and_unknown_grades() -> None:
    assert interval_metrics([(100, 200), (100, 200)], [(100, 200)]) == (1, 1, 0, 0.5, 1.0, 2 / 3)
    assert ranking_metrics([1, 2], {1: 2}, k=2) == (None, None)
    assert ranking_metrics([1, 2], {1: 2, 2: 0}, k=2) == (0.5, 1.0)
    precision, ndcg = ranking_metrics([2, 1], {1: 2, 2: 0}, k=2)
    assert precision == 0.5 and ndcg is not None and 0 < ndcg < 1
