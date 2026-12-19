"""Half-open time bounds shared by local analytical measurements."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class TimeRange:
    start_ms: float
    end_ms: float

    def __post_init__(self) -> None:
        if not (
            isfinite(self.start_ms)
            and isfinite(self.end_ms)
            and isfinite(self.end_ms - self.start_ms)
            and self.end_ms > self.start_ms
        ):
            raise ValueError("Expected a finite, nonempty time range")

    @property
    def duration_ms(self) -> float:
        return self.end_ms - self.start_ms
