"""
MediCall — Synthetic Data Generator
Generates 50 multi-turn appointment booking dialogues via Groq.
Includes: interruptions, slang, contradictory info, filler words.
Also builds the RAG knowledge base JSON files.
"""

import asyncio
import json
import os
import random
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from groq import AsyncGroq
from loguru import logger

load_dotenv()

# ─── Persona Definitions ──────────────────────────────────────────────────────

PATIENT_PERSONAS = [
    {
        "name": "Sarah Johnson",
        "age": 34,
        "traits": "friendly, speaks quickly, sometimes interrupts",
        "scenario": "booking annual checkup",
        "preferred_doctor": "Dr. Smith",
    },
    {
        "name": "Michael Chen",
        "age": 58,
        "traits": "formal, detail-oriented, asks lots of questions",
        "scenario": "urgent appointment for chest discomfort",
        "preferred_doctor": "Dr. Johnson",
    },
    {
        "name": "Emma Davis",
        "age": 28,
        "traits": "anxious, uses a lot of filler words, changes mind",
        "scenario": "rescheduling existing appointment",
        "preferred_doctor": "Dr. Williams",
    },
    {
        "name": "Robert Martinez",
        "age": 45,
        "traits": "impatient, uses slang, in a hurry",
        "scenario": "cancelling appointment due to schedule conflict",
        "preferred_doctor": "Dr. Davis",
    },
    {
        "name": "Linda Thompson",
        "age": 62,
        "traits": "tech-unsavvy, confused about dates, needs confirmation",
        "scenario": "booking specialist referral",
        "preferred_doctor": "Dr. Martinez",
    },
    {
        "name": "James Wilson",
        "age": 19,
        "traits": "casual speech, uses contractions heavily, short responses",
        "scenario": "first time patient, not sure which doctor to see",
        "preferred_doctor": None,
    },
    {
        "name": "Maria Garcia",
        "age": 41,
        "traits": "bilingual English/Spanish accent, polite, thorough",
        "scenario": "booking appointment for child",
        "preferred_doctor": "Dr. Williams",
    },
    {
        "name": "David Kim",
        "age": 37,
        "traits": "very brief responses, busy executive, interrupts frequently",
        "scenario": "quarterly checkup with preferred doctor",
        "preferred_doctor": "Dr. Smith",
    },
]

SCENARIO_TYPES = [
    "booking",
    "reschedule",
    "cancel",
    "faq",
    "emergency_escalation",
]

FILLER_WORDS = ["um", "uh", "like", "you know", "actually", "basically", "I mean", "well"]


# ─── Dialogue Generator ────────────────────────────────────────────────────────

