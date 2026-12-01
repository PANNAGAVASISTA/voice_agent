"""Log parsing, validation, rule-based brute-force detection, and mock Isolation Forest scoring."""

import csv
import io
import re
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from ..config import ANOMALY_THRESHOLD

REQUIRED_COLUMNS = {"timestamp", "source_ip", "username", "event_type", "status"}

SUSPICIOUS_EVENT_WEIGHTS: Dict[str, Tuple[float, str]] = {
    "PRIVILEGE_ESCALATION": (0.91, "Mock Isolation Forest: Anomalous privilege escalation pattern"),
    "CONFIDENTIAL_FILE_EXPORT": (0.88, "Mock Isolation Forest: Unusual bulk confidential file transfer"),
    "DATA_EXFILTRATION": (0.93, "Mock Isolation Forest: High-volume outbound data transfer anomaly"),
    "UNAUTHORIZED_ACCESS": (0.85, "Mock Isolation Forest: Unauthorized resource access attempt"),
    "LATERAL_MOVEMENT": (0.83, "Mock Isolation Forest: Cross-host lateral movement signature"),
    "PORT_SCAN": (0.79, "Mock Isolation Forest: Sequential network port probing detected"),
    "PATIENT_RECORD_ACCESS": (0.76, "Mock Isolation Forest: Off-baseline sensitive record access"),
}


def validate_and_parse_csv(raw_bytes: bytes) -> List[Dict[str, str]]:
    """Validate CSV headers and parse normalized event rows.

    Raises ValueError with an actionable message if file encoding, format,
    or required columns are invalid (FR-02, UC-01).
    """
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Uploaded file must be UTF-8 encoded CSV or structured log text.") from exc

    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise ValueError("Uploaded file is empty or contains no log records.")

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    if not reader.fieldnames:
        raise ValueError("Missing CSV header row. Required columns: timestamp, source_ip, username, event_type, status.")

    normalized_map = {col.strip().lower(): col for col in reader.fieldnames if col}
    missing = sorted(REQUIRED_COLUMNS - set(normalized_map.keys()))
    if missing:
        raise ValueError(
            f"Missing required column(s): {', '.join(missing)}. "
            "Required columns: timestamp, source_ip, username, event_type, status."
        )

    rows: List[Dict[str, str]] = []
    for idx, raw_row in enumerate(reader, start=2):
        def get_col(name: str, default: str = "") -> str:
            orig = normalized_map.get(name)
            return (raw_row.get(orig) or default).strip() if orig else default

        timestamp = get_col("timestamp")
        source_ip = get_col("source_ip")
        destination_ip = get_col("destination_ip", "10.0.1.10") or "10.0.1.10"
        username = get_col("username")
        event_type = get_col("event_type").upper().replace(" ", "_")
        status = get_col("status").upper()

        if not timestamp or not source_ip or not username or not event_type:
            raise ValueError(f"Row {idx} has empty required fields.")
        if status not in {"SUCCESS", "FAILED"}:
            status = "FAILED" if "FAIL" in status or "DENY" in status else "SUCCESS"

        rows.append(
            {
                "timestamp": timestamp,
                "source_ip": source_ip,
                "destination_ip": destination_ip,
                "username": username,
                "event_type": event_type,
                "status": status,
            }
        )

    if not rows:
        raise ValueError("No valid log records were found in the uploaded file.")

    return rows


def _extract_hour(timestamp: str) -> Optional[int]:
    match = re.search(r"[T ](\d{2}):\d{2}", timestamp)
    if match:
        return int(match.group(1))
    return None


