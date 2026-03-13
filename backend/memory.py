"""
MediCall — 3-Tier Memory System
- Working memory: rolling 5-turn conversation buffer (in-process)
- Episodic memory: SQLite — compressed session summaries per patient
- Semantic memory: SQLite user_profiles — long-term preferences
"""

import asyncio
import json
import time
from collections import deque
from datetime import datetime
from typing import Optional
from loguru import logger

import aiosqlite
from groq import AsyncGroq


# ─── Working Memory ────────────────────────────────────────────────────────────

class WorkingMemory:
    """Rolling window conversation buffer (last N turns)."""

    def __init__(self, max_turns: int = 5):
        self.max_turns = max_turns
        self._buffer: deque[dict] = deque(maxlen=max_turns * 2)  # user+agent per turn

    def add_message(self, role: str, content: str):
        self._buffer.append({
            "role": role,
            "content": content,
            "timestamp": time.time(),
        })

    def get_messages(self) -> list[dict]:
        """Return messages in LLM-compatible format."""
        return [{"role": m["role"], "content": m["content"]} for m in self._buffer]

    def clear(self):
        self._buffer.clear()

    def __len__(self):
        return len(self._buffer)


# ─── SQLite Memory Store ───────────────────────────────────────────────────────

DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodic_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    appointments_discussed TEXT,  -- JSON list
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_profiles (
    patient_id TEXT PRIMARY KEY,
    patient_name TEXT,
    preferred_doctor TEXT,
    preferred_time TEXT,
    medical_notes TEXT,
    last_seen TIMESTAMP,
    total_calls INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS appointments_log (
    appointment_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    doctor TEXT NOT NULL,
    date TEXT NOT NULL,
    time TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (patient_id) REFERENCES user_profiles(patient_id)
);
"""


class MemoryStore:
    """Async SQLite-backed episodic + semantic memory."""

    def __init__(self, db_path: str = "data/medicall.db"):
        self.db_path = db_path
        self._initialized = False

    async def initialize(self):
        if self._initialized:
            return
        import os
        os.makedirs(os.path.dirname(self.db_path) if os.path.dirname(self.db_path) else ".", exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(DB_SCHEMA)
            await db.commit()
        self._initialized = True
        logger.info(f"Memory store initialized at {self.db_path}")

    # ── Episodic Memory ──────────────────────────────────────────────────────

    async def save_session(
        self,
        patient_id: str,
        session_id: str,
        summary: str,
        appointments: Optional[list] = None,
    ):
        """Save a compressed session summary after call ends."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO episodic_memory (patient_id, session_id, summary, appointments_discussed)
                VALUES (?, ?, ?, ?)
                """,
                (patient_id, session_id, summary, json.dumps(appointments or [])),
            )
            await db.commit()

    async def get_recent_sessions(self, patient_id: str, limit: int = 3) -> list[dict]:
        """Retrieve the N most recent sessions for a patient."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                """
                SELECT session_id, summary, appointments_discussed, created_at
                FROM episodic_memory
                WHERE patient_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (patient_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
                return [
                    {
                        "session_id": r[0],
                        "summary": r[1],
                        "appointments": json.loads(r[2]),
                        "date": r[3],
                    }
                    for r in rows
                ]

    # ── Semantic / User Profile Memory ───────────────────────────────────────

    async def get_or_create_profile(self, patient_id: str, patient_name: str = "") -> dict:
        """Get existing profile or create new one."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT * FROM user_profiles WHERE patient_id = ?",
                (patient_id,),
            ) as cursor:
                row = await cursor.fetchone()

            if row:
                cols = [d[0] for d in cursor.description] if cursor.description else []
                profile = dict(zip(cols, row))
                # Update last seen and call count
                await db.execute(
                    """
                    UPDATE user_profiles
                    SET last_seen = CURRENT_TIMESTAMP, total_calls = total_calls + 1
                    WHERE patient_id = ?
                    """,
                    (patient_id,),
                )
            else:
                profile = {
                    "patient_id": patient_id,
                    "patient_name": patient_name,
                    "preferred_doctor": None,
                    "preferred_time": None,
                    "medical_notes": None,
                    "total_calls": 1,
                }
                await db.execute(
                    """
                    INSERT INTO user_profiles (patient_id, patient_name, last_seen, total_calls)
                    VALUES (?, ?, CURRENT_TIMESTAMP, 1)
                    """,
                    (patient_id, patient_name),
                )

            await db.commit()
            return profile

    async def update_profile(self, patient_id: str, **kwargs):
        """Update user profile fields."""
        if not kwargs:
            return
        set_clause = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [patient_id]
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE user_profiles SET {set_clause} WHERE patient_id = ?",
                values,
            )
            await db.commit()

    async def log_appointment(self, patient_id: str, appointment: dict):
        """Log appointment to history."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO appointments_log
                (appointment_id, patient_id, doctor, date, time, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    appointment.get("appointment_id", ""),
                    patient_id,
                    appointment.get("doctor", ""),
                    appointment.get("date", ""),
                    appointment.get("time", ""),
                    appointment.get("status", "confirmed"),
                ),
            )
            await db.commit()

    async def get_patient_appointments(self, patient_id: str) -> list[dict]:
        """Get all appointments for a patient."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                """
                SELECT * FROM appointments_log
                WHERE patient_id = ?
                ORDER BY created_at DESC
                LIMIT 10
                """,
                (patient_id,),
            ) as cursor:
                rows = await cursor.fetchall()
                cols = [d[0] for d in cursor.description] if cursor.description else []
                return [dict(zip(cols, r)) for r in rows]


# ─── Memory Context Builder ────────────────────────────────────────────────────

class MemoryContextBuilder:
    """Builds the episodic context string to inject into LLM system prompt."""

    def __init__(self, store: MemoryStore, groq_client: Optional[AsyncGroq] = None):
        self.store = store
        self.groq = groq_client

    async def build_context(self, patient_id: str) -> str:
        """
        Build a concise context string from episodic + semantic memory.
        Returns empty string for new patients.
        """
        profile = await self.store.get_or_create_profile(patient_id)
        sessions = await self.store.get_recent_sessions(patient_id, limit=2)
        appointments = await self.store.get_patient_appointments(patient_id)

        if profile["total_calls"] <= 1 and not sessions:
            return ""  # New patient

        parts = [f"RETURNING PATIENT — {profile.get('patient_name', 'Patient')}"]

        if profile.get("preferred_doctor"):
            parts.append(f"Preferred doctor: {profile['preferred_doctor']}")
        if profile.get("preferred_time"):
            parts.append(f"Preferred time: {profile['preferred_time']}")
        if profile.get("medical_notes"):
            parts.append(f"Notes: {profile['medical_notes']}")

        # Recent sessions
        if sessions:
            parts.append("Recent history:")
            for s in sessions[:2]:
                parts.append(f"  - {s['date'][:10]}: {s['summary'][:120]}")

        # Active appointments
        active = [a for a in appointments if a.get("status") == "confirmed"]
        if active:
            apt = active[0]
            parts.append(
                f"Upcoming appointment: {apt['doctor']} on {apt['date']} at {apt['time']} (ID: {apt['appointment_id']})"
            )

        return "\n".join(parts)

    async def summarize_session(
        self,
        patient_id: str,
        session_id: str,
        conversation: list[dict],
        appointments_made: list[dict],
    ):
        """
        Use Groq to compress a conversation into a 1-2 sentence summary.
        Saves to episodic memory.
        """
        if not self.groq or not conversation:
            return

        try:
            convo_text = "\n".join(
                f"{m['role'].upper()}: {m['content']}" for m in conversation[-10:]
            )
            response = await self.groq.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {
                        "role": "system",
                        "content": "Summarize this medical appointment call in 1-2 sentences. Include: patient intent, outcome, and any appointment details.",
                    },
                    {"role": "user", "content": convo_text},
                ],
                max_tokens=100,
                temperature=0.1,
            )
            summary = response.choices[0].message.content.strip()
        except Exception as e:
            logger.warning(f"Session summarization failed: {e}")
            summary = "Call completed. See appointment logs for details."

        await self.store.save_session(
            patient_id=patient_id,
            session_id=session_id,
            summary=summary,
            appointments=appointments_made,
        )


# ─── Global Instances ─────────────────────────────────────────────────────────

_memory_store: Optional[MemoryStore] = None


async def get_memory_store(db_path: str = "data/medicall.db") -> MemoryStore:
    global _memory_store
    if _memory_store is None:
        _memory_store = MemoryStore(db_path)
        await _memory_store.initialize()
    return _memory_store
