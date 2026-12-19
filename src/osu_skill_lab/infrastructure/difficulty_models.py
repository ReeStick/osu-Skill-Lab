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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from osu_skill_lab.infrastructure.database import Base


class DifficultyResult(Base):
    __tablename__ = "difficulty_snapshots"
    __table_args__ = (
        CheckConstraint("octet_length(identity_sha256) = 32", name="identity_length"),
        CheckConstraint(
            "(status = 'complete' AND error_code IS NULL AND star_rating IS NOT NULL "
            "AND aim_difficulty IS NOT NULL AND speed_difficulty IS NOT NULL "
            "AND (flashlight_difficulty IS NOT NULL "
            "OR configuration->>'schema_version' = 'osu-difficulty/2') "
            "AND slider_factor IS NOT NULL "
            "AND max_combo IS NOT NULL) OR "
            "(status IN ('failed', 'unsupported') AND error_code IS NOT NULL "
            "AND star_rating IS NULL AND aim_difficulty IS NULL AND speed_difficulty IS NULL "
            "AND flashlight_difficulty IS NULL AND slider_factor IS NULL AND max_combo IS NULL)",
            name="result_state",
        ),
        CheckConstraint(
            "(status = 'complete' AND configuration->>'reading_supported' = 'true' "
            "AND reading_difficulty IS NOT NULL) OR "
            "(NOT (status = 'complete' AND configuration->>'reading_supported' = 'true') "
            "AND reading_difficulty IS NULL)",
            name="reading_state",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    input_id: Mapped[int] = mapped_column(
        ForeignKey("beatmap_inputs.id", ondelete="RESTRICT"), index=True
    )
    identity_sha256: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    parser_version: Mapped[str] = mapped_column(String(64))
    configuration: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(64))
    star_rating: Mapped[float | None] = mapped_column(Float)
    aim_difficulty: Mapped[float | None] = mapped_column(Float)
    speed_difficulty: Mapped[float | None] = mapped_column(Float)
    flashlight_difficulty: Mapped[float | None] = mapped_column(Float)
    slider_factor: Mapped[float | None] = mapped_column(Float)
    max_combo: Mapped[int | None] = mapped_column(Integer)
    reading_difficulty: Mapped[float | None] = mapped_column(Float)
    elapsed_ms: Mapped[float] = mapped_column(Float)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
