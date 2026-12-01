"""Log Ingestion endpoints for CSV/Log upload, validation, and sample CSV export (FR-02, UC-01)."""

from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from ..auth import require_roles
from ..database import get_db
from ..models import LogFile, SecurityEvent, User
from ..schemas import LogFileOut, LogUploadResponse
from ..services.analyzer import analyze_event_batch, generate_sample_csv, validate_and_parse_csv

router = APIRouter(prefix="/api/logs", tags=["Log Ingestion"])


@router.get("/files", response_model=List[LogFileOut])
def list_log_files(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "analyst")),
):
    """List all uploaded log files with uploader usernames."""
    files = db.query(LogFile).order_by(LogFile.id.desc()).all()
    return [
        LogFileOut(
            id=lf.id,
            filename=lf.filename,
            source_type=lf.source_type,
            uploaded_by=lf.uploaded_by,
            uploader_username=lf.uploader.username if lf.uploader else None,
            uploaded_at=lf.uploaded_at,
            record_count=lf.record_count,
            status=lf.status,
        )
        for lf in files
    ]


@router.post("/upload", response_model=LogUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_log_file(
    file: UploadFile = File(...),
    source_type: str = Form("User"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "analyst")),
):
    """Validate, parse, analyze, and store an uploaded CSV/Log file in SQLite."""
    filename = file.filename or "uploaded_log.csv"
    if not filename.lower().endswith((".csv", ".log", ".txt")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Please upload a .csv, .log, or .txt file.",
        )

    if source_type not in {"System", "Network", "User"}:
        source_type = "User"

    raw_bytes = await file.read()
    try:
        parsed_rows = validate_and_parse_csv(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    enriched_rows, brute_force_count = analyze_event_batch(parsed_rows)
    anomaly_count = sum(1 for r in enriched_rows if r["is_anomalous"])

    log_file = LogFile(
        filename=filename,
        source_type=source_type,
        uploaded_by=current_user.id,
        uploaded_at=datetime.now(timezone.utc),
        record_count=len(enriched_rows),
        status="ANALYZED",
    )
    db.add(log_file)
    db.flush()

    for row in enriched_rows:
        db.add(SecurityEvent(log_file_id=log_file.id, **row))

    db.commit()
    db.refresh(log_file)

    return LogUploadResponse(
        log_file=LogFileOut(
            id=log_file.id,
            filename=log_file.filename,
            source_type=log_file.source_type,
            uploaded_by=log_file.uploaded_by,
            uploader_username=current_user.username,
            uploaded_at=log_file.uploaded_at,
            record_count=log_file.record_count,
            status=log_file.status,
        ),
        records_stored=len(enriched_rows),
        anomalies_detected=anomaly_count,
        brute_force_sequences=brute_force_count,
        message=f"Stored {len(enriched_rows)} log records; detected {anomaly_count} anomalous event(s).",
    )


@router.get("/sample-csv")
def download_sample_csv(
    _: User = Depends(require_roles("admin", "analyst")),
):
    """Download a realistic sample security log CSV for testing FR-02 & FR-03."""
    csv_text = generate_sample_csv()
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sample_security_logs.csv"'},
    )
