"""End-to-end API tests for CyberGuard AI Week 1-3 MVP (FR-01..FR-08, NFR-01..NFR-03, UC-01..UC-05)."""

import asyncio
import os
from pathlib import Path
import sys
import tempfile

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Point DB to a temporary SQLite file before importing app modules
_TEST_DIR = Path(tempfile.mkdtemp(prefix="cyberguard_test_"))
os.environ["CYBERGUARD_DB_URL"] = f"sqlite:///{(_TEST_DIR / 'test_cyberguard.db').as_posix()}"

import app.config as cfg  # noqa: E402
import app.services.forensics as forensics_svc  # noqa: E402

cfg.EVIDENCE_DIR = _TEST_DIR / "evidence_store"
cfg.EVIDENCE_ORIGINALS_DIR = cfg.EVIDENCE_DIR / ".originals"
cfg.EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
cfg.EVIDENCE_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
forensics_svc.EVIDENCE_DIR = cfg.EVIDENCE_DIR
forensics_svc.EVIDENCE_ORIGINALS_DIR = cfg.EVIDENCE_ORIGINALS_DIR

from app.main import app, lifespan  # noqa: E402


async def _login(client: httpx.AsyncClient, username: str, password: str) -> str:
    res = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_rbac_and_authentication_fr01_nfr03():
    async def run():
        async with lifespan(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                # Unauthenticated access rejected (NFR-03)
                assert (await client.get("/api/dashboard/overview")).status_code == 401
                assert (await client.get("/api/evidence")).status_code == 401

                # Wrong password rejected (FR-01 / UC-05)
                bad = await client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
                assert bad.status_code == 401

                analyst_tok = await _login(client, "analyst", "analyst123")
                investigator_tok = await _login(client, "investigator", "investigator123")
                manager_tok = await _login(client, "manager", "manager123")
                admin_tok = await _login(client, "admin", "admin123")

                # Analyst: allowed logs & threats, forbidden evidence/investigations/users
                assert (await client.get("/api/logs/files", headers={"Authorization": f"Bearer {analyst_tok}"})).status_code == 200
                assert (await client.get("/api/threats/events", headers={"Authorization": f"Bearer {analyst_tok}"})).status_code == 200
                assert (await client.get("/api/evidence", headers={"Authorization": f"Bearer {analyst_tok}"})).status_code == 403
                assert (await client.get("/api/investigations", headers={"Authorization": f"Bearer {analyst_tok}"})).status_code == 403
                assert (await client.get("/api/users", headers={"Authorization": f"Bearer {analyst_tok}"})).status_code == 403

                # Investigator: allowed evidence & timeline, forbidden logs upload & investigations
                assert (await client.get("/api/evidence", headers={"Authorization": f"Bearer {investigator_tok}"})).status_code == 200
                assert (await client.get("/api/threats/timeline", headers={"Authorization": f"Bearer {investigator_tok}"})).status_code == 200
                assert (await client.get("/api/logs/files", headers={"Authorization": f"Bearer {investigator_tok}"})).status_code == 403
                assert (await client.get("/api/investigations", headers={"Authorization": f"Bearer {investigator_tok}"})).status_code == 403

                # Manager: allowed investigations & AI chat, forbidden evidence & logs
                assert (await client.get("/api/investigations", headers={"Authorization": f"Bearer {manager_tok}"})).status_code == 200
                assert (await client.get("/api/evidence", headers={"Authorization": f"Bearer {manager_tok}"})).status_code == 403
                assert (await client.get("/api/logs/files", headers={"Authorization": f"Bearer {manager_tok}"})).status_code == 403

                # Admin: full access including users
                users_res = await client.get("/api/users", headers={"Authorization": f"Bearer {admin_tok}"})
                assert users_res.status_code == 200
                assert len(users_res.json()) >= 4

    asyncio.run(run())


def test_log_ingestion_and_bruteforce_detection_fr02_fr03_fr04():
    async def run():
        async with lifespan(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                tok = await _login(client, "analyst", "analyst123")
                headers = {"Authorization": f"Bearer {tok}"}

                # Invalid CSV missing required columns rejected (FR-02, UC-01)
                bad_csv = b"timestamp,username\n2026-11-20T10:00:00Z,alice\n"
                res_bad = await client.post(
                    "/api/logs/upload",
                    headers=headers,
                    files={"file": ("bad.csv", bad_csv, "text/csv")},
                    data={"source_type": "User"},
                )
                assert res_bad.status_code == 400
                assert "Missing required column" in res_bad.json()["detail"]

                # Download sample CSV and upload it (FR-02, FR-03)
                sample_res = await client.get("/api/logs/sample-csv", headers=headers)
                assert sample_res.status_code == 200

                res_ok = await client.post(
                    "/api/logs/upload",
                    headers=headers,
                    files={"file": ("sample_security_logs.csv", sample_res.content, "text/csv")},
                    data={"source_type": "User"},
                )
                assert res_ok.status_code == 201, res_ok.text
                body = res_ok.json()
                assert body["records_stored"] == 14
                assert body["brute_force_sequences"] >= 1
                assert body["anomalies_detected"] >= 7

                # Timeline correlation by user (FR-04)
                tl = await client.get(
                    "/api/threats/timeline?entity_type=user&entity_value=svc_backup",
                    headers=headers,
                )
                assert tl.status_code == 200
                tl_events = tl.json()["timeline"]
                assert len(tl_events) >= 7
                assert tl_events == sorted(tl_events, key=lambda x: x["timestamp"])

    asyncio.run(run())


def test_evidence_sha256_verify_and_tamper_fr05_fr06_uc03():
    async def run():
        async with lifespan(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                tok = await _login(client, "investigator", "investigator123")
                headers = {"Authorization": f"Bearer {tok}"}

                items = (await client.get("/api/evidence", headers=headers)).json()
                assert len(items) >= 3
                first = items[0]
                assert len(first["sha256_hash"]) == 64

                # Verify intact evidence
                v1 = (await client.post(f"/api/evidence/{first['id']}/verify", headers=headers)).json()
                assert v1["matched"] is True
                assert v1["verdict"] == "Match: Integrity Confirmed"

                # Simulate 1-byte tamper -> mismatch detected
                t1 = (await client.post(f"/api/evidence/{first['id']}/tamper", headers=headers)).json()
                assert t1["matched"] is False
                assert t1["verdict"] == "Mismatch: Evidence May Be Altered"
                assert t1["computed_hash"] != t1["expected_hash"]

                # Restore original -> match confirmed again
                r1 = (await client.post(f"/api/evidence/{first['id']}/restore", headers=headers)).json()
                assert r1["matched"] is True
                assert r1["verdict"] == "Match: Integrity Confirmed"

    asyncio.run(run())


def test_ai_assistant_and_pdf_export_fr07_fr08_uc04():
    async def run():
        async with lifespan(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                tok = await _login(client, "manager", "manager123")
                headers = {"Authorization": f"Bearer {tok}"}

                invs = (await client.get("/api/investigations", headers=headers)).json()
                assert len(invs) >= 3
                case_id = invs[0]["id"]

                # AI Assistant cites stored log IDs and SHA-256 hashes (FR-08)
                chat = await client.post(
                    "/api/ai/chat",
                    headers=headers,
                    json={"question": "Summarize the attack timeline and evidence hashes", "investigation_id": case_id},
                )
                assert chat.status_code == 200
                chat_data = chat.json()
                assert "LOG-EVT-" in chat_data["answer"] or len(chat_data["citations"]) > 0
                assert any(c["type"] == "evidence" for c in chat_data["citations"])

                # Report data includes NFR-02 metrics
                rdata = (await client.get(f"/api/investigations/{case_id}/report-data", headers=headers)).json()
                for metric_key in ("accuracy", "precision", "recall", "f1_score", "false_positive_rate"):
                    assert metric_key in rdata["evaluation_metrics"]

                # Export PDF (FR-07)
                pdf_res = await client.get(f"/api/investigations/{case_id}/export-pdf", headers=headers)
                assert pdf_res.status_code == 200
                assert pdf_res.headers["content-type"] == "application/pdf"
                assert pdf_res.content.startswith(b"%PDF-1.4")
                assert b"%%EOF" in pdf_res.content

    asyncio.run(run())
