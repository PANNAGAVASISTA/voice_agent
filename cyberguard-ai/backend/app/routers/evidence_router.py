"""Digital Evidence Vault endpoints for SHA-256 preservation, verification, and tamper demo (FR-05, FR-06, UC-03)."""

from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from ..auth import require_roles
from ..database import get_db
from ..models import EvidenceVault, User
from ..schemas import EvidenceOut, EvidenceVerifyResponse
from ..services.forensics import (
    restore_evidence_file,
    simulate_tamper_evidence,
    store_evidence_bytes,
    verify_evidence_integrity,
)

router = APIRouter(prefix="/api/evidence", tags=["Evidence Vault"])


def _to_evidence_out(ev: EvidenceVault) -> EvidenceOut:
    return EvidenceOut(
        id=ev.id,
        evidence_code=ev.evidence_code,
        filename=ev.filename,
        file_size=ev.file_size,
        sha256_hash=ev.sha256_hash,
        collected_by=ev.collected_by,
        collector_username=ev.collector.username if ev.collector else None,
        collected_at=ev.collected_at,
        integrity_status=ev.integrity_status,
        last_verified_at=ev.last_verified_at,
    )


@router.get("", response_model=List[EvidenceOut])
def list_evidence(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "investigator")),
):
    """List all preserved digital evidence records."""
    items = db.query(EvidenceVault).order_by(EvidenceVault.id.asc()).all()
    return [_to_evidence_out(item) for item in items]


@router.post("/upload", response_model=EvidenceOut, status_code=status.HTTP_201_CREATED)
async def preserve_new_evidence(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "investigator")),
):
    """Store a digital evidence artifact on disk and record its SHA-256 hash (FR-05)."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot preserve an empty evidence file.")

    next_num = db.query(EvidenceVault).count() + 1
    code = f"EVD-2026-{next_num:03d}"
    while db.query(EvidenceVault).filter(EvidenceVault.evidence_code == code).first():
        next_num += 1
        code = f"EVD-2026-{next_num:03d}"

    filename = file.filename or f"evidence_{next_num}.bin"
    sha_hash = store_evidence_bytes(code, filename, content)
    now = datetime.now(timezone.utc)

    record = EvidenceVault(
        evidence_code=code,
        filename=filename,
        file_size=len(content),
        sha256_hash=sha_hash,
        collected_by=current_user.id,
        collected_at=now,
        integrity_status="VERIFIED",
        last_verified_at=now,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return _to_evidence_out(record)


@router.post("/{evidence_id}/verify", response_model=EvidenceVerifyResponse)
def verify_evidence(
    evidence_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "investigator")),
):
    """Recalculate SHA-256 on disk via hashlib and verify against stored digest (FR-06, UC-03)."""
    evidence = db.query(EvidenceVault).filter(EvidenceVault.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence item not found.")

    try:
        result = verify_evidence_integrity(db, evidence)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return EvidenceVerifyResponse(
        evidence=_to_evidence_out(result["evidence"]),
        expected_hash=result["expected_hash"],
        computed_hash=result["computed_hash"],
        matched=result["matched"],
        verdict=result["verdict"],
    )


@router.post("/{evidence_id}/tamper", response_model=EvidenceVerifyResponse)
def simulate_tamper(
    evidence_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "investigator")),
):
    """Alter 1 byte of the stored evidence file to demonstrate live SHA-256 mismatch detection."""
    evidence = db.query(EvidenceVault).filter(EvidenceVault.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence item not found.")

    try:
        result = simulate_tamper_evidence(db, evidence)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return EvidenceVerifyResponse(
        evidence=_to_evidence_out(result["evidence"]),
        expected_hash=result["expected_hash"],
        computed_hash=result["computed_hash"],
        matched=result["matched"],
        verdict=result["verdict"],
    )


@router.post("/{evidence_id}/restore", response_model=EvidenceVerifyResponse)
def restore_evidence(
    evidence_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "investigator")),
):
    """Restore original preserved evidence bytes after a tamper demonstration."""
    evidence = db.query(EvidenceVault).filter(EvidenceVault.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence item not found.")

    try:
        result = restore_evidence_file(db, evidence)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return EvidenceVerifyResponse(
        evidence=_to_evidence_out(result["evidence"]),
        expected_hash=result["expected_hash"],
        computed_hash=result["computed_hash"],
        matched=result["matched"],
        verdict=result["verdict"],
    )
