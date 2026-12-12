"""Project endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from modeldriftwatch.app.db.models import Project
from modeldriftwatch.app.deps import get_db, require_api_key
from modeldriftwatch.app.schemas.projects import ProjectCreate, ProjectOut

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post(
    "", response_model=ProjectOut, status_code=201, dependencies=[Depends(require_api_key)]
)
def create_project(payload: ProjectCreate, db: Annotated[Session, Depends(get_db)]) -> Project:
    if db.query(Project).filter(Project.name == payload.name).first():
        raise HTTPException(
            status_code=409, detail=f"Project name '{payload.name}' already exists."
        )
    project = Project(
        name=payload.name, description=payload.description, task_type=payload.task_type
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectOut])
def list_projects(
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Project]:
    return db.query(Project).order_by(Project.id).offset(offset).limit(limit).all()


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Annotated[Session, Depends(get_db)]) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project
