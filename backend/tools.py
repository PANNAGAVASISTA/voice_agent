"""
MediCall — Appointment Booking Tools (Mock API)
These simulate real EHR/calendar API calls with realistic delays.
"""

import asyncio
import json
import random
import re
import uuid
from datetime import datetime, timedelta
from typing import Optional
from loguru import logger


def _normalize_date(date_str: str) -> Optional[str]:
    """Convert natural language date to YYYY-MM-DD. Returns None if unparseable."""
    if not date_str:
        return None
    s = date_str.strip().lower()
    today = datetime.now()

    # Already YYYY-MM-DD
    if re.match(r'^\d{4}-\d{2}-\d{2}$', s):
        return s

    # Day names → next occurrence
    day_map = {'monday':0,'tuesday':1,'wednesday':2,'thursday':3,
               'friday':4,'saturday':5,'sunday':6}
    for name, wd in day_map.items():
        if name in s:
            days_ahead = (wd - today.weekday()) % 7 or 7
            return (today + timedelta(days=days_ahead)).strftime('%Y-%m-%d')

    # "tomorrow"
    if 'tomorrow' in s:
        return (today + timedelta(days=1)).strftime('%Y-%m-%d')

    # "today"
    if 'today' in s:
        return today.strftime('%Y-%m-%d')

    # Partial ISO or slash: 2026-03-20, 03/20, 20/03
    m = re.search(r'(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?', s)
    if m:
        mo, dy = int(m.group(1)), int(m.group(2))
        yr = int(m.group(3)) if m.group(3) else today.year
        if yr < 100: yr += 2000
        try:
            return datetime(yr, mo, dy).strftime('%Y-%m-%d')
        except ValueError:
            try:
                return datetime(yr, dy, mo).strftime('%Y-%m-%d')
            except ValueError:
                pass
    return None


def _normalize_time(time_str: str) -> Optional[str]:
    """Convert natural language time to HH:MM (24h). Returns None if unparseable."""
    if not time_str:
        return None
    s = time_str.strip().lower().replace('.', ':')

    # Already HH:MM
    if re.match(r'^\d{2}:\d{2}$', s):
        return s

    # 12h with am/pm
    m = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(am|pm)', s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) == 'pm' and h != 12: h += 12
        if m.group(3) == 'am' and h == 12: h = 0
        return f'{h:02d}:{mi:02d}'

    # Plain number (e.g. "14", "9")
    m = re.match(r'^(\d{1,2})$', s)
    if m:
        return f'{int(m.group(1)):02d}:00'

    return None


# ─── Mock Database ────────────────────────────────────────────────────────────

DOCTORS = {
    "Dr. Smith":    {"specialty": "General Practice", "available_slots": []},
    "Dr. Johnson":  {"specialty": "Cardiology",        "available_slots": []},
    "Dr. Williams": {"specialty": "Pediatrics",        "available_slots": []},
    "Dr. Davis":    {"specialty": "Orthopedics",       "available_slots": []},
    "Dr. Martinez": {"specialty": "Dermatology",       "available_slots": []},
}

# In-memory appointment store (replace with SQLite in production)
APPOINTMENTS: dict[str, dict] = {}

# Generate available slots for the next 7 days
def _generate_slots(doctor_name: str) -> list[dict]:
    slots = []
    base_date = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
    for day_offset in range(1, 8):
        for hour in [9, 10, 11, 14, 15, 16]:
            slot_time = base_date + timedelta(days=day_offset, hours=hour - 9)
            # Randomly mark some as unavailable
            if random.random() > 0.3:
                slots.append({
                    "date": slot_time.strftime("%Y-%m-%d"),
                    "time": slot_time.strftime("%H:%M"),
                    "available": True,
                })
    return slots

for doc in DOCTORS:
    DOCTORS[doc]["available_slots"] = _generate_slots(doc)


# ─── Tool Functions ────────────────────────────────────────────────────────────

