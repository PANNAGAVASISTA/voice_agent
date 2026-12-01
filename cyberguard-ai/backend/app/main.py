"""FastAPI entry point for CyberGuard AI MVP."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, SessionLocal, engine
from .routers import (
    auth_router,
    blueprint_router,
    dashboard_router,
    evidence_router,
    investigations_router,
    logs_router,
    threats_router,
)
from .seed import seed_database


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema and seed demo data on startup."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="CyberGuard AI API",
    description="Evidence-Driven Autonomous Cybersecurity Investigation and Digital Forensics Framework",
    version="0.3.0-mvp",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(dashboard_router.router)
app.include_router(logs_router.router)
app.include_router(threats_router.router)
app.include_router(evidence_router.router)
app.include_router(investigations_router.router)
app.include_router(blueprint_router.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "mode": "Local Single-Instance Mode"}
