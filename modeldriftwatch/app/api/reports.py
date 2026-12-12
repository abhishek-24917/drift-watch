"""Report generation, listing, and download."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from modeldriftwatch.app.api.helpers import get_project_or_404
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import DriftRun, Report
from modeldriftwatch.app.deps import get_app_settings, get_db, require_api_key
from modeldriftwatch.app.schemas.reports import ReportCreateRequest, ReportOut
from modeldriftwatch.app.services.reports.builder import generate_report

router = APIRouter(tags=["reports"])


@router.post(
    "/projects/{project_id}/reports",
    response_model=list[ReportOut],
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def create_report(
    project_id: int,
    payload: ReportCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[Report]:
    project = get_project_or_404(db, project_id)
    if payload.drift_run_id is not None:
        run = db.get(DriftRun, payload.drift_run_id)
        if run is None or run.project_id != project_id:
            raise HTTPException(status_code=404, detail="Drift run not found for this project.")
    else:
        run = (
            db.query(DriftRun).filter_by(project_id=project_id).order_by(DriftRun.id.desc()).first()
        )
        if run is None:
            raise HTTPException(status_code=404, detail="No drift runs to report on yet.")
    return generate_report(db, settings, project, run, kind="on_demand")


@router.get("/projects/{project_id}/reports", response_model=list[ReportOut])
def list_reports(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Report]:
    get_project_or_404(db, project_id)
    return (
        db.query(Report)
        .filter_by(project_id=project_id)
        .order_by(Report.id.desc())
        .limit(limit)
        .all()
    )


@router.get("/reports/{report_id}/download", dependencies=[Depends(require_api_key)])
def download_report(report_id: int, request: Request, inline: bool = False) -> FileResponse:
    db: Session = request.app.state.session_factory()
    try:
        report = db.get(Report, report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found.")
        path = Path(report.storage_path)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Report file is no longer available.")
        media = "text/html" if report.format == "html" else "application/json"
        disposition = "inline" if inline else "attachment"
        return FileResponse(
            path,
            media_type=media,
            filename=path.name,
            headers={"Content-Disposition": f'{disposition}; filename="{path.name}"'},
        )
    finally:
        db.close()
