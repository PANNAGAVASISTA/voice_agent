"""Overview Dashboard KPIs, Severity Distribution, and Recent Alerts endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import EvidenceVault, Investigation, LogFile, SecurityEvent, User

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/overview")
def get_dashboard_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return SOC overview KPIs, severity distribution, and recent alerts."""
    total_logs_parsed = db.query(SecurityEvent).count()
    total_log_files = db.query(LogFile).count()
    flagged_anomalies = db.query(SecurityEvent).filter(SecurityEvent.is_anomalous.is_(True)).count()
    verified_evidence = db.query(EvidenceVault).filter(EvidenceVault.integrity_status == "VERIFIED").count()
    tampered_evidence = db.query(EvidenceVault).filter(EvidenceVault.integrity_status == "TAMPERED").count()
    total_evidence = db.query(EvidenceVault).count()
    active_investigations = db.query(Investigation).filter(Investigation.status != "RESOLVED").count()

    # Severity distribution across investigations + anomaly tiers
    all_events = db.query(SecurityEvent).all()
    severity_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for ev in all_events:
        if not ev.is_anomalous:
            severity_counts["LOW"] += 1
        elif ev.anomaly_score >= 0.90:
            severity_counts["CRITICAL"] += 1
        elif ev.anomaly_score >= 0.78:
            severity_counts["HIGH"] += 1
        else:
            severity_counts["MEDIUM"] += 1

    recent_alerts = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.is_anomalous.is_(True))
        .order_by(SecurityEvent.id.desc())
        .limit(8)
        .all()
    )

    return {
        "user_role": current_user.role,
        "system_mode": "Local Single-Instance Mode",
        "kpis": {
            "total_logs_parsed": total_logs_parsed,
            "total_log_files": total_log_files,
            "flagged_anomalies": flagged_anomalies,
            "verified_evidence_items": verified_evidence,
            "tampered_evidence_items": tampered_evidence,
            "total_evidence_items": total_evidence,
            "active_investigations": active_investigations,
        },
        "severity_distribution": [
            {"severity": "CRITICAL", "count": severity_counts["CRITICAL"]},
            {"severity": "HIGH", "count": severity_counts["HIGH"]},
            {"severity": "MEDIUM", "count": severity_counts["MEDIUM"]},
            {"severity": "LOW", "count": severity_counts["LOW"]},
        ],
        "recent_alerts": [
            {
                "id": ev.id,
                "timestamp": ev.timestamp,
                "source_ip": ev.source_ip,
                "destination_ip": ev.destination_ip,
                "username": ev.username,
                "event_type": ev.event_type,
                "status": ev.status,
                "anomaly_score": ev.anomaly_score,
                "detection_reason": ev.detection_reason,
            }
            for ev in recent_alerts
        ],
    }
