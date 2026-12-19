"""Supported constant-rate research gameplay contexts."""

from dataclasses import dataclass
from math import isfinite

EZ, HD, HR, DT, HT = 2, 8, 16, 64, 256
MODS = {"EZ": EZ, "HD": HD, "HR": HR, "DT": DT, "HT": HT}


@dataclass(frozen=True, slots=True)
class PlaybackContext:
    mods: int = 0
    clock_rate: float = 1.0

    def __post_init__(self) -> None:
        if self.mods & ~sum(MODS.values()) or self.mods < 0:
            raise ValueError("Unsupported gameplay mods")
        if self.mods & EZ and self.mods & HR or self.mods & DT and self.mods & HT:
            raise ValueError("Incompatible gameplay mods")
        rate = self.clock_rate
        if not isfinite(rate) or not 0.5 <= rate <= 2 or abs(rate * 100 - round(rate * 100)) > 1e-8:
            raise ValueError("Clock rate must have at most two decimal places")
        if self.mods & DT:
            valid = 1.01 <= rate <= 2
        elif self.mods & HT:
            valid = 0.5 <= rate <= 0.99
        else:
            valid = rate == 1
        if not valid:
            raise ValueError("Clock rate is incompatible with selected speed mod")

    @classmethod
    def from_names(cls, names: str, clock_rate: float | None = None) -> "PlaybackContext":
        mask = 0
        if names.upper() not in ("", "NM"):
            for name in names.upper().split(","):
                name = name.strip()
                if name not in MODS or mask & MODS[name]:
                    raise ValueError("Expected comma-separated EZ, HD, HR, DT, HT")
                mask |= MODS[name]
        if clock_rate is None:
            clock_rate = 1.5 if mask & DT else 0.75 if mask & HT else 1.0
        elif not mask & (DT | HT):
            mask |= DT if clock_rate > 1 else HT if clock_rate < 1 else 0
        return cls(mask, clock_rate)


NOMOD = PlaybackContext()