async def check_availability(doctor: str, date: Optional[str] = None) -> dict:
    """
    Check available appointment slots for a doctor.

    Args:
        doctor: Doctor name (e.g., "Dr. Smith")
        date: Optional date filter in YYYY-MM-DD format

    Returns:
        dict with available slots
    """
    await asyncio.sleep(0.05)  # Simulate API latency

    # Fuzzy match doctor name
    matched_doc = None
    for doc_name in DOCTORS:
        if any(part.lower() in doc_name.lower() for part in doctor.split()):
            matched_doc = doc_name
            break

    if not matched_doc:
        return {
            "success": False,
            "error": f"Doctor '{doctor}' not found. Available doctors: {', '.join(DOCTORS.keys())}",
        }

    slots = DOCTORS[matched_doc]["available_slots"]
    if date:
        norm_date = _normalize_date(date) or date
        slots = [s for s in slots if s["date"] == norm_date and s["available"]]
    else:
        slots = [s for s in slots if s["available"]][:6]  # Return next 6 slots

    return {
        "success": True,
        "doctor": matched_doc,
        "specialty": DOCTORS[matched_doc]["specialty"],
        "available_slots": slots,
    }


async def book_appointment(
    patient_name: str,
    doctor: str,
    date: str,
    time: str,
    reason: Optional[str] = "General checkup",
) -> dict:
    """
    Book an appointment for a patient.

    Args:
        patient_name: Full name of the patient
        doctor: Doctor name
        date: Date in YYYY-MM-DD format
        time: Time in HH:MM format
        reason: Reason for visit

    Returns:
        dict with appointment confirmation
    """
    await asyncio.sleep(0.08)  # Simulate booking API latency

    # Fuzzy match doctor
    matched_doc = None
    for doc_name in DOCTORS:
        if any(part.lower() in doc_name.lower() for part in doctor.split()):
            matched_doc = doc_name
            break

    if not matched_doc:
        return {"success": False, "error": f"Doctor '{doctor}' not found."}

    # Normalize date/time from natural language
    norm_date = _normalize_date(date) or date
    norm_time = _normalize_time(time) or time

    # Check slot availability
    slots = DOCTORS[matched_doc]["available_slots"]
    slot_match = None

    # Exact match first
    for slot in slots:
        if slot["date"] == norm_date and slot["time"] == norm_time and slot["available"]:
            slot_match = slot
            break

    # Fuzzy fallback: take first available slot on that day
    if not slot_match:
        for slot in slots:
            if slot["date"] == norm_date and slot["available"]:
                slot_match = slot
                norm_time = slot["time"]  # Use the actual slot time
                break

    if not slot_match:
        return {
            "success": False,
            "error": f"No available slot on {norm_date} at {norm_time} for {matched_doc}.",
        }

    # Book the slot
    slot_match["available"] = False
    appointment_id = f"APT-{uuid.uuid4().hex[:8].upper()}"

    APPOINTMENTS[appointment_id] = {
        "appointment_id": appointment_id,
        "patient_name": patient_name,
        "doctor": matched_doc,
        "specialty": DOCTORS[matched_doc]["specialty"],
        "date": norm_date,
        "time": norm_time,
        "reason": reason,
        "status": "confirmed",
        "created_at": datetime.now().isoformat(),
    }

    logger.info(f"Appointment booked: {appointment_id} for {patient_name}")

    return {
        "success": True,
        "appointment_id": appointment_id,
        "patient_name": patient_name,
        "doctor": matched_doc,
        "date": norm_date,
        "time": norm_time,
        "reason": reason,
        "confirmation_message": (
            f"Your appointment with {matched_doc} is confirmed for "
            f"{norm_date} at {norm_time}. Your confirmation number is {appointment_id}."
        ),
    }


async def cancel_appointment(appointment_id: str) -> dict:
    """
    Cancel an existing appointment.

    Args:
        appointment_id: The appointment ID to cancel (e.g., APT-XXXXXXXX)

    Returns:
        dict with cancellation confirmation
    """
    await asyncio.sleep(0.05)

    if appointment_id not in APPOINTMENTS:
        return {
            "success": False,
            "error": f"Appointment {appointment_id} not found.",
        }

    apt = APPOINTMENTS[appointment_id]
    apt["status"] = "cancelled"

    # Re-open the slot
    doc_name = apt["doctor"]
    if doc_name in DOCTORS:
        for slot in DOCTORS[doc_name]["available_slots"]:
            if slot["date"] == apt["date"] and slot["time"] == apt["time"]:
                slot["available"] = True
                break

    logger.info(f"Appointment cancelled: {appointment_id}")

    return {
        "success": True,
        "appointment_id": appointment_id,
        "message": f"Appointment {appointment_id} has been cancelled successfully.",
    }


