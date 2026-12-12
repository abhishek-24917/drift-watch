"""Repositories: small parameterized query helpers used by routers."""

from sqlalchemy.orm import Session

from modeldriftwatch.app.db.models import ModelVersion, Project, ReferenceDataset


def get_project(session: Session, project_id: int) -> Project | None:
    return session.get(Project, project_id)


def latest_reference(session: Session, project_id: int) -> ReferenceDataset | None:
    return (
        session.query(ReferenceDataset)
        .filter(ReferenceDataset.project_id == project_id)
        .order_by(ReferenceDataset.id.desc())
        .first()
    )


def active_model_version(session: Session, project_id: int) -> ModelVersion | None:
    return (
        session.query(ModelVersion)
        .filter(ModelVersion.project_id == project_id, ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.id.desc())
        .first()
    )