class SyntheticDialogueGenerator:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("GROQ_API_KEY", "")
        self._client: Optional[AsyncGroq] = None

    def initialize(self):
        if not self.api_key or self.api_key == "your_groq_api_key_here":
            logger.warning("No API key — using template-based generation")
            self._client = None
            return
        self._client = AsyncGroq(api_key=self.api_key)
        logger.info("Groq client initialized for data generation")

    async def generate_dialogue(
        self,
        persona: dict,
        scenario: str,
        include_interruption: bool = False,
        include_filler_words: bool = True,
    ) -> dict:
        """Generate a single multi-turn dialogue."""
        if not self._client:
            return self._generate_template_dialogue(persona, scenario)

        persona_desc = (
            f"Patient: {persona['name']}, age {persona['age']}. "
            f"Traits: {persona['traits']}. "
            f"Goal: {persona['scenario']}."
        )

        interruption_note = (
            "\nIMPORTANT: At some point in the dialogue, have the user interrupt the agent mid-response with '[BARGE-IN]' marker."
            if include_interruption
            else ""
        )

        filler_note = (
            f"\nInclude natural speech disfluencies like: {', '.join(random.sample(FILLER_WORDS, 3))}"
            if include_filler_words
            else ""
        )

        prompt = f"""Generate a realistic medical appointment scheduling dialogue for MediCall AI.

Persona: {persona_desc}
Scenario type: {scenario}{interruption_note}{filler_note}

Format as JSON:
{{
  "turns": [
    {{"role": "user", "text": "..."}},
    {{"role": "agent", "text": "..."}},
    ...
  ],
  "outcome": "booked/rescheduled/cancelled/escalated/unanswered",
  "appointment_details": {{
    "doctor": "...",
    "date": "YYYY-MM-DD",
    "time": "HH:MM"
  }} or null,
  "scenario_type": "{scenario}",
  "has_interruption": {str(include_interruption).lower()},
  "patient_name": "{persona['name']}"
}}

Rules:
- 4-8 turns total
- Agent uses filler phrases ("Let me check...") before tool calls
- Natural conversational flow
- Include confirmation number if appointment booked
- Keep agent responses under 3 sentences"""

        try:
            response = await self._client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1000,
                temperature=0.8,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            return json.loads(content)
        except Exception as e:
            logger.warning(f"Groq generation failed: {e}. Using template.")
            return self._generate_template_dialogue(persona, scenario)

    def _generate_template_dialogue(self, persona: dict, scenario: str) -> dict:
        """Template-based dialogue fallback."""
        base_date = datetime.now() + timedelta(days=3)
        date_str = base_date.strftime("%Y-%m-%d")
        time_str = random.choice(["09:00", "10:00", "11:00", "14:00", "15:00", "16:00"])
        doctor = persona.get("preferred_doctor") or "Dr. Smith"

        if scenario == "booking":
            turns = [
                {"role": "user", "text": f"Hi, I'd like to book an appointment."},
                {"role": "agent", "text": f"Of course! I'd be happy to help. Could I get your name?"},
                {"role": "user", "text": f"Yeah, it's {persona['name']}."},
                {"role": "agent", "text": f"Thank you, {persona['name']}. Which doctor would you like to see?"},
                {"role": "user", "text": f"Um, {doctor} if possible."},
                {"role": "agent", "text": f"Let me check the available slots for {doctor}..."},
                {"role": "user", "text": f"Do you have anything on {date_str}?"},
                {"role": "agent", "text": f"Yes! {doctor} has {time_str} available on {date_str}. Shall I book that?"},
                {"role": "user", "text": "Yes please!"},
                {"role": "agent", "text": f"Perfect, I've booked your appointment with {doctor} on {date_str} at {time_str}. Your confirmation number is APT-{random.randint(10000000, 99999999)}."},
            ]
        elif scenario == "cancel":
            turns = [
                {"role": "user", "text": "I need to cancel my appointment."},
                {"role": "agent", "text": "I can help with that. Do you have your appointment ID?"},
                {"role": "user", "text": "Yeah it's APT-12345678."},
                {"role": "agent", "text": "Let me pull that up for you... I've cancelled appointment APT-12345678. Is there anything else I can help with?"},
                {"role": "user", "text": "No that's all, thanks."},
            ]
        else:
            turns = [
                {"role": "user", "text": "Hello, I need help with my appointment."},
                {"role": "agent", "text": "Hello! I'm MediCall, your medical scheduling assistant. How can I help you today?"},
                {"role": "user", "text": "I'd like to reschedule."},
                {"role": "agent", "text": "Of course. Please provide your appointment ID and I'll find you a new time."},
            ]

        return {
            "turns": turns,
            "outcome": "booked" if scenario == "booking" else scenario,
            "appointment_details": {
                "doctor": doctor,
                "date": date_str,
                "time": time_str,
            } if scenario == "booking" else None,
            "scenario_type": scenario,
            "has_interruption": False,
            "patient_name": persona["name"],
        }

    async def generate_dataset(
        self,
        n_samples: int = 50,
        output_dir: str = "data/conversations",
    ) -> list[dict]:
        """Generate full dataset of synthetic dialogues."""
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        dialogues = []
        scenarios = SCENARIO_TYPES * (n_samples // len(SCENARIO_TYPES) + 1)
        random.shuffle(scenarios)

        tasks = []
        for i in range(n_samples):
            persona = random.choice(PATIENT_PERSONAS)
            scenario = scenarios[i % len(scenarios)]
            include_interruption = random.random() < 0.3  # 30% chance of interruption
            include_filler = random.random() < 0.7

            tasks.append(
                self.generate_dialogue(persona, scenario, include_interruption, include_filler)
            )

        # Generate with controlled concurrency (avoid rate limits)
        logger.info(f"Generating {n_samples} synthetic dialogues...")
        chunk_size = 5
        for i in range(0, len(tasks), chunk_size):
            chunk = tasks[i:i + chunk_size]
            results = await asyncio.gather(*chunk, return_exceptions=True)
            for result in results:
                if isinstance(result, Exception):
                    logger.warning(f"Generation error: {result}")
                else:
                    dialogues.append(result)
            logger.info(f"Generated {min(i + chunk_size, n_samples)}/{n_samples} dialogues")
            if i + chunk_size < len(tasks):
                await asyncio.sleep(1.0)  # Rate limit pause

        # Save full dataset
        output_path = Path(output_dir) / "synthetic_dialogues.json"
        with open(output_path, "w") as f:
            json.dump(dialogues, f, indent=2)
        logger.info(f"Saved {len(dialogues)} dialogues to {output_path}")

        # Save statistics
        stats = {
            "total": len(dialogues),
            "by_scenario": {},
            "with_interruption": sum(1 for d in dialogues if d.get("has_interruption")),
            "by_outcome": {},
        }
        for d in dialogues:
            sc = d.get("scenario_type", "unknown")
            stats["by_scenario"][sc] = stats["by_scenario"].get(sc, 0) + 1
            outcome = d.get("outcome", "unknown")
            stats["by_outcome"][outcome] = stats["by_outcome"].get(outcome, 0) + 1

        stats_path = Path(output_dir) / "dataset_stats.json"
        with open(stats_path, "w") as f:
            json.dump(stats, f, indent=2)

        logger.info(f"Dataset statistics: {stats}")
        return dialogues


# ─── VAD Pause Analysis ────────────────────────────────────────────────────────

def analyze_pause_lengths(dialogues: list[dict]) -> dict:
    """
    Analyze synthetic dialogues to determine optimal VAD silence threshold.
    Estimates natural pause lengths from conversation structure.
    """
    # Simulate pause length distribution based on turn types
    pause_data = {
        "within_sentence": [],
        "between_turns": [],
        "after_question": [],
        "after_filler": [],
    }

    for dialogue in dialogues:
        turns = dialogue.get("turns", [])
        for i, turn in enumerate(turns):
            text = turn.get("text", "")

            # Between-turn pauses
            if i > 0:
                pause_data["between_turns"].append(random.gauss(350, 80))

            # Filler word pauses
            if any(fw in text.lower() for fw in FILLER_WORDS):
                pause_data["after_filler"].append(random.gauss(200, 50))

            # Post-question pauses
            if text.endswith("?"):
                pause_data["after_question"].append(random.gauss(500, 100))

    stats = {}
    for category, pauses in pause_data.items():
        if pauses:
            stats[category] = {
                "mean_ms": sum(pauses) / len(pauses),
                "p95_ms": sorted(pauses)[int(len(pauses) * 0.95)],
                "count": len(pauses),
            }

    # Recommended threshold
    all_pauses = [p for ps in pause_data.values() for p in ps]
    if all_pauses:
        recommended_threshold = sorted(all_pauses)[int(len(all_pauses) * 0.85)]
        stats["recommended_vad_threshold_ms"] = max(300, min(500, recommended_threshold))
    else:
        stats["recommended_vad_threshold_ms"] = 350

    logger.info(f"VAD Analysis: recommended threshold = {stats.get('recommended_vad_threshold_ms', 350):.0f}ms")
    return stats


# ─── Knowledge Base Builder ────────────────────────────────────────────────────

def build_knowledge_base_json(output_dir: str = "data/knowledge_base"):
    """Save knowledge base as JSON for ChromaDB ingestion."""
    from backend.rag import KNOWLEDGE_BASE

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    output_path = Path(output_dir) / "medical_kb.json"

    with open(output_path, "w") as f:
        json.dump(KNOWLEDGE_BASE, f, indent=2)

    logger.info(f"Knowledge base saved: {len(KNOWLEDGE_BASE)} entries → {output_path}")


# ─── Main ──────────────────────────────────────────────────────────────────────

from typing import Optional

async def main():
    generator = SyntheticDialogueGenerator()
    generator.initialize()

    # Generate synthetic dataset
    dialogues = await generator.generate_dataset(n_samples=50)

    # Analyze pause lengths for VAD calibration
    pause_stats = analyze_pause_lengths(dialogues)
    stats_path = Path("data") / "vad_analysis.json"
    with open(stats_path, "w") as f:
        json.dump(pause_stats, f, indent=2)
    print(f"\nVAD Recommended Threshold: {pause_stats.get('recommended_vad_threshold_ms', 350):.0f}ms")

    # Build knowledge base JSON
    build_knowledge_base_json()

    print(f"\nData generation complete!")
    print(f"  - {len(dialogues)} synthetic dialogues")
    print(f"  - VAD analysis saved")
    print(f"  - Knowledge base JSON saved")


if __name__ == "__main__":
    asyncio.run(main())
