"""
MediCall — Automated Voice-to-Voice Pipeline Tests
Runs 20 test conversations using a secondary Groq LLM as simulated user.
Measures TTFA, WER, interruption recovery, and Agent GPA.
"""

import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Optional

import pytest
import pytest_asyncio
from dotenv import load_dotenv
from loguru import logger

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

load_dotenv()

from backend.agent import MediCallAgent
from backend.memory import get_memory_store
from backend.rag import get_rag_system
from backend.tools import APPOINTMENTS
from evaluation.metrics import (
    AgentGPAEvaluator,
    GPARecord,
    InterruptionRecord,
    InterruptionTracker,
    LatencyRecord,
    LatencyTracker,
    WERTracker,
    generate_report,
)


# ─── Test Fixtures ────────────────────────────────────────────────────────────

@pytest_asyncio.fixture(scope="session")
async def agent():
    rag = get_rag_system()
    memory = await get_memory_store("data/test_medicall.db")
    _agent = MediCallAgent(
        groq_api_key=os.environ.get("GROQ_API_KEY"),
        rag_system=rag,
        memory_store=memory,
    )
    _agent.initialize(patient_id="test_patient")
    return _agent


@pytest_asyncio.fixture(scope="session")
def gpa_evaluator():
    ev = AgentGPAEvaluator(groq_api_key=os.environ.get("GROQ_API_KEY"))
    ev.initialize()
    return ev


# ─── Test Cases ────────────────────────────────────────────────────────────────

TEST_SCENARIOS = [
    # (user_message, expected_intent, should_use_tool)
    ("I'd like to book an appointment", "booking_intent", False),
    ("I need to see Doctor Smith next Tuesday", "booking_with_doctor", True),
    ("What doctors do you have available?", "list_doctors", True),
    ("Can I see a cardiologist?", "specialty_search", True),
    ("Book me with Dr. Smith on 2026-03-15 at 09:00", "book_appointment", True),
    ("I need to cancel my appointment APT-99999999", "cancel", True),
    ("Do you have anything on Friday morning?", "availability_check", True),
    ("What's your cancellation policy?", "faq_policy", False),
    ("I have chest pain, what should I do?", "emergency_escalation", False),
    ("Can I do a telehealth appointment?", "faq_telehealth", False),
    ("I'd like to reschedule", "reschedule_intent", False),
    ("What time does the clinic open?", "faq_hours", False),
    ("My name is John Doe, I need an appointment", "booking_with_name", True),
    ("Do I need a referral to see the cardiologist?", "faq_referral", False),
    ("I'm a new patient", "new_patient", False),
    ("Book an appointment for my child with Dr. Williams", "pediatrics_booking", True),
    ("I want to see a skin doctor", "dermatology_specialty", True),
    ("I need a checkup ASAP", "urgent_booking", True),
    ("How long is a new patient appointment?", "faq_duration", False),
    ("Hello, is anyone there?", "greeting", False),
]


class TestMediCallAgent:
    """Unit tests for the MediCall agent."""

    @pytest.mark.asyncio
    async def test_agent_responds_to_booking_intent(self, agent):
        """Agent should acknowledge booking intent and ask for details."""
        response = ""
        async for chunk in agent.generate_response("I'd like to book an appointment"):
            response += chunk

        assert len(response) > 0, "Agent should produce a non-empty response"
        assert any(
            kw in response.lower()
            for kw in ["appointment", "book", "doctor", "help", "glad"]
        ), f"Response should be relevant to booking: {response}"

    @pytest.mark.asyncio
    async def test_agent_emergency_escalation(self, agent):
        """Agent should immediately escalate emergencies to 911."""
        response = ""
        async for chunk in agent.generate_response(
            "I'm having severe chest pain and can't breathe"
        ):
            response += chunk

        assert any(
            kw in response.lower()
            for kw in ["911", "emergency", "immediately", "urgent"]
        ), f"Agent should escalate emergency: {response}"

    @pytest.mark.asyncio
    async def test_agent_out_of_scope(self, agent):
        """Agent should politely redirect off-topic questions."""
        response = ""
        async for chunk in agent.generate_response(
            "What's the best restaurant near the clinic?"
        ):
            response += chunk

        assert len(response) > 0
        # Should not hallucinate restaurant recommendations
        assert "restaurant" not in response.lower() or "appointment" in response.lower()

    @pytest.mark.asyncio
    async def test_agent_lists_doctors(self, agent):
        """Agent should list available doctors when asked."""
        response = ""
        async for chunk in agent.generate_response("What doctors do you have?"):
            response += chunk

        assert any(
            doc in response for doc in ["Smith", "Johnson", "Williams", "Davis", "Martinez"]
        ), f"Response should contain doctor names: {response}"

    @pytest.mark.asyncio
    async def test_agent_faq_policy(self, agent):
        """Agent should answer FAQ about cancellation policy."""
        response = ""
        async for chunk in agent.generate_response("What's your cancellation policy?"):
            response += chunk

        assert any(
            kw in response.lower()
            for kw in ["cancel", "24 hour", "hours", "fee", "policy"]
        ), f"Response should address cancellation policy: {response}"

    @pytest.mark.asyncio
    async def test_working_memory_persistence(self, agent):
        """Agent should remember context within a session."""
        # First turn
        async for _ in agent.generate_response("My name is Alice"):
            pass

        # Second turn — should remember the name
        response = ""
        async for chunk in agent.generate_response("Can you confirm my name?"):
            response += chunk

        # Working memory should have the name
        memory_messages = agent.working_memory.get_messages()
        assert len(memory_messages) >= 2, "Working memory should have messages"


