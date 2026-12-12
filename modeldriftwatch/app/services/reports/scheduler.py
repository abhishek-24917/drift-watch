"""Simple periodic report scheduler (no external queue required).

Each tick, projects whose latest drift run is newer than their last scheduled
report get a fresh scheduled report. The loop runs as a single asyncio task
in the app process (single-instance assumption documented in Phase 10).
"""

import asyncio
import logging

from sqlalchemy.orm import Session, sessionmaker

from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import DriftRun, Project, Report
from modeldriftwatch.app.services.reports.builder import generate_report

logger = logging.getLogger(__name__)


def generate_due_reports(session_factory: sessionmaker[Session], settings: Settings) -> int:
    """Generate scheduled reports for projects with newer drift runs. Returns count."""
    generated = 0
    session = session_factory()
    try:
        projects = session.query(Project).all()
        for project in projects:
            latest_run = (
                session.query(DriftRun)
                .filter_by(project_id=project.id)
                .order_by(DriftRun.id.desc())
                .first()
            )
            if latest_run is None:
                continue
            last_scheduled = (
                session.query(Report)
                .filter_by(project_id=project.id, kind="scheduled")
                .order_by(Report.id.desc())
                .first()
            )
            if (
                last_scheduled is not None
                and last_scheduled.created_at is not None
                and latest_run.created_at is not None
                and last_scheduled.created_at >= latest_run.created_at
            ):
                continue
            generate_report(session, settings, project, latest_run, kind="scheduled")
            generated += 1
            logger.info(
                "scheduled report generated for project %s (run %s)", project.id, latest_run.id
            )
        return generated
    finally:
        session.close()


async def run_scheduler(
    session_factory: sessionmaker[Session], settings: Settings, stop_event: asyncio.Event
) -> None:
    while not stop_event.is_set():
        try:
            generate_due_reports(session_factory, settings)
        except Exception:
            logger.exception("scheduled report generation failed")
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=float(settings.report_interval_seconds)
            )
        except TimeoutError:
            continue
