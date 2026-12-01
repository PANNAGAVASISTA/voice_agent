"""Mock evidence-grounded Gemini RAG Investigation Assistant (FR-08)."""

from typing import Dict, List, Optional
from sqlalchemy.orm import Session

from ..models import EvidenceVault, Investigation, LogFile, SecurityEvent


def answer_forensic_query(db: Session, question: str, investigation_id: Optional[int] = None) -> Dict:
    """Generate a context-aware forensic response citing stored SQLite logs and SHA-256 hashes."""
    q = question.lower().strip()

    investigation = None
    if investigation_id is not None:
        investigation = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not investigation:
        investigation = db.query(Investigation).order_by(Investigation.id.asc()).first()

    anomalous_events: List[SecurityEvent] = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.is_anomalous.is_(True))
        .order_by(SecurityEvent.timestamp.asc())
        .all()
    )
    total_events = db.query(SecurityEvent).count()
    log_files = db.query(LogFile).all()
    evidences = db.query(EvidenceVault).order_by(EvidenceVault.id.asc()).all()

    citations = []
    for ev in anomalous_events[:4]:
        citations.append(
            {
                "type": "log_event",
                "ref": f"LOG-EVT-{ev.id:04d}",
                "detail": f"{ev.timestamp} | {ev.username}@{ev.source_ip} -> {ev.event_type} ({ev.status}, score={ev.anomaly_score:.2f})",
            }
        )
    for item in evidences[:2]:
        citations.append(
            {
                "type": "evidence",
                "ref": item.evidence_code,
                "detail": f"{item.filename} | SHA-256: {item.sha256_hash} | Status: {item.integrity_status}",
            }
        )

    top_evt = anomalous_events[0] if anomalous_events else None
    comp_evt = next((e for e in anomalous_events if "Brute-force compromise" in e.detection_reason), top_evt)
    primary_ev = evidences[0] if evidences else None
    tampered_items = [e for e in evidences if e.integrity_status == "TAMPERED"]

    if any(k in q for k in ("hash", "sha", "evidence", "tamper", "integrity", "vault")):
        ev_lines = "\n".join(
            f"- **{e.evidence_code}** (`{e.filename}`): `{e.sha256_hash}` — Integrity: **{e.integrity_status}**"
            for e in evidences
        )
        tamper_note = (
            f"\n\nAlert: {len(tampered_items)} item(s) currently show **TAMPERED** status "
            f"({', '.join(t.evidence_code for t in tampered_items)}). Do not rely on altered artifacts until restored."
            if tampered_items
            else "\n\nAll preserved evidence artifacts currently match their original SHA-256 cryptographic digests."
        )
        answer = (
            f"### Forensic Evidence Chain Summary\n"
            f"There are **{len(evidences)} preserved evidence item(s)** recorded in `evidence_vault`:\n\n"
            f"{ev_lines}{tamper_note}"
        )
    elif any(k in q for k in ("recommend", "mitigat", "remediat", "action", "next step", "fix")):
        recs = investigation.recommendations if investigation else (
            "1. Block offending external source IPs at perimeter firewall.\n"
            "2. Enforce MFA and account lockout after 5 failed authentication attempts.\n"
            "3. Rotate compromised service credentials and audit privileged file exports."
        )
        answer = (
            f"### Recommended Incident Response Actions\n"
            f"Based on **{investigation.title if investigation else 'Active Investigation'}** "
            f"and {len(anomalous_events)} flagged event(s) across {len(log_files)} ingested log file(s):\n\n"
            f"{recs}\n\n"
            + (
                f"**Supporting Evidence Reference:** `{primary_ev.evidence_code}` (`{primary_ev.filename}`, SHA-256 `{primary_ev.sha256_hash[:24]}...`)."
                if primary_ev
                else ""
            )
        )
    elif any(k in q for k in ("timeline", "sequence", "attack", "what happened", "summary", "brute", "ip", "user")):
        timeline_bullets = "\n".join(
            f"- **{e.timestamp}** — `LOG-EVT-{e.id:04d}`: `{e.username}` from `{e.source_ip}` -> `{e.destination_ip}` "
            f"(`{e.event_type}`, **{e.status}**, score `{e.anomaly_score:.2f}`): {e.detection_reason}"
            for e in anomalous_events[:6]
        )
        answer = (
            f"### Correlated Attack Reconstruction\n"
            f"Out of **{total_events} parsed events**, **{len(anomalous_events)} events** were flagged as anomalous.\n\n"
            + (
                f"Key compromise event: **`LOG-EVT-{comp_evt.id:04d}`** (`{comp_evt.username}` via `{comp_evt.source_ip}` at `{comp_evt.timestamp}`).\n\n"
                if comp_evt
                else ""
            )
            + f"**Chronological Anomaly Chain:**\n{timeline_bullets}\n\n"
            + (
                f"**Anchored Digital Evidence:** `{primary_ev.evidence_code}` (`{primary_ev.filename}`, SHA-256 `{primary_ev.sha256_hash}`)."
                if primary_ev
                else ""
            )
        )
    else:
        answer = (
            f"### CyberGuard AI Evidence-Grounded Briefing\n"
            f"- **Active Case:** {investigation.title if investigation else 'N/A'} (Severity: **{investigation.severity if investigation else 'HIGH'}**)\n"
            f"- **Ingested Telemetry:** {total_events} total events across {len(log_files)} log file(s); **{len(anomalous_events)} anomalies** flagged.\n"
            + (
                f"- **Primary Indicator:** `LOG-EVT-{comp_evt.id:04d}` — `{comp_evt.username}` @ `{comp_evt.source_ip}` "
                f"({comp_evt.event_type}, score `{comp_evt.anomaly_score:.2f}`).\n"
                if comp_evt
                else ""
            )
            + (
                f"- **Verified Evidence:** `{primary_ev.evidence_code}` (`{primary_ev.filename}`) with SHA-256 `{primary_ev.sha256_hash}` ({primary_ev.integrity_status}).\n\n"
                if primary_ev
                else "\n"
            )
            + "Ask about the **attack timeline**, **SHA-256 evidence integrity**, or **remediation recommendations** for deeper details."
        )

    return {
        "answer": answer,
        "citations": citations,
        "model_mode": "Mock Gemini RAG (Evidence-Grounded Phase 1-3)",
    }