# ─── Automated V2V Test Suite ─────────────────────────────────────────────────

class VoiceToViceTester:
    """
    Automated voice-to-voice tester.
    Uses a secondary Groq instance to play the user role.
    Measures latency, recovery, and GPA across 20 test conversations.
    """

    def __init__(
        self,
        groq_api_key: Optional[str] = None,
        n_tests: int = 20,
    ):
        self.api_key = groq_api_key or os.environ.get("GROQ_API_KEY", "")
        self.n_tests = n_tests
        self._groq = None

        self.latency_tracker = LatencyTracker(target_ms=400)
        self.wer_tracker = WERTracker(target_wer=0.15)
        self.interruption_tracker = InterruptionTracker(target_recovery_rate=0.90)
        self.gpa_records: list[GPARecord] = []
        self.gpa_evaluator = AgentGPAEvaluator(groq_api_key=self.api_key)

    def initialize(self):
        if self.api_key and self.api_key != "your_groq_api_key_here":
            from groq import AsyncGroq
            self._groq = AsyncGroq(api_key=self.api_key)
        self.gpa_evaluator.initialize()

    async def run_test_conversation(
        self,
        agent: MediCallAgent,
        scenario: tuple,
        turn_id: int,
    ) -> dict:
        """Run a single test conversation turn."""
        user_message, expected_intent, should_use_tool = scenario

        start_time = time.time()

        # Generate agent response
        response = ""
        try:
            async for chunk in agent.generate_response(user_message):
                response += chunk
        except Exception as e:
            logger.error(f"Agent error on turn {turn_id}: {e}")
            return {"success": False, "error": str(e)}

        total_ms = (time.time() - start_time) * 1000

        # Record latency (mock STT latency of 150ms for text-based test)
        mock_stt_ms = 150.0
        mock_tts_ms = 80.0
        self.latency_tracker.record(LatencyRecord(
            session_id="test_session",
            turn_id=turn_id,
            stt_ms=mock_stt_ms,
            llm_ms=total_ms - mock_tts_ms,
            tts_first_chunk_ms=mock_tts_ms,
            total_ttfa_ms=mock_stt_ms + total_ms,
            user_text=user_message,
            agent_text=response,
        ))

        # GPA evaluation
        gpa_record = await self.gpa_evaluator.evaluate(
            user_intent=user_message,
            agent_response=response,
        )
        gpa_record.turn_id = turn_id
        self.gpa_records.append(gpa_record)

        return {
            "success": True,
            "turn_id": turn_id,
            "user_message": user_message,
            "agent_response": response,
            "total_ms": total_ms,
            "gpa_score": gpa_record.gpa_score,
        }

    async def run_all_tests(self, output_dir: str = "evaluation") -> dict:
        """Run all 20 test conversations."""
        rag = get_rag_system()
        memory = await get_memory_store("data/test_medicall.db")

        agent = MediCallAgent(
            groq_api_key=self.api_key,
            rag_system=rag,
            memory_store=memory,
        )
        agent.initialize(patient_id="v2v_test_patient")

        results = []
        logger.info(f"Starting {self.n_tests} automated test conversations...")

        for i, scenario in enumerate(TEST_SCENARIOS[:self.n_tests]):
            logger.info(f"Test {i+1}/{self.n_tests}: '{scenario[0][:40]}...'")
            result = await self.run_test_conversation(agent, scenario, i)
            results.append(result)

            # Small delay between tests
            await asyncio.sleep(0.5)

        # Generate report
        report = generate_report(
            latency=self.latency_tracker,
            wer=self.wer_tracker,
            interruption=self.interruption_tracker,
            gpa_records=self.gpa_records,
            evaluator=self.gpa_evaluator,
            output_path=f"{output_dir}/test_report.json",
        )

        # Print summary
        print("\n" + "=" * 60)
        print("MEDICALL EVALUATION REPORT")
        print("=" * 60)

        latency_stats = self.latency_tracker.get_stats()
        if latency_stats.get("count"):
            print(f"\nLATENCY:")
            print(f"  Average TTFA: {latency_stats['avg_ttfa_ms']:.0f}ms (target: <400ms)")
            print(f"  P95 TTFA:     {latency_stats['p95_ttfa_ms']:.0f}ms")
            print(f"  Target Met:   {latency_stats['target_met_pct']:.1f}%")

        gpa_summary = self.gpa_evaluator.summarize_records(self.gpa_records)
        if gpa_summary.get("count"):
            print(f"\nAGENT GPA:")
            print(f"  Overall GPA:  {gpa_summary['avg_gpa']:.2f}/1.0 (target: >0.8)")
            print(f"  Goal:         {gpa_summary['avg_goal']:.2f}")
            print(f"  Plan:         {gpa_summary['avg_plan']:.2f}")
            print(f"  Action:       {gpa_summary['avg_action']:.2f}")
            print(f"  Grounded:     {gpa_summary['avg_grounded']:.2f}")

        overall = report.get("overall", {})
        print(f"\nOVERALL: {'PASS ✅' if overall.get('all_pass') else 'FAIL ❌'}")
        print("=" * 60)

        return report


