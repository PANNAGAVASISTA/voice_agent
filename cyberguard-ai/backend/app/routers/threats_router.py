"""Threat Detection, Rule/Isolation Forest Analysis, and Chronological Timeline endpoints (FR-03, FR-04, UC-02)."""

from collections import defaultdict
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..auth import require_roles
from ..database import get_db
from ..models import LogFile, SecurityEvent, User
from ..schemas import SecurityEventOut
from ..services.analyzer import analyze_event_batch

router = APIRouter(prefix="/api/threats", tags=["Threat Detection & Timeline"])


@router.get("/events")
def list_security_events(
    anomalous_only: bool = Query(False),
    status_filter: Optional[str] = Query(None),
    username: Optional[str] = Query(None),
    source_ip: Optional[str] = Query(None),
    log_file_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "analyst", "investigator")),
):
    """Return filterable security events with rule-based & mock Isolation Forest annotations."""
    query = db.query(SecurityEvent)
    if anomalous_only:
        query = query.filter(SecurityEvent.is_anomalous.is_(True))
    if status_filter and status_filter in {"SUCCESS", "FAILED"}:
        query = query.filter(SecurityEvent.status == status_filter)
    if username:
        query = query.filter(SecurityEvent.username.ilike(f"%{username.strip()}%"))
    if source_ip:
        query = query.filter(SecurityEvent.source_ip.ilike(f"%{source_ip.strip()}%"))
    if log_file_id:
        query = query.filter(SecurityEvent.log_file_id == log_file_id)

    events = query.order_by(SecurityEvent.timestamp.asc(), SecurityEvent.id.asc()).all()
    if search:
        term = search.strip().lower()
        events = [
            ev
            for ev in events
            if term in ev.username.lower()
            or term in ev.source_ip.lower()
            or term in ev.destination_ip.lower()
            or term in ev.event_type.lower()
            or term in ev.detection_reason.lower()
        ]

    log_files = db.query(LogFile).order_by(LogFile.id.desc()).all()
    distinct_users = sorted({e.username for e in db.query(SecurityEvent.username).all()})
    distinct_ips = sorted({e.source_ip for e in db.query(SecurityEvent.source_ip).all()})

    return {
        "events": [SecurityEventOut.model_validate(e) for e in events],
        "filters": {
            "users": distinct_users,
            "source_ips": distinct_ips,
            "log_files": [{"id": lf.id, "filename": lf.filename, "source_type": lf.source_type} for lf in log_files],
        },
    }


@router.post("/analyze/{log_file_id}")
def run_log_analysis(
    log_file_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "analyst")),
):
    """Re-run rule-based checks and mock Isolation Forest scoring on a stored log file (UC-02)."""
    log_file = db.query(LogFile).filter(LogFile.id == log_file_id).first()
    if not log_file:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log file not found.")

    events = db.query(SecurityEvent).filter(SecurityEvent.log_file_id == log_file_id).all()
    if not events:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Stored log file is empty.")

    raw_rows = [
        {
            "timestamp": e.timestamp,
            "source_ip": e.source_ip,
            "destination_ip": e.destination_ip,
            "username": e.username,
            "event_type": e.event_type,
            "status": e.status,
        }
        for e in events
    ]
    analyzed, brute_force_count = analyze_event_batch(raw_rows)
    for ev_obj, res in zip(events, analyzed):
        ev_obj.is_anomalous = res["is_anomalous"]
        ev_obj.anomaly_score = res["anomaly_score"]
        ev_obj.detection_reason = res["detection_reason"]

    log_file.status = "ANALYZED"
    db.commit()

    anomalies = sum(1 for r in analyzed if r["is_anomalous"])
    message = (
        f"Analysis complete: {anomalies} anomalous event(s) and {brute_force_count} brute-force sequence(s) flagged."
        if anomalies > 0
        else "No anomalies detected in the selected log file."
    )
    return {
        "log_file_id": log_file_id,
        "anomalies_detected": anomalies,
        "brute_force_sequences": brute_force_count,
        "message": message,
    }


@router.get("/timeline")
def get_incident_timeline(
    entity_type: str = Query("user", pattern="^(user|ip|all)$"),
    entity_value: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "analyst", "investigator")),
):
    """Build a chronological incident timeline linking correlated events by User or IP (FR-04)."""
    query = db.query(SecurityEvent)
    if entity_type == "user" and entity_value:
        query = query.filter(SecurityEvent.username == entity_value)
    elif entity_type == "ip" and entity_value:
        query = query.filter(
            (SecurityEvent.source_ip == entity_value) | (SecurityEvent.destination_ip == entity_value)
        )

    events = query.order_by(SecurityEvent.timestamp.asc(), SecurityEvent.id.asc()).all()

    # Build lightweight NetworkX-style correlation edges summary
    edge_counts = defaultdict(lambda: {"count": 0, "anomalous": 0})
    for ev in events:
        key = (ev.username, ev.source_ip, ev.destination_ip)
        edge_counts[key]["count"] += 1
        if ev.is_anomalous:
            edge_counts[key]["anomalous"] += 1

    correlations = [
        {
            "username": k[0],
            "source_ip": k[1],
            "destination_ip": k[2],
            "event_count": v["count"],
            "anomalous_count": v["anomalous"],
        }
        for k, v in edge_counts.items()
    ]

    all_users = sorted({e.username for e in db.query(SecurityEvent.username).all()})
    all_ips = sorted({e.source_ip for e in db.query(SecurityEvent.source_ip).all()})

    return {
        "entity_type": entity_type,
        "entity_value": entity_value,
        "timeline": [SecurityEventOut.model_validate(e) for e in events],
        "correlations": correlations,
        "available_users": all_users,
        "available_ips": all_ips,
    }
