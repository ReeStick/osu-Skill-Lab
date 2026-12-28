"""Evaluate per-skill rankings and one-to-one interval matches on reviewed examples."""

from collections.abc import Mapping, Sequence
from math import log2
from typing import NamedTuple


class RecommendationMetrics(NamedTuple):
    precision: float | None
    recall: float | None
    f1: float | None
    f05: float | None


def recommendation_metrics(pairs: Sequence[tuple[bool, bool]]) -> RecommendationMetrics:
    """Whole-map (review, prediction) pairs. Positive-only panels support recall only."""
    if any(type(y) is not bool or type(p) is not bool for y, p in pairs):
        raise ValueError("Both recommendation and prediction must be explicit booleans")
    tp = sum(y and p for y, p in pairs)
    fp = sum(not y and p for y, p in pairs)
    fn = sum(y and not p for y, p in pairs)
    recall = tp / (tp + fn) if tp + fn else None
    if tp + fn == len(pairs):
        return RecommendationMetrics(None, recall, None, None)
    return RecommendationMetrics(
        tp / (tp + fp) if tp + fp else None,
        recall,
        2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        5 * tp / (5 * tp + 4 * fp + fn) if tp + fp + fn else None,
    )


def ranking_metrics(
    ranking: Sequence[int], grades: Mapping[int, int], k: int = 10
) -> tuple[float | None, float | None]:
    """Grades 0/1/2 mean absent/incidental/substantial; grades must cover the corpus."""
    if (
        k <= 0
        or any(g not in (0, 1, 2) for g in grades.values())
        or len(set(ranking)) != len(ranking)
    ):
        raise ValueError("Invalid ranking or grades")
    if len(grades) < k or any(i not in grades for i in ranking[:k]):
        return None, None
    top = [grades[i] for i in ranking[:k]]

    def dcg(values: Sequence[int]) -> float:
        return sum((float(2**g) - 1) / log2(i + 2) for i, g in enumerate(values))

    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    return sum(g == 2 for g in top) / k, dcg(top) / ideal if ideal else None


def interval_metrics(
    found: Sequence[tuple[float, float]], truth: Sequence[tuple[float, float]]
) -> tuple[int, int, int, float | None, float | None, float | None]:
    """Both interval lists refer to one fully reviewed difficulty and one skill."""
    if any(b <= a for a, b in (*found, *truth)):
        raise ValueError("Invalid interval")
    pairs = []
    for i, (a, b) in enumerate(found):
        for j, (c, d) in enumerate(truth):
            iou = max(0, min(b, d) - max(a, c)) / (max(b, d) - min(a, c))
            if iou >= 0.5:
                pairs.append((-iou, a, c, i, j))
    used = set()
    matched = set()
    for _, _, _, i, j in sorted(pairs):
        if i not in used and j not in matched:
            used.add(i)
            matched.add(j)
    tp = len(used)
    fp = len(found) - tp
    fn = len(truth) - tp
    return (
        tp,
        fp,
        fn,
        tp / len(found) if found else None,
        tp / len(truth) if truth else None,
        2 * tp / (2 * tp + fp + fn) if found or truth else None,
    )
