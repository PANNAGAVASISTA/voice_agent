"""Digital evidence preservation, SHA-256 verification, and tamper simulation (FR-05, FR-06, UC-03)."""

from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Dict
from sqlalchemy.orm import Session

from ..config import EVIDENCE_DIR, EVIDENCE_ORIGINALS_DIR
from ..models import EvidenceVault


def compute_sha256_bytes(content: bytes) -> str:
    """Compute a 64-character lowercase SHA-256 hex digest from raw bytes."""
    return hashlib.sha256(content).hexdigest()


def compute_sha256_file(file_path: Path) -> str:
    """Stream a file from disk and return its 64-character SHA-256 hex digest."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_disk_name(evidence: EvidenceVault) -> str:
    clean_name = Path(evidence.filename).name.replace(" ", "_")
    return f"{evidence.evidence_code}_{clean_name}"


def get_evidence_path(evidence: EvidenceVault) -> Path:
    return EVIDENCE_DIR / _safe_disk_name(evidence)


def get_original_path(evidence: EvidenceVault) -> Path:
    return EVIDENCE_ORIGINALS_DIR / _safe_disk_name(evidence)


def store_evidence_bytes(evidence_code: str, filename: str, content: bytes) -> str:
    """Write evidence bytes to disk and backup original copy; return SHA-256 hash."""
    clean_name = Path(filename).name.replace(" ", "_")
    disk_name = f"{evidence_code}_{clean_name}"
    active_path = EVIDENCE_DIR / disk_name
    backup_path = EVIDENCE_ORIGINALS_DIR / disk_name
    active_path.write_bytes(content)
    backup_path.write_bytes(content)
    return compute_sha256_bytes(content)


def verify_evidence_integrity(db: Session, evidence: EvidenceVault) -> Dict:
    """Recalculate SHA-256 on disk and compare with the stored reference hash."""
    file_path = get_evidence_path(evidence)
    if not file_path.exists():
        raise FileNotFoundError(f"Evidence file missing on disk: {evidence.filename}")

    computed_hash = compute_sha256_file(file_path)
    matched = computed_hash == evidence.sha256_hash

    evidence.integrity_status = "VERIFIED" if matched else "TAMPERED"
    evidence.last_verified_at = datetime.now(timezone.utc)
    db.add(evidence)
    db.commit()
    db.refresh(evidence)

    verdict = "Match: Integrity Confirmed" if matched else "Mismatch: Evidence May Be Altered"
    return {
        "evidence": evidence,
        "expected_hash": evidence.sha256_hash,
        "computed_hash": computed_hash,
        "matched": matched,
        "verdict": verdict,
    }


def simulate_tamper_evidence(db: Session, evidence: EvidenceVault) -> Dict:
    """Alter one byte in the stored evidence file on disk to demonstrate FR-06 detection."""
    file_path = get_evidence_path(evidence)
    backup_path = get_original_path(evidence)
    if not file_path.exists():
        raise FileNotFoundError(f"Evidence file missing on disk: {evidence.filename}")

    if not backup_path.exists():
        backup_path.write_bytes(file_path.read_bytes())

    data = bytearray(file_path.read_bytes())
    if not data:
        data.extend(b"\x01")
    else:
        data[-1] = (data[-1] ^ 0x01)
    file_path.write_bytes(bytes(data))

    return verify_evidence_integrity(db, evidence)


def restore_evidence_file(db: Session, evidence: EvidenceVault) -> Dict:
    """Restore the uncorrupted original evidence bytes from backup and re-verify."""
    file_path = get_evidence_path(evidence)
    backup_path = get_original_path(evidence)
    if not backup_path.exists():
        raise FileNotFoundError(f"No original backup exists for {evidence.evidence_code}")

    file_path.write_bytes(backup_path.read_bytes())
    return verify_evidence_integrity(db, evidence)