async def reschedule_appointment(
    appointment_id: str,
    new_date: str,
    new_time: str,
) -> dict:
    """
    Reschedule an existing appointment.

    Args:
        appointment_id: Existing appointment ID
        new_date: New date in YYYY-MM-DD format
        new_time: New time in HH:MM format

    Returns:
        dict with reschedule confirmation
    """
    cancel_result = await cancel_appointment(appointment_id)
    if not cancel_result["success"]:
        return cancel_result

    old_apt = APPOINTMENTS[appointment_id]
    book_result = await book_appointment(
        patient_name=old_apt["patient_name"],
        doctor=old_apt["doctor"],
        date=new_date,
        time=new_time,
        reason=old_apt["reason"],
    )

    if book_result["success"]:
        book_result["message"] = (
            f"Appointment rescheduled from {old_apt['date']} {old_apt['time']} "
            f"to {new_date} {new_time}. New ID: {book_result['appointment_id']}."
        )

    return book_result


async def get_appointment_info(appointment_id: str) -> dict:
    """Retrieve details of an existing appointment."""
    await asyncio.sleep(0.03)

    if appointment_id not in APPOINTMENTS:
        return {"success": False, "error": f"Appointment {appointment_id} not found."}

    return {"success": True, **APPOINTMENTS[appointment_id]}


async def list_doctors(specialty: Optional[str] = None) -> dict:
    """List available doctors, optionally filtered by specialty."""
    await asyncio.sleep(0.03)

    doctors = []
    for name, info in DOCTORS.items():
        if specialty is None or specialty.lower() in info["specialty"].lower():
            doctors.append({
                "name": name,
                "specialty": info["specialty"],
                "available_slots_count": sum(
                    1 for s in info["available_slots"] if s["available"]
                ),
            })

    return {"success": True, "doctors": doctors}


# ─── Tool Registry (for LLM function calling) ─────────────────────────────────

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": "Check available appointment slots for a doctor on a specific date",
            "parameters": {
                "type": "object",
                "properties": {
                    "doctor": {
                        "type": "string",
                        "description": "Doctor name, e.g. 'Dr. Smith'",
                    },
                    "date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD format (optional)",
                    },
                },
                "required": ["doctor"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": "Book a medical appointment for a patient",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_name": {
                        "type": "string",
                        "description": "Full name of the patient",
                    },
                    "doctor": {
                        "type": "string",
                        "description": "Doctor name",
                    },
                    "date": {
                        "type": "string",
                        "description": "Appointment date in YYYY-MM-DD format",
                    },
                    "time": {
                        "type": "string",
                        "description": "Appointment time in HH:MM format",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Reason for the visit",
                    },
                },
                "required": ["patient_name", "doctor", "date", "time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_appointment",
            "description": "Cancel an existing appointment by ID",
            "parameters": {
                "type": "object",
                "properties": {
                    "appointment_id": {
                        "type": "string",
                        "description": "Appointment ID (e.g., APT-XXXXXXXX)",
                    },
                },
                "required": ["appointment_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule_appointment",
            "description": "Reschedule an existing appointment to a new date and time",
            "parameters": {
                "type": "object",
                "properties": {
                    "appointment_id": {
                        "type": "string",
                        "description": "Existing appointment ID",
                    },
                    "new_date": {
                        "type": "string",
                        "description": "New date in YYYY-MM-DD format",
                    },
                    "new_time": {
                        "type": "string",
                        "description": "New time in HH:MM format",
                    },
                },
                "required": ["appointment_id", "new_date", "new_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_doctors",
            "description": "List all available doctors, optionally filtered by specialty",
            "parameters": {
                "type": "object",
                "properties": {
                    "specialty": {
                        "type": "string",
                        "description": "Medical specialty to filter by (optional)",
                    },
                },
                "required": [],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "check_availability": check_availability,
    "book_appointment": book_appointment,
    "cancel_appointment": cancel_appointment,
    "reschedule_appointment": reschedule_appointment,
    "get_appointment_info": get_appointment_info,
    "list_doctors": list_doctors,
}


async def execute_tool(tool_name: str, tool_args: dict) -> str:
    """Execute a tool by name and return JSON result string."""
    if tool_name not in TOOL_FUNCTIONS:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
    try:
        result = await TOOL_FUNCTIONS[tool_name](**tool_args)
        return json.dumps(result)
    except Exception as e:
        logger.error(f"Tool {tool_name} failed: {e}")
        return json.dumps({"error": str(e)})
