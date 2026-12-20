from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.marketplace import Listing
from app.models.social import AuditLog, Report
from app.models.user import User
from app.schemas.social import (
    AuditLogResponse,
    ReportCreateRequest,
    ReportResolveRequest,
    ReportResponse,
)

router = APIRouter(prefix="/api/v1", tags=["moderation"])


@router.post("/reports", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def submit_report(
    payload: ReportCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Report:
    """Submit a moderation report against a listing or user."""
    if payload.target_type == "listing" and db.get(Listing, payload.target_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    if payload.target_type == "user" and db.get(User, payload.target_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    report = Report(
        reporter_id=current_user.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        reason=payload.reason.strip(),
        status="open",
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@router.get("/admin/reports", response_model=list[ReportResponse])
def admin_list_reports(
    status_filter: str | None = Query(default=None, alias="status"),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[Report]:
    """Admin-only list of moderation reports."""
    stmt = select(Report).order_by(Report.created_at.desc())
    if status_filter is not None:
        stmt = stmt.where(Report.status == status_filter)
    return list(db.scalars(stmt).all())


@router.post("/admin/reports/{report_id}/resolve", response_model=ReportResponse)
def admin_resolve_report(
    report_id: uuid.UUID,
    payload: ReportResolveRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Report:
    """Admin-only action to resolve/dismiss a report and record an immutable audit log entry."""
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")

    now = datetime.now(timezone.utc)
    report.status = payload.status
    report.resolved_by_id = admin.id
    report.resolution_note = payload.resolution_note.strip()
    report.resolved_at = now

    actions_taken = [f"report_{payload.status}"]

    if payload.archive_listing and report.target_type == "listing":
        listing = db.get(Listing, report.target_id)
        if listing is not None:
            listing.status = "archived"
            actions_taken.append("listing_archived")

    if payload.deactivate_user and report.target_type == "user":
        target_user = db.get(User, report.target_id)
        if target_user is not None:
            target_user.is_active = False
            actions_taken.append("user_deactivated")

    audit = AuditLog(
        actor_id=admin.id,
        action=",".join(actions_taken),
        target_type=report.target_type,
        target_id=report.target_id,
        details=f"Report {report.id}: {report.resolution_note or 'no note'}",
    )
    db.add(audit)
    db.commit()
    db.refresh(report)
    return report


@router.get("/admin/audit-logs", response_model=list[AuditLogResponse])
def admin_list_audit_logs(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AuditLog]:
    """Admin-only immutable audit log feed."""
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(100)
    return list(db.scalars(stmt).all())
