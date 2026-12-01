"""Investigations, AI Assistant RAG Mock, Report Preview, and PDF Export endpoints (FR-07, FR-08, UC-04)."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..auth import require_roles
from ..database import get_db
from ..models import EvidenceVault, Investigation, SecurityEvent, User
from ..schemas import AIChatRequest, AIChatResponse, InvestigationOut
from ..services.pdf_export import build_investigation_pdf
from ..services.rag_mock import answer_forensic_query

router = APIRouter(prefix="/api", tags=["Investigations & AI Assistant"])

MOCK_EVALUATION_METRICS = {
    "accuracy": 96.4,
    "precision": 94.8,
    "recall": 95.2,
    "f1_score": 95.0,
    "false_positive_rate": 2.1,
    "benchmark_note": "Week 1-3 Baseline Placeholder (CICIDS2017 / Synthetic Logs target per NFR-02)",
}


def _assemble_report_data(db: Session, investigation: Investigation) -> dict:
    flagged_events = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.is_anomalous.is_(True))
        .order_by(SecurityEvent.timestamp.asc())
        .all()
    )
    evidence_items = db.query(EvidenceVault).order_by(EvidenceVault.id.asc()).all()
    return {
        "investigation": {
            "id": investigation.id,
            "title": investigation.title,
            "severity": investigation.severity,
            "status": investigation.status,
            "summary": investigation.summary,
            "recommendations": investigation.recommendations,
            "created_at": investigation.created_at.isoformat(),
        },
        "evaluation_metrics": MOCK_EVALUATION_METRICS,
        "flagged_events": [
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
            for ev in flagged_events
        ],
        "evidence_items": [
            {
                "id": item.id,
                "evidence_code": item.evidence_code,
                "filename": item.filename,
                "sha256_hash": item.sha256_hash,
                "integrity_status": item.integrity_status,
                "last_verified_at": item.last_verified_at.isoformat(),
            }
            for item in evidence_items
        ],
    }


@router.get("/investigations", response_model=List[InvestigationOut])
def list_investigations(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "manager")),
):
    """List all investigation cases."""
    return db.query(Investigation).order_by(Investigation.id.asc()).all()


@router.get("/investigations/{investigation_id}/report-data")
def get_investigation_report_data(
    investigation_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "manager")),
):
    """Return compiled summary, flagged timeline, evidence hashes, and NFR-02 metrics for preview."""
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")
    return _assemble_report_data(db, inv)


@router.get("/investigations/{investigation_id}/export-pdf")
def export_investigation_pdf(
    investigation_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "manager")),
):
    """Generate and download a PDF Investigation Report (FR-07, UC-04)."""
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")

    report_data = _assemble_report_data(db, inv)
    pdf_bytes = build_investigation_pdf(report_data)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="CyberGuard_Case_{inv.id}_Report.pdf"'
        },
    )


@router.post("/ai/chat", response_model=AIChatResponse)
def ai_investigation_chat(
    payload: AIChatRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "manager")),
):
    """Evidence-grounded mock Gemini RAG investigation assistant (FR-08)."""
    result = answer_forensic_query(db, payload.question, payload.investigation_id)
    return AIChatResponse(**result)
