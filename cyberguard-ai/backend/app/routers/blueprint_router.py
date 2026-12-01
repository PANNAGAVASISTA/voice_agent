"""System Blueprint metadata endpoint for faculty architecture & schema review."""

from fastapi import APIRouter, Depends

from ..auth import get_current_user
from ..models import User

router = APIRouter(prefix="/api/blueprint", tags=["System Blueprint"])


@router.get("")
def get_system_blueprint(_: User = Depends(get_current_user)):
    """Return architecture pipeline, SQLite ER schema, REST endpoints, and RBAC matrix."""
    return {
        "project": {
            "name": "CyberGuard AI",
            "subtitle": "An Evidence-Driven Autonomous Cybersecurity Investigation and Digital Forensics Framework",
            "course": "Mini-Project Work — BAI586 (Dept. of AIML, JNNCE)",
            "phase": "Week 1–3 Foundational MVP (Architecture, Schema, RBAC & Core Interactive UI)",
        },
        "architecture_layers": [
            {
                "layer": "1. Presentation Layer",
                "component": "React + Vite + Tailwind CSS SOC UI",
                "details": "Dark-mode SOC dashboard, RBAC route guards, drag-drop log upload, incident timeline, SHA-256 vault, AI assistant & PDF preview.",
            },
            {
                "layer": "2. API & Auth Gateway",
                "component": "FastAPI + PyJWT + Bcrypt RBAC",
                "details": "Stateless Bearer JWT auth enforcing 4 roles (admin, analyst, investigator, manager) across REST endpoints.",
            },
            {
                "layer": "3. Core Ingestion & Forensics",
                "component": "Log Module + Evidence Vault (hashlib SHA-256)",
                "details": "Strict CSV column validation, normalization, disk artifact preservation, and live 64-char SHA-256 integrity checks.",
            },
            {
                "layer": "4. Analysis Pipeline (Week 1–3 Mocked ML)",
                "component": "Rule Engine + Mock Isolation Forest + NetworkX Correlation",
                "details": "Detects 5+ consecutive FAILED logins -> SUCCESS, assigns behavioral anomaly scores, and links events by User/IP.",
            },
            {
                "layer": "5. Intelligence & Reporting",
                "component": "Mock Gemini RAG + Pure-Python PDF Builder",
                "details": "Answers forensic queries citing live SQLite log IDs & SHA-256 hashes, and compiles downloadable PDF reports.",
            },
        ],
        "schema_tables": [
            {
                "name": "users",
                "columns": ["id (PK)", "username (UNIQUE)", "email (UNIQUE)", "password_hash", "role"],
                "relations": "1:N -> log_files.uploaded_by, 1:N -> evidence_vault.collected_by",
            },
            {
                "name": "log_files",
                "columns": ["id (PK)", "filename", "source_type", "uploaded_by (FK)", "uploaded_at", "record_count", "status"],
                "relations": "1:N -> security_events.log_file_id",
            },
            {
                "name": "security_events",
                "columns": [
                    "id (PK)", "log_file_id (FK)", "timestamp", "source_ip", "destination_ip",
                    "username", "event_type", "status", "is_anomalous", "anomaly_score", "detection_reason",
                ],
                "relations": "N:1 -> log_files.id",
            },
            {
                "name": "evidence_vault",
                "columns": [
                    "id (PK)", "evidence_code (UNIQUE)", "filename", "file_size", "sha256_hash",
                    "collected_by (FK)", "collected_at", "integrity_status", "last_verified_at",
                ],
                "relations": "N:1 -> users.id",
            },
            {
                "name": "investigations",
                "columns": ["id (PK)", "title", "severity", "status", "summary", "recommendations", "created_at"],
                "relations": "Linked logically to flagged security_events & evidence_vault",
            },
        ],
        "endpoints": [
            {"method": "POST", "path": "/api/auth/login", "roles": "Public", "purpose": "Authenticate user & issue JWT (FR-01)"},
            {"method": "GET", "path": "/api/auth/me", "roles": "Authenticated", "purpose": "Fetch current user profile"},
            {"method": "GET", "path": "/api/users", "roles": "admin", "purpose": "List all users & roles"},
            {"method": "POST", "path": "/api/users", "roles": "admin", "purpose": "Create new user account"},
            {"method": "PATCH", "path": "/api/users/{id}/role", "roles": "admin", "purpose": "Update user RBAC role"},
            {"method": "GET", "path": "/api/dashboard/overview", "roles": "Authenticated", "purpose": "SOC KPIs, severity chart & recent alerts"},
            {"method": "GET", "path": "/api/logs/files", "roles": "admin, analyst", "purpose": "List ingested log files"},
            {"method": "POST", "path": "/api/logs/upload", "roles": "admin, analyst", "purpose": "Validate CSV & store parsed events (FR-02)"},
            {"method": "GET", "path": "/api/logs/sample-csv", "roles": "admin, analyst", "purpose": "Download sample security log CSV"},
            {"method": "GET", "path": "/api/threats/events", "roles": "admin, analyst, investigator", "purpose": "Filterable security events & anomaly scores (FR-03)"},
            {"method": "POST", "path": "/api/threats/analyze/{log_file_id}", "roles": "admin, analyst", "purpose": "Run rules & Isolation Forest scoring (UC-02)"},
            {"method": "GET", "path": "/api/threats/timeline", "roles": "admin, analyst, investigator", "purpose": "Correlated chronological timeline by User/IP (FR-04)"},
            {"method": "GET", "path": "/api/evidence", "roles": "admin, investigator", "purpose": "List preserved SHA-256 evidence (FR-05)"},
            {"method": "POST", "path": "/api/evidence/upload", "roles": "admin, investigator", "purpose": "Preserve file & generate SHA-256 digest (FR-05)"},
            {"method": "POST", "path": "/api/evidence/{id}/verify", "roles": "admin, investigator", "purpose": "Recalculate SHA-256 & verify integrity (FR-06)"},
            {"method": "POST", "path": "/api/evidence/{id}/tamper", "roles": "admin, investigator", "purpose": "Simulate 1-byte tamper for live demo (UC-03)"},
            {"method": "POST", "path": "/api/evidence/{id}/restore", "roles": "admin, investigator", "purpose": "Restore original uncorrupted evidence bytes"},
            {"method": "GET", "path": "/api/investigations", "roles": "admin, manager", "purpose": "List investigation cases"},
            {"method": "GET", "path": "/api/investigations/{id}/report-data", "roles": "admin, manager", "purpose": "Compile report preview & NFR-02 metrics"},
            {"method": "GET", "path": "/api/investigations/{id}/export-pdf", "roles": "admin, manager", "purpose": "Export Investigation Report PDF (FR-07)"},
            {"method": "POST", "path": "/api/ai/chat", "roles": "admin, manager", "purpose": "Mock Gemini RAG assistant citing stored evidence (FR-08)"},
            {"method": "GET", "path": "/api/blueprint", "roles": "Authenticated", "purpose": "Architecture, SQLite schema & API reference"},
        ],
    }
