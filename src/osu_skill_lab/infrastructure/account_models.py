from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from osu_skill_lab.infrastructure.database import Base


class Account(Base):
    __tablename__ = "mattern_accounts"

    osu_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[str] = mapped_column(String(128))
    avatar_url: Mapped[str] = mapped_column(String(1024))
    admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class LoginSession(Base):
    __tablename__ = "mattern_sessions"

    digest: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    osu_id: Mapped[int] = mapped_column(
        ForeignKey("mattern_accounts.osu_id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class OAuthState(Base):
    __tablename__ = "mattern_oauth_states"

    digest: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ProcessingControl(Base):
    __tablename__ = "mattern_processing"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    latest_archive: Mapped[str | None] = mapped_column(String(80))
    scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scan_issue: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
