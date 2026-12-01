"""Pydantic request and response schemas for CyberGuard AI."""

from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


RoleType = Literal["admin", "analyst", "investigator", "manager"]


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    role: str

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: str = Field(min_length=5, max_length=128)
    password: str = Field(min_length=4, max_length=128)
    role: RoleType


class UserRoleUpdateRequest(BaseModel):
    role: RoleType


class LogFileOut(BaseModel):
    id: int
    filename: str
    source_type: str
    uploaded_by: int
    uploader_username: Optional[str] = None
    uploaded_at: datetime
    record_count: int
    status: str


class SecurityEventOut(BaseModel):
    id: int
    log_file_id: int
    timestamp: str
    source_ip: str
    destination_ip: str
    username: str
    event_type: str
    status: str
    is_anomalous: bool
    anomaly_score: float
    detection_reason: str

    model_config = {"from_attributes": True}


class LogUploadResponse(BaseModel):
    log_file: LogFileOut
    records_stored: int
    anomalies_detected: int
    brute_force_sequences: int
    message: str


class EvidenceOut(BaseModel):
    id: int
    evidence_code: str
    filename: str
    file_size: int
    sha256_hash: str
    collected_by: int
    collector_username: Optional[str] = None
    collected_at: datetime
    integrity_status: str
    last_verified_at: datetime


class EvidenceVerifyResponse(BaseModel):
    evidence: EvidenceOut
    expected_hash: str
    computed_hash: str
    matched: bool
    verdict: str


class InvestigationOut(BaseModel):
    id: int
    title: str
    severity: str
    status: str
    summary: str
    recommendations: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AIChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    investigation_id: Optional[int] = None


class AIChatCitation(BaseModel):
    type: str  # log_event | evidence | investigation
    ref: str
    detail: str


class AIChatResponse(BaseModel):
    answer: str
    citations: List[AIChatCitation]
    model_mode: str = "Mock Gemini RAG (Evidence-Grounded Phase 1-3)"
