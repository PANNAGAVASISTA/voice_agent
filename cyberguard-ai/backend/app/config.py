"""Application configuration and filesystem paths for CyberGuard AI."""

from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
EVIDENCE_DIR = BASE_DIR / "evidence_store"
EVIDENCE_ORIGINALS_DIR = EVIDENCE_DIR / ".originals"

DATA_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("CYBERGUARD_DB_URL", f"sqlite:///{(DATA_DIR / 'cyberguard.db').as_posix()}")
JWT_SECRET = os.getenv("CYBERGUARD_JWT_SECRET", "cyberguard-ai-local-dev-secret-2026-jnnce")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = 480
ANOMALY_THRESHOLD = 0.65
