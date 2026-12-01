"""SQLAlchemy ORM models matching the CyberGuard AI Week 1-3 SQLite schema."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(128), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False, index=True)  # admin | analyst | investigator | manager


class LogFile(Base):
    __tablename__ = "log_files"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    source_type = Column(String(32), nullable=False)  # System | Network | User
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    record_count = Column(Integer, default=0, nullable=False)
    status = Column(String(32), default="ANALYZED", nullable=False)

    uploader = relationship("User")
    events = relationship("SecurityEvent", back_populates="log_file", cascade="all, delete-orphan")


class SecurityEvent(Base):
    __tablename__ = "security_events"

    id = Column(Integer, primary_key=True, index=True)
    log_file_id = Column(Integer, ForeignKey("log_files.id"), nullable=False, index=True)
    timestamp = Column(String(64), nullable=False, index=True)
    source_ip = Column(String(64), nullable=False, index=True)
    destination_ip = Column(String(64), nullable=False)
    username = Column(String(64), nullable=False, index=True)
    event_type = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False)  # SUCCESS | FAILED
    is_anomalous = Column(Boolean, default=False, nullable=False, index=True)
    anomaly_score = Column(Float, default=0.0, nullable=False)
    detection_reason = Column(Text, default="Normal baseline activity", nullable=False)

    log_file = relationship("LogFile", back_populates="events")


class EvidenceVault(Base):
    __tablename__ = "evidence_vault"

    id = Column(Integer, primary_key=True, index=True)
    evidence_code = Column(String(32), unique=True, nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False)
    collected_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    collected_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    integrity_status = Column(String(16), default="VERIFIED", nullable=False)  # VERIFIED | TAMPERED
    last_verified_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    collector = relationship("User")


class Investigation(Base):
    __tablename__ = "investigations"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    severity = Column(String(16), nullable=False)  # CRITICAL | HIGH | MEDIUM | LOW
    status = Column(String(32), nullable=False)  # OPEN | IN_REVIEW | RESOLVED
    summary = Column(Text, nullable=False)
    recommendations = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
