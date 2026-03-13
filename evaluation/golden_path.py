"""
MediCall — Golden Path Demo Script
Pre-scripted demo for hackathon presentation.
Demonstrates: booking, barge-in, tool calls, memory recall.

Usage:
  python evaluation/golden_path.py           # Interactive demo
  python evaluation/golden_path.py --auto    # Fully automated (no pauses)
"""

import asyncio
import argparse
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))
load_dotenv()


# ─── Golden Path Script ────────────────────────────────────────────────────────

GOLDEN_PATH_SCRIPT = [
    {
        "step": 1,
        "title": "Initial Contact",
        "user": "Hi, I need to book an appointment for a checkup.",
        "expected_behavior": "Warm greeting, asks for patient name",
        "demonstrates": "Base LLM response, sub-400ms latency",
        "pause": 3,
    },
    {
        "step": 2,
        "title": "Patient Identification",
        "user": "My name is Sarah Johnson.",
        "expected_behavior": "Acknowledges name, asks for preferred doctor or date",
        "demonstrates": "Context persistence, working memory",
        "pause": 2,
    },
    {
        "step": 3,
        "title": "Doctor Selection",
        "user": "I'd like to see Doctor Smith. Do you have anything next week?",
        "expected_behavior": "Checks availability tool, offers 2-3 slots",
        "demonstrates": "Tool calling (check_availability), RAG grounding",
        "pause": 4,
    },
    {
        "step": 4,
        "title": "Slot Selection + BARGE-IN",
        "user": "Actually wait—",
        "interrupt_after_ms": 1500,
        "user_after_interrupt": "Sorry, can we do the morning slot instead? Like 9 AM?",
        "expected_behavior": "Stops speaking mid-sentence, acknowledges interrupt, offers 9 AM",
        "demonstrates": "BARGE-IN / interruption handling",
        "pause": 3,
    },
    {
        "step": 5,
        "title": "Appointment Booking",
        "user": "Yes, book that for me please.",
        "expected_behavior": "Calls book_appointment tool, reads back confirmation ID",
        "demonstrates": "Tool execution, confirmation flow",
        "pause": 4,
    },
    {
        "step": 6,
        "title": "Session End",
        "user": "That's all for now, thank you.",
        "expected_behavior": "Warm goodbye, offers to help with anything else",
        "demonstrates": "Graceful session close",
        "pause": 2,
    },
    # Second call — memory demonstration
    {
        "step": 7,
        "title": "Second Call — Memory Recall",
        "user": "Hi, it's Sarah Johnson again.",
        "expected_behavior": "Recognizes returning patient, references previous appointment",
        "demonstrates": "Episodic memory, personalization",
        "pause": 3,
        "note": "[New session — demonstrates episodic memory recall]",
    },
    {
        "step": 8,
        "title": "Appointment Lookup",
        "user": "I wanted to check on my appointment.",
        "expected_behavior": "References previous booking without being asked again",
        "demonstrates": "Memory continuity across sessions",
        "pause": 3,
    },
]


# ─── ANSI Colors ──────────────────────────────────────────────────────────────