def analyze_event_batch(rows: List[Dict[str, str]]) -> Tuple[List[Dict], int]:
    """Run rule-based brute-force detection and mock Isolation Forest scoring on parsed events.

    Rule (FR-03): 5 or more FAILED login attempts followed by a SUCCESS for the same
    username or source IP flags the compromise sequence as anomalous.
    Returns (enriched_rows, brute_force_sequence_count).
    """
    sorted_indices = sorted(range(len(rows)), key=lambda i: rows[i]["timestamp"])
    enriched = [dict(row, is_anomalous=False, anomaly_score=0.12, detection_reason="Normal baseline activity") for row in rows]

    # Step 1: Mock Isolation Forest feature scoring per event
    for i in sorted_indices:
        row = enriched[i]
        score = 0.14
        reasons: List[str] = []

        if row["event_type"] in SUSPICIOUS_EVENT_WEIGHTS:
            w_score, w_reason = SUSPICIOUS_EVENT_WEIGHTS[row["event_type"]]
            score = max(score, w_score)
            reasons.append(w_reason)

        hour = _extract_hour(row["timestamp"])
        if hour is not None and (hour < 5 or hour >= 23):
            score = max(score, 0.68 if row["status"] == "SUCCESS" else 0.52)
            if row["status"] == "SUCCESS":
                reasons.append("Mock Isolation Forest: Off-hours access anomaly (23:00-05:00 UTC)")

        if row["source_ip"].startswith(("185.", "45.", "91.", "203.")):
            score = min(0.98, max(score + 0.12, 0.58))
            if score >= ANOMALY_THRESHOLD:
                reasons.append("Mock Isolation Forest: External untrusted IP reputation")

        if row["status"] == "FAILED" and score < 0.35:
            score = 0.31

        row["anomaly_score"] = round(min(score, 0.99), 2)
        if row["anomaly_score"] >= ANOMALY_THRESHOLD:
            row["is_anomalous"] = True
            row["detection_reason"] = "; ".join(reasons) if reasons else "Mock Isolation Forest: Behavioral outlier above 0.65 threshold"

    # Step 2: Rule-based Brute Force check (5+ FAILED logins followed by SUCCESS)
    failed_streaks_by_user: Dict[str, List[int]] = defaultdict(list)
    failed_streaks_by_ip: Dict[str, List[int]] = defaultdict(list)
    brute_force_sequences = 0

    for i in sorted_indices:
        row = enriched[i]
        is_auth_event = "LOGIN" in row["event_type"] or "AUTH" in row["event_type"] or "SSH" in row["event_type"]
        if not is_auth_event:
            continue

        user_key = row["username"]
        ip_key = row["source_ip"]

        if row["status"] == "FAILED":
            failed_streaks_by_user[user_key].append(i)
            failed_streaks_by_ip[ip_key].append(i)
        elif row["status"] == "SUCCESS":
            user_streak = failed_streaks_by_user.get(user_key, [])
            ip_streak = failed_streaks_by_ip.get(ip_key, [])
            matched_streak = user_streak if len(user_streak) >= 5 else (ip_streak if len(ip_streak) >= 5 else [])

            if len(matched_streak) >= 5:
                brute_force_sequences += 1
                streak_len = len(matched_streak)
                row["is_anomalous"] = True
                row["anomaly_score"] = round(max(row["anomaly_score"], 0.95), 2)
                row["detection_reason"] = (
                    f"Rule-Based Alert [FR-03]: Brute-force compromise — {streak_len} consecutive FAILED logins "
                    f"followed by SUCCESS (user={user_key}, ip={ip_key})"
                )
                for offset, failed_idx in enumerate(matched_streak, start=1):
                    f_row = enriched[failed_idx]
                    f_row["is_anomalous"] = True
                    f_row["anomaly_score"] = round(max(f_row["anomaly_score"], min(0.89, 0.72 + offset * 0.02)), 2)
                    f_row["detection_reason"] = (
                        f"Rule-Based Alert [FR-03]: Brute-force attempt #{offset}/{streak_len} preceding successful login"
                    )
            failed_streaks_by_user[user_key] = []
            failed_streaks_by_ip[ip_key] = []

    return enriched, brute_force_sequences


def generate_sample_csv() -> str:
    """Return a sample CSV string demonstrating FR-02 & FR-03 brute-force and anomaly detection."""
    lines = [
        "timestamp,source_ip,destination_ip,username,event_type,status",
        "2026-11-18T08:10:05Z,10.0.2.15,10.0.1.10,arjun.mehta,SSH_LOGIN,SUCCESS",
        "2026-11-18T08:22:14Z,10.0.2.28,10.0.1.12,priya.nair,PORTAL_LOGIN,SUCCESS",
        "2026-11-18T09:01:02Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,FAILED",
        "2026-11-18T09:01:09Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,FAILED",
        "2026-11-18T09:01:17Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,FAILED",
        "2026-11-18T09:01:25Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,FAILED",
        "2026-11-18T09:01:33Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,FAILED",
        "2026-11-18T09:01:41Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,FAILED",
        "2026-11-18T09:01:52Z,185.220.101.44,10.0.1.5,svc_backup,SSH_LOGIN,SUCCESS",
        "2026-11-18T09:03:11Z,185.220.101.44,10.0.1.5,svc_backup,PRIVILEGE_ESCALATION,SUCCESS",
        "2026-11-18T09:04:48Z,10.0.1.5,10.0.1.25,svc_backup,LATERAL_MOVEMENT,SUCCESS",
        "2026-11-18T09:06:19Z,10.0.1.25,203.0.113.77,svc_backup,CONFIDENTIAL_FILE_EXPORT,SUCCESS",
        "2026-11-18T10:15:00Z,10.0.2.40,10.0.1.10,ravi.k,VPN_LOGIN,SUCCESS",
        "2026-11-18T10:45:12Z,10.0.2.40,10.0.1.14,ravi.k,FILE_READ,SUCCESS",
    ]
    return "\n".join(lines) + "\n"
