"""SQLAlchemy 2.0 declarative models.

Phase 0 ships only ``projects`` (the Alembic baseline). Remaining tables from
CLAUDE.md §5 are added incrementally in Phase 2+ so migrations stay reviewable
and always reflect code that exists.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all DriftWatch tables."""


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "task_type IN ('regression', 'binary', 'multiclass')",
            name="ck_projects_task_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False, default="regression")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