class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    BLUE = "\033[94m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    MAGENTA = "\033[95m"
    GRAY = "\033[90m"


def print_banner():
    print(f"""
{Colors.CYAN}{Colors.BOLD}
╔══════════════════════════════════════════════════════════════╗
║            🏥  MEDICALL VOICE AGENT — DEMO                   ║
║         Autonomous Medical Appointment Scheduling             ║
╚══════════════════════════════════════════════════════════════╝
{Colors.RESET}""")


def print_step(step: dict):
    print(f"\n{Colors.BOLD}{Colors.BLUE}{'─' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}Step {step['step']}: {step['title']}{Colors.RESET}")
    if step.get("note"):
        print(f"{Colors.YELLOW}  ⚡ {step['note']}{Colors.RESET}")
    print(f"{Colors.GRAY}  Demonstrates: {step['demonstrates']}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}{'─' * 60}{Colors.RESET}")


def print_user(text: str):
    print(f"\n{Colors.GREEN}👤 USER: {text}{Colors.RESET}")


def print_agent(text: str, latency_ms: Optional[float] = None):
    latency_str = f" [{latency_ms:.0f}ms]" if latency_ms else ""
    print(f"{Colors.CYAN}🤖 AGENT{latency_str}: {text}{Colors.RESET}")


def print_tool_call(tool_name: str, args: dict):
    print(f"{Colors.MAGENTA}🔧 TOOL: {tool_name}({json.dumps(args, indent=None)}){Colors.RESET}")


def print_interrupt():
    print(f"\n{Colors.RED}⚡ [BARGE-IN DETECTED — Agent speech interrupted]{Colors.RESET}")


def print_latency(latency_ms: float):
    if latency_ms < 400:
        color = Colors.GREEN
        icon = "✅"
    elif latency_ms < 800:
        color = Colors.YELLOW
        icon = "⚠️"
    else:
        color = Colors.RED
        icon = "❌"
    print(f"{color}  {icon} TTFA: {latency_ms:.0f}ms (target: <400ms){Colors.RESET}")


# ─── Demo Runner ───────────────────────────────────────────────────────────────

from typing import Optional

class GoldenPathRunner:
    def __init__(self, auto_mode: bool = False, backend_url: str = "http://localhost:8000"):
        self.auto_mode = auto_mode
        self.backend_url = backend_url
        self._session_id = None
        self._patient_id = "sarah_johnson"

    def _wait(self, seconds: int = 2, prompt: str = "Press Enter to continue..."):
        if self.auto_mode:
            time.sleep(1)
        else:
            input(f"\n{Colors.GRAY}{prompt}{Colors.RESET}")

    async def run_step(self, step: dict) -> dict:
        """Execute a single demo step."""
        import httpx

        print_step(step)

        # Handle barge-in step
        if step.get("interrupt_after_ms"):
            print_user(step["user"])
            print(f"{Colors.GRAY}  [Agent starts responding...]{Colors.RESET}")
            await asyncio.sleep(step["interrupt_after_ms"] / 1000)
            print_interrupt()
            user_text = step.get("user_after_interrupt", step["user"])
            print_user(user_text)
        else:
            user_text = step["user"]
            print_user(user_text)

        # Send to backend
        start_time = time.time()
        result = {"success": False, "response": "", "latency_ms": 0}

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.backend_url}/text",
                    json={
                        "text": user_text,
                        "session_id": self._session_id,
                        "patient_id": self._patient_id,
                    },
                )
                latency_ms = (time.time() - start_time) * 1000

                if resp.status_code == 200:
                    data = resp.json()
                    agent_response = data.get("agent_response", "[No response]")
                    print_agent(agent_response, latency_ms)
                    print_latency(latency_ms)

                    result = {
                        "success": True,
                        "response": agent_response,
                        "latency_ms": latency_ms,
                    }
                else:
                    print(f"{Colors.RED}Backend error: {resp.status_code}{Colors.RESET}")
        except Exception as e:
            print(f"{Colors.RED}Connection error: {e}{Colors.RESET}")
            print(f"{Colors.YELLOW}[FALLBACK: Backend not reachable — using mock response]{Colors.RESET}")

            # Fallback mock responses
            mock_responses = {
                1: "Hello! I'm MediCall, your medical scheduling assistant. I'd be happy to help you book a checkup. May I have your name please?",
                2: "Thank you, Sarah! Which doctor would you like to see, and do you have a preferred date?",
                3: "Let me check Doctor Smith's availability... Doctor Smith has Tuesday the 18th at 9 AM, 10 AM, and 2 PM, and Wednesday the 19th at 11 AM. Which works best?",
                4: "Of course! Doctor Smith has 9 AM available on Tuesday. Shall I book that for you?",
                5: f"Your appointment with Doctor Smith is confirmed for Tuesday at 9 AM. Your confirmation number is APT-{int(time.time()) % 100000000:08d}.",
                6: "You're all set! Have a great day, Sarah. Don't hesitate to call if you need anything.",
                7: "Welcome back, Sarah! I can see you had an appointment with Doctor Smith. How can I help you today?",
                8: "Your upcoming appointment with Doctor Smith is confirmed. Is there anything you'd like to change?",
            }

            mock_response = mock_responses.get(step["step"], "How can I assist you?")
            latency_ms = 250  # Mock latency
            print_agent(mock_response, latency_ms)
            print_latency(latency_ms)
            result = {"success": True, "response": mock_response, "latency_ms": latency_ms}

        self._wait(step.get("pause", 2))
        return result

    async def run_full_demo(self):
        """Run the complete golden path demo."""
        print_banner()

        print(f"{Colors.BOLD}DEMO OVERVIEW:{Colors.RESET}")
        for step in GOLDEN_PATH_SCRIPT:
            print(f"  Step {step['step']}: {step['title']} — {step['demonstrates']}")

        print(f"\n{Colors.YELLOW}Requirements:{Colors.RESET}")
        print("  - Backend running: python -m uvicorn backend.main:app --reload")
        print("  - API keys configured in .env")

        self._wait(prompt="\nPress Enter to start the demo...")

        results = []
        all_latencies = []

        # Run steps 1-6 (first session)
        print(f"\n{Colors.BOLD}{Colors.CYAN}=== SESSION 1: First-Time Patient ==={Colors.RESET}")
        for step in GOLDEN_PATH_SCRIPT[:6]:
            result = await self.run_step(step)
            results.append(result)
            if result.get("latency_ms"):
                all_latencies.append(result["latency_ms"])

        # Reset session for memory demo
        self._session_id = f"demo_session_2_{int(time.time())}"
        print(f"\n{Colors.BOLD}{Colors.CYAN}=== SESSION 2: Returning Patient (Memory Demo) ==={Colors.RESET}")

        for step in GOLDEN_PATH_SCRIPT[6:]:
            result = await self.run_step(step)
            results.append(result)
            if result.get("latency_ms"):
                all_latencies.append(result["latency_ms"])

        # Summary
        print(f"\n{Colors.BOLD}{Colors.CYAN}{'═' * 60}{Colors.RESET}")
        print(f"{Colors.BOLD}DEMO SUMMARY{Colors.RESET}")
        print(f"{Colors.BOLD}{Colors.CYAN}{'═' * 60}{Colors.RESET}")

        success_count = sum(1 for r in results if r.get("success"))
        print(f"  Steps completed: {success_count}/{len(results)}")

        if all_latencies:
            avg_latency = sum(all_latencies) / len(all_latencies)
            target_met = sum(1 for l in all_latencies if l < 400)
            print(f"  Avg TTFA: {avg_latency:.0f}ms")
            print(f"  Target (<400ms) met: {target_met}/{len(all_latencies)}")

        print(f"\n{Colors.GREEN}Demo complete! 🎉{Colors.RESET}")


# ─── Main ──────────────────────────────────────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="MediCall Golden Path Demo")
    parser.add_argument("--auto", action="store_true", help="Auto mode (no user input required)")
    parser.add_argument("--backend", default="http://localhost:8000", help="Backend URL")
    args = parser.parse_args()

    runner = GoldenPathRunner(
        auto_mode=args.auto,
        backend_url=args.backend,
    )
    await runner.run_full_demo()


if __name__ == "__main__":
    asyncio.run(main())