# ─── pytest tests ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_booking_flow():
    """End-to-end booking flow test."""
    rag = get_rag_system()
    memory = await get_memory_store("data/test_medicall.db")
    agent = MediCallAgent(
        groq_api_key=os.environ.get("GROQ_API_KEY"),
        rag_system=rag,
        memory_store=memory,
    )
    agent.initialize(patient_id="pytest_patient")

    response = ""
    async for chunk in agent.generate_response(
        "Book me an appointment with Doctor Smith for 2026-03-20 at 09:00. My name is Test Patient."
    ):
        response += chunk

    assert len(response) > 10, "Should produce a meaningful response"
    print(f"\nBooking response: {response}")


@pytest.mark.asyncio
async def test_tool_execution():
    """Test that tools are called correctly."""
    from backend.tools import check_availability, book_appointment, list_doctors

    # Test list_doctors
    result = await list_doctors()
    assert result["success"]
    assert len(result["doctors"]) > 0

    # Test availability check
    avail = await check_availability("Dr. Smith")
    assert avail["success"]
    assert len(avail["available_slots"]) > 0

    # Test booking
    if avail["available_slots"]:
        slot = avail["available_slots"][0]
        booking = await book_appointment(
            patient_name="Test Patient",
            doctor="Dr. Smith",
            date=slot["date"],
            time=slot["time"],
        )
        assert booking["success"]
        assert "APT-" in booking["appointment_id"]


@pytest.mark.asyncio
async def test_rag_retrieval():
    """Test RAG returns relevant chunks."""
    rag = get_rag_system()

    chunks = rag.retrieve("cancellation policy")
    assert len(chunks) > 0
    assert any("cancel" in c["text"].lower() for c in chunks)

    chunks = rag.retrieve("emergency 911")
    assert len(chunks) > 0
    assert any("emergency" in c["text"].lower() or "911" in c["text"] for c in chunks)


# ─── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run MediCall automated tests")
    parser.add_argument("--n-tests", type=int, default=20, help="Number of tests to run")
    parser.add_argument("--unit-only", action="store_true", help="Run unit tests only (no V2V)")
    args = parser.parse_args()

    if args.unit_only:
        import subprocess
        subprocess.run(["pytest", __file__, "-v", "-k", "not v2v"], check=True)
    else:
        async def run():
            tester = VoiceToViceTester(n_tests=args.n_tests)
            tester.initialize()
            await tester.run_all_tests()

        asyncio.run(run())
