from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    LargeBinary,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from osu_skill_lab.infrastructure.database import Base


class PerformanceResult(Base):
    __tablename__ = "performance_snapshots"
    __table_args__ = (
        CheckConstraint("octet_length(identity_sha256) = 32", name="identity_length"),
        CheckConstraint(
            "great >= 0 AND ok >= 0 AND meh >= 0 AND miss >= 0 AND max_combo >= 0 "
            "AND large_tick_hit >= 0 AND large_tick_miss >= 0 AND slider_tail_hit >= 0 "
            "AND great::bigint + ok + meh + miss = maximum_great "
            "AND large_tick_hit::bigint + large_tick_miss = maximum_large_ticks "
            "AND slider_tail_hit <= maximum_slider_tails AND accuracy BETWEEN 0 AND 1",
            name="score_context",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    difficulty_id: Mapped[int] = mapped_column(
        ForeignKey("difficulty_snapshots.id", ondelete="RESTRICT"), index=True
    )
    identity_sha256: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    schema_version: Mapped[str] = mapped_column(String(64))
    great: Mapped[int] = mapped_column(Integer)
    ok: Mapped[int] = mapped_column(Integer)
    meh: Mapped[int] = mapped_column(Integer)
    miss: Mapped[int] = mapped_column(Integer)
    max_combo: Mapped[int] = mapped_column(Integer)
    large_tick_hit: Mapped[int] = mapped_column(Integer)
    large_tick_miss: Mapped[int] = mapped_column(Integer)
    slider_tail_hit: Mapped[int] = mapped_column(Integer)
    maximum_great: Mapped[int] = mapped_column(Integer)
    maximum_large_ticks: Mapped[int] = mapped_column(Integer)
    maximum_slider_tails: Mapped[int] = mapped_column(Integer)
    accuracy: Mapped[float] = mapped_column(Float)
    total_pp: Mapped[float] = mapped_column(Float)
    aim_pp: Mapped[float] = mapped_column(Float)
    speed_pp: Mapped[float] = mapped_column(Float)
    accuracy_pp: Mapped[float] = mapped_column(Float)
    flashlight_pp: Mapped[float] = mapped_column(Float)
    reading_pp: Mapped[float] = mapped_column(Float)
    effective_miss_count: Mapped[float] = mapped_column(Float)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
