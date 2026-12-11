"""Webhook alert delivery: escalation detection, dedupe/cooldown, retries, HMAC.

Fired when a project's recommendation *escalates* to INVESTIGATE or RETRAIN
(rank increases vs the previous recommendation). Delivery failures never fail
the recommendation write that triggered them — they are persisted on the
alert event row (`status="failed"`, `last_error`, `attempts`).
"""

import hashlib
import hmac
import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Alert, Project
from app.db.models import Recommendation as RecommendationRow

logger = logging.getLogger(__name__)

ACTION_RANK = {"NO_ACTION": 0, "MONITOR": 1, "COLLECT_LABELS": 2, "INVESTIGATE": 3, "RETRAIN": 4}
ESCALATION_ACTIONS = {"INVESTIGATE", "RETRAIN"}


def is_escalation(previous_action: str | None, action: str) -> bool:
    """True when the new action is INVESTIGATE/RETRAIN and ranks above the previous."""
    if action not in ESCALATION_ACTIONS:
        return False
    if previous_action is None:
        return True
    return ACTION_RANK.get(action, -1) > ACTION_RANK.get(previous_action, -1)


def build_payload(project: Project, recommendation: RecommendationRow) -> dict[str, Any]:
    text = (
        f"[ModelDriftWatch] project '{project.name}' recommendation escalated to "
        f"{recommendation.action} ({recommendation.severity}): {recommendation.summary}"
    )
    return {
        # Slack-compatible: `text` is the field Slack incoming webhooks display.
        "text": text,
        "project_id": project.id,
        "project_name": project.name,
        "level": recommendation.severity,
        "action": recommendation.action,
        "recommendation_id": recommendation.id,
        "summary": recommendation.summary,
        "evidence": list(recommendation.evidence or []),
        "confidence": recommendation.confidence,
    }


def sign_body(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _send_once(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
    """One POST attempt; returns the HTTP status. Patchable in tests."""
    response = httpx.post(url, content=body, headers=headers, timeout=timeout)
    return int(response.status_code)


def dispatch_webhook(
    db: Session,
    settings: Settings,
    project: Project,
    recommendation: RecommendationRow,
    previous_action: str | None,
    *,
    now: datetime | None = None,
) -> Alert | None:
    """Persist + deliver a webhook alert event if this recommendation escalated.

    Returns the persisted Alert row (sent / failed / suppressed), or None when
    the recommendation is not an escalation or no webhook URL is configured.
    """
    if not settings.webhook_url or not is_escalation(previous_action, recommendation.action):
        return None
    now = now or datetime.now(UTC)
    dedupe_key = f"{project.id}:{recommendation.action}:{recommendation.severity}"
    payload = build_payload(project, recommendation)

    recent = (
        db.query(Alert)
        .filter_by(channel="webhook", dedupe_key=dedupe_key, status="sent")
        .order_by(Alert.id.desc())
        .first()
    )
    if recent is not None and recent.created_at is not None:
        created = recent.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        if settings.webhook_cooldown_seconds > 0 and (now - created).total_seconds() < (
            settings.webhook_cooldown_seconds
        ):
            suppressed = Alert(
                project_id=project.id,
                recommendation_id=recommendation.id,
                level=recommendation.severity,
                message=f"[webhook suppressed by cooldown] {payload['text']}",
                channel="webhook",
                status="suppressed",
                dedupe_key=dedupe_key,
                attempts=0,
                payload=payload,
            )
            db.add(suppressed)
            db.commit()
            return suppressed

    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if settings.webhook_signing_secret:
        headers["X-ModelDriftWatch-Signature"] = sign_body(body, settings.webhook_signing_secret)

    attempts = 0
    last_error: str | None = None
    delivered = False
    max_attempts = max(1, settings.webhook_max_retries)
    for attempt in range(1, max_attempts + 1):
        attempts = attempt
        try:
            status = _send_once(
                settings.webhook_url, body, headers, settings.webhook_timeout_seconds
            )
            if 200 <= status < 300:
                delivered = True
                break
            last_error = f"webhook returned HTTP {status}"
        except Exception as exc:  # noqa: BLE001 - persisted below, never raised
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < max_attempts and settings.webhook_retry_backoff_seconds > 0:
            time.sleep(settings.webhook_retry_backoff_seconds * (2 ** (attempt - 1)))

    event = Alert(
        project_id=project.id,
        recommendation_id=recommendation.id,
        level=recommendation.severity,
        message=payload["text"],
        channel="webhook",
        status="sent" if delivered else "failed",
        dedupe_key=dedupe_key,
        attempts=attempts,
        last_error=None if delivered else last_error,
        payload=payload,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event
