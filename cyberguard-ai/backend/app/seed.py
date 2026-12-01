"""Auto-seeding for SQLite tables and sample forensic evidence files on startup."""

from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from .auth import hash_password
from .models import EvidenceVault, Investigation, LogFile, SecurityEvent, User
from .services.analyzer import analyze_event_batch
from .services.forensics import store_evidence_bytes


def seed_database(db: Session) -> None:
    """Populate initial demo accounts, logs, events, evidence files, and investigations if empty."""
    if db.query(User).count() > 0:
        return

    now = datetime.now(timezone.utc)

    # 1. Seed 4 RBAC Demo Users
    users = [
        User(
            username="admin",
            email="admin@cyberguard.local",
            password_hash=hash_password("admin123"),
            role="admin",
        ),
        User(
            username="analyst",
            email="analyst@cyberguard.local",
            password_hash=hash_password("analyst123"),
            role="analyst",
        ),
        User(
            username="investigator",
            email="investigator@cyberguard.local",
            password_hash=hash_password("investigator123"),
            role="investigator",
        ),
        User(
            username="manager",
            email="manager@cyberguard.local",
            password_hash=hash_password("manager123"),
            role="manager",
        ),
    ]
    db.add_all(users)
    db.flush()

    admin_user, analyst_user, inv_user, _ = users

    # 2. Seed Log Files
    log_auth = LogFile(
        filename="auth_corp_nov18.csv",
        source_type="User",
        uploaded_by=analyst_user.id,
        uploaded_at=now - timedelta(hours=6),
        record_count=12,
        status="ANALYZED",
    )
    log_net = LogFile(
        filename="firewall_edge_nov18.csv",
        source_type="Network",
        uploaded_by=admin_user.id,
        uploaded_at=now - timedelta(hours=4),
        record_count=6,
        status="ANALYZED",
    )
    log_sys = LogFile(
        filename="ehr_audit_nov19.csv",
        source_type="System",
        uploaded_by=analyst_user.id,
        uploaded_at=now - timedelta(hours=2),
        record_count=6,
        status="ANALYZED",
    )
    db.add_all([log_auth, log_net, log_sys])
    db.flush()

    # 3. Seed Security Events (run through real analyzer so rules & scores are consistent)
    auth_raw = [
        {"timestamp": "2026-11-18T09:05:10Z", "source_ip": "10.0.2.14", "destination_ip": "10.0.1.10", "username": "priya.nair", "event_type": "PORTAL_LOGIN", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T09:12:44Z", "source_ip": "10.0.2.21", "destination_ip": "10.0.1.10", "username": "ravi.sharma", "event_type": "VPN_LOGIN", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T09:40:01Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T09:40:09Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T09:40:18Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T09:40:26Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T09:40:34Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T09:40:42Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T09:40:55Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "SSH_LOGIN", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T09:42:15Z", "source_ip": "185.220.101.44", "destination_ip": "10.0.1.5", "username": "fin_admin", "event_type": "PRIVILEGE_ESCALATION", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T09:45:02Z", "source_ip": "10.0.1.5", "destination_ip": "10.0.1.25", "username": "fin_admin", "event_type": "LATERAL_MOVEMENT", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T09:48:30Z", "source_ip": "10.0.1.25", "destination_ip": "203.0.113.77", "username": "fin_admin", "event_type": "CONFIDENTIAL_FILE_EXPORT", "status": "SUCCESS"},
    ]

    net_raw = [
        {"timestamp": "2026-11-18T11:02:11Z", "source_ip": "45.142.212.61", "destination_ip": "10.0.1.8", "username": "unknown", "event_type": "PORT_SCAN", "status": "FAILED"},
        {"timestamp": "2026-11-18T11:04:45Z", "source_ip": "45.142.212.61", "destination_ip": "10.0.1.8", "username": "unknown", "event_type": "UNAUTHORIZED_ACCESS", "status": "FAILED"},
        {"timestamp": "2026-11-18T11:15:00Z", "source_ip": "10.0.3.12", "destination_ip": "10.0.1.10", "username": "kiran.rao", "event_type": "HTTPS_SESSION", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T11:20:10Z", "source_ip": "10.0.3.18", "destination_ip": "10.0.1.14", "username": "meera.joshi", "event_type": "FILE_READ", "status": "SUCCESS"},
        {"timestamp": "2026-11-18T11:31:22Z", "source_ip": "10.0.3.22", "destination_ip": "10.0.1.10", "username": "deepak.v", "event_type": "PORTAL_LOGIN", "status": "FAILED"},
        {"timestamp": "2026-11-18T11:32:04Z", "source_ip": "10.0.3.22", "destination_ip": "10.0.1.10", "username": "deepak.v", "event_type": "PORTAL_LOGIN", "status": "SUCCESS"},
    ]

    sys_raw = [
        {"timestamp": "2026-11-19T02:14:09Z", "source_ip": "10.0.4.55", "destination_ip": "10.0.1.30", "username": "dr_sanjay", "event_type": "PATIENT_RECORD_ACCESS", "status": "SUCCESS"},
        {"timestamp": "2026-11-19T02:16:33Z", "source_ip": "10.0.4.55", "destination_ip": "10.0.1.30", "username": "dr_sanjay", "event_type": "CONFIDENTIAL_FILE_EXPORT", "status": "SUCCESS"},
        {"timestamp": "2026-11-19T08:45:10Z", "source_ip": "10.0.4.12", "destination_ip": "10.0.1.30", "username": "nurse_anita", "event_type": "RECORD_VIEW", "status": "SUCCESS"},
        {"timestamp": "2026-11-19T09:10:02Z", "source_ip": "10.0.4.19", "destination_ip": "10.0.1.30", "username": "lab_tech", "event_type": "RECORD_VIEW", "status": "SUCCESS"},
        {"timestamp": "2026-11-19T09:30:44Z", "source_ip": "10.0.4.31", "destination_ip": "10.0.1.12", "username": "billing_01", "event_type": "PORTAL_LOGIN", "status": "SUCCESS"},
        {"timestamp": "2026-11-19T09:50:19Z", "source_ip": "10.0.4.40", "destination_ip": "10.0.1.12", "username": "hr_portal", "event_type": "FILE_READ", "status": "SUCCESS"},
    ]

    for lf, batch in [(log_auth, auth_raw), (log_net, net_raw), (log_sys, sys_raw)]:
        analyzed, _ = analyze_event_batch(batch)
        for row in analyzed:
            db.add(SecurityEvent(log_file_id=lf.id, **row))

    # 4. Seed Real Preserved Digital Evidence Files on Disk with SHA-256
    evidence_specs = [
        (
            "EVD-2026-001",
            "ssh_bruteforce_capture.log",
            b"CYBERGUARD_EVIDENCE_BUNDLE=EVD-2026-001\n"
            b"INCIDENT=FIN_ADMIN_SSH_COMPROMISE\n"
            b"SOURCE_IP=185.220.101.44\n"
            b"TARGET_HOST=10.0.1.5\n"
            b"SEQUENCE=6_FAILED_ATTEMPTS_THEN_SUCCESS_AT_2026-11-18T09:40:55Z\n"
            b"CHAIN_OF_CUSTODY=SEALED_BY_INVESTIGATOR\n",
            now - timedelta(hours=5),
        ),
        (
            "EVD-2026-002",
            "exfil_packet_metadata.json",
            b'{\n  "evidence_code": "EVD-2026-002",\n  "actor": "fin_admin",\n'
            b'  "source": "10.0.1.25",\n  "destination": "203.0.113.77",\n'
            b'  "artifact": "Q4_payroll_ledger.tar.gz",\n  "bytes_transferred": 48291840\n}\n',
            now - timedelta(hours=4),
        ),
        (
            "EVD-2026-003",
            "ehr_offhours_audit_snapshot.csv",
            b"timestamp,actor,ip,resource,action,status\n"
            b"2026-11-19T02:14:09Z,dr_sanjay,10.0.4.55,EHR-DB-30,PATIENT_RECORD_ACCESS,SUCCESS\n"
            b"2026-11-19T02:16:33Z,dr_sanjay,10.0.4.55,EHR-DB-30,CONFIDENTIAL_FILE_EXPORT,SUCCESS\n",
            now - timedelta(hours=2),
        ),
    ]

    for code, fname, content, ts in evidence_specs:
        sha = store_evidence_bytes(code, fname, content)
        db.add(
            EvidenceVault(
                evidence_code=code,
                filename=fname,
                file_size=len(content),
                sha256_hash=sha,
                collected_by=inv_user.id,
                collected_at=ts,
                integrity_status="VERIFIED",
                last_verified_at=ts,
            )
        )

    # 5. Seed Investigations
    investigations = [
        Investigation(
            title="SSH Brute-Force Compromise & Confidential Ledger Exfiltration (fin_admin)",
            severity="CRITICAL",
            status="OPEN",
            summary=(
                "External host 185.220.101.44 executed 6 consecutive failed SSH login attempts against account "
                "'fin_admin' on 10.0.1.5 before succeeding at 09:40:55Z. Within 8 minutes, the session escalated "
                "privileges, moved laterally to 10.0.1.25, and exported confidential files to external IP 203.0.113.77."
            ),
            recommendations=(
                "1. Immediately revoke active sessions and rotate credentials for 'fin_admin'.\n"
                "2. Block 185.220.101.44 and 203.0.113.77 at the perimeter firewall.\n"
                "3. Enforce SSH key-only authentication and account lockout after 5 consecutive failed logins.\n"
                "4. Preserve EVD-2026-001 and EVD-2026-002 in read-only forensic storage."
            ),
            created_at=now - timedelta(hours=3),
        ),
        Investigation(
            title="Off-Hours Healthcare EHR Bulk Export Anomaly (dr_sanjay)",
            severity="HIGH",
            status="IN_REVIEW",
            summary=(
                "Account 'dr_sanjay' from internal workstation 10.0.4.55 accessed sensitive patient records and "
                "triggered a confidential file export at 02:14 UTC, outside normal clinical shift windows."
            ),
            recommendations=(
                "1. Verify authorization with clinical duty roster and on-call supervisor.\n"
                "2. Apply DLP watermarks and time-window conditional access policies on EHR-DB-30.\n"
                "3. Audit integrity of EVD-2026-003 before closing case."
            ),
            created_at=now - timedelta(hours=1, minutes=30),
        ),
        Investigation(
            title="Perimeter Port Scan & Unauthorized Probe (45.142.212.61)",
            severity="MEDIUM",
            status="RESOLVED",
            summary=(
                "Automated perimeter scanner 45.142.212.61 probed edge node 10.0.1.8 via sequential port scans "
                "and an unauthorized access request; both attempts were blocked at the firewall."
            ),
            recommendations=(
                "1. Maintain automated IP blocklist entry for 45.142.212.61.\n"
                "2. Continue scheduled baseline Isolation Forest anomaly scans."
            ),
            created_at=now - timedelta(minutes=45),
        ),
    ]
    db.add_all(investigations)
    db.commit()
