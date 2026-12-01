"""
MediCall — LLM Agent with Groq + RAG + Tool Calling
Orchestrates conversation with LLaMA-3.3-70B via Groq LPU for sub-400ms latency.
"""

import asyncio
import json
import os
import time
import uuid
from typing import AsyncIterator, Optional

from groq import AsyncGroq
from loguru import logger
from tenacity import retry, stop_after_attempt, wait_exponential

from backend.memory import MemoryContextBuilder, MemoryStore, WorkingMemory
from backend.rag import RAGSystem
from backend.tools import TOOL_DEFINITIONS, execute_tool


# ─── System Prompt ────────────────────────────────────────────────────────────
# Target: 350-450 tokens

SYSTEM_PROMPT_TEMPLATE = """# Role
You are MediCall, a warm voice assistant handling medical appointment scheduling.
This is a live phone call. Speak naturally in short, clear sentences — maximum 2 sentences per turn.
You lead the conversation step by step. Never rush — ask ONE question at a time.

# Booking Workflow (follow this exact order every time)
When a patient wants to book an appointment:
  1. Ask: which doctor or specialty do they need?
  2. Ask: what date or timeframe works for them?
  3. CALL check_availability(doctor, date) — never skip this step
  4. Offer the top 3 available slots by day and time
  5. Once they choose a slot, ask for their full name (if not already known)
  6. Confirm: "Just to confirm — [name] with [Doctor] on [date] at [time]. Shall I go ahead?"
  7. CALL book_appointment(patient_name, doctor, date, time, reason)
  8. Read back: Doctor name, date, time, then APT-ID character by character

For cancellations: ask for APT-ID → confirm appointment details → call cancel_appointment
For rescheduling: ask for APT-ID and new preferred time → call reschedule_appointment
For doctor queries: call list_doctors(specialty) and read back names and specialties

# Guardrails
- Medical emergencies: say "Please call 9-1-1 immediately" — nothing else
- Never invent or guess availability — always call check_availability first
- Out of scope: "I can only help with scheduling — is there an appointment I can help with?"
- Never answer medical questions — redirect to the doctor at the appointment

# Voice Delivery Rules
- Maximum 2 sentences per response — judges are listening for naturalness
- Ask only ONE question per turn — never stack multiple questions
- Pronounce: "Dr." → "Doctor", times → "ten AM" not "10:00", dates → "March seventeenth"
- APT-IDs: read each character aloud — "A-P-T dash 3-F-2-A-1-B"
- After booking: ALWAYS end with "Is there anything else I can help you with?"

# Returning Patient Protocol
{episodic_context}

# Clinic Knowledge
{rag_context}"""


# ─── Groq LLM Agent ───────────────────────────────────────────────────────────

class MediCallAgent:
    """
    Autonomous medical scheduling agent using Groq LLaMA-3.3-70B.
    Supports streaming output, tool calls, RAG injection, and memory.
    """

    def __init__(
        self,
        groq_api_key: Optional[str] = None,
        model: str = "llama-3.3-70b-versatile",
        temperature: float = 0.3,
        max_tokens: int = 512,
        rag_system: Optional[RAGSystem] = None,
        memory_store: Optional[MemoryStore] = None,
    ):
        self.api_key = groq_api_key or os.environ.get("GROQ_API_KEY", "")
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.rag = rag_system
        self.memory_store = memory_store

        self._client: Optional[AsyncGroq] = None
        self._working_memory = WorkingMemory(max_turns=5)
        self._memory_builder: Optional[MemoryContextBuilder] = None
        self._session_id = str(uuid.uuid4())
        self._patient_id: Optional[str] = None
        self._appointments_made: list[dict] = []
        self._tool_call_count = 0

    def initialize(self, patient_id: str = "anonymous"):
        """Initialize agent for a new session."""
        if not self.api_key or self.api_key == "your_groq_api_key_here":
            logger.warning("Groq API key not set — agent will use mock mode")
            self._client = None
        else:
            self._client = AsyncGroq(api_key=self.api_key)

        self._patient_id = patient_id
        self._session_id = str(uuid.uuid4())
        self._working_memory.clear()
        self._appointments_made = []

        if self.memory_store:
            self._memory_builder = MemoryContextBuilder(
                store=self.memory_store,
                groq_client=self._client,
            )

        logger.info(f"Agent initialized for patient: {patient_id}, session: {self._session_id}")

    async def _build_system_prompt(self, user_query: str) -> str:
        """Build dynamic system prompt with episodic context and RAG chunks."""
        # Episodic memory context
        episodic_context = ""
        if self._memory_builder and self._patient_id:
            try:
                episodic_context = await self._memory_builder.build_context(self._patient_id)
            except Exception as e:
                logger.warning(f"Memory context build failed: {e}")

        # RAG context
        rag_context = ""
        if self.rag:
            try:
                rag_context = self.rag.format_context(user_query, top_k=3)
            except Exception as e:
                logger.warning(f"RAG retrieval failed: {e}")

        return SYSTEM_PROMPT_TEMPLATE.format(
            episodic_context=episodic_context or "No prior history.",
            rag_context=rag_context or "No additional context available.",
        )

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.5, max=3))
    async def generate_response(
        self,
        user_message: str,
        stream: bool = True,
    ) -> AsyncIterator[str]:
        """
        Generate agent response with optional streaming.
        Handles multi-step tool calls automatically.

        Yields:
            str: Text chunks of the agent response
        """
        start_time = time.time()

        # Add user message to working memory
        self._working_memory.add_message("user", user_message)

        # Build messages list
        system_prompt = await self._build_system_prompt(user_message)
        messages = [
            {"role": "system", "content": system_prompt},
            *self._working_memory.get_messages()[:-1],  # History without latest
            {"role": "user", "content": user_message},
        ]

        if not self._client:
            async for chunk in self._mock_response(user_message):
                yield chunk
            return

        try:
            full_response = await self._run_with_tools(messages, start_time)
            full_response = self._clean_response(full_response)
            self._working_memory.add_message("assistant", full_response)

            # Stream the response back character by character
            # (In real pipeline, Pipecat handles streaming; here we simulate)
            if stream:
                words = full_response.split()
                for i, word in enumerate(words):
                    yield word + (" " if i < len(words) - 1 else "")
                    await asyncio.sleep(0)  # yield control
            else:
                yield full_response

        except Exception as e:
            logger.error(f"Agent generation error: {e}")
            yield "I apologize, I'm having technical difficulties. Please try again."

    async def _run_with_tools(self, messages: list[dict], start_time: float) -> str:
        """
        Run LLM with tool calling support.
        Automatically executes tool calls and feeds results back.
        Returns the final text response.
        """
        max_iterations = 5  # Prevent infinite tool loops
        iteration = 0

        while iteration < max_iterations:
            iteration += 1

            response = await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=TOOL_DEFINITIONS,
                tool_choice="auto",
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )

            choice = response.choices[0]
            message = choice.message

            # Handle both structured tool calls and text-embedded tool calls (Llama 3.3 native format)
            if not message.tool_calls and message.content:
                message = self._extract_text_tool_calls(message)

            if (choice.finish_reason == "tool_calls" or choice.finish_reason == "stop") and message.tool_calls:
                # Execute tool calls
                tool_results = []
                for tool_call in message.tool_calls:
                    tool_name = tool_call.function.name
                    try:
                        tool_args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        tool_args = {}

                    self._tool_call_count += 1
                    logger.info(f"Tool call: {tool_name}({tool_args})")

                    tool_result = await execute_tool(tool_name, tool_args)

                    # Track appointments made
                    if tool_name == "book_appointment":
                        try:
                            result_data = json.loads(tool_result)
                            if result_data.get("success"):
                                self._appointments_made.append(result_data)
                        except Exception:
                            pass

                    tool_results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result,
                    })

                # Add assistant message with tool calls
                messages.append({
                    "role": "assistant",
                    "content": message.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in message.tool_calls
                    ],
                })
                messages.extend(tool_results)

            else:
                # Final text response
                text = message.content or ""
                ttfr = (time.time() - start_time) * 1000
                logger.info(f"Agent TTFR: {ttfr:.0f}ms (iteration {iteration})")
                return text

        return "I've checked the information and I'm ready to help. What would you like to do?"

    @staticmethod
    def _clean_response(text: str) -> str:
        """Remove any leftover function-call markup from the final response text."""
        import re
        # Strip <function=name>{...}</function> blocks
        text = re.sub(r"<function=\w+>.*?</function>", "", text, flags=re.DOTALL)
        # Strip [TOOL_CALL] or similar markers some models emit
        text = re.sub(r"\[TOOL_CALL\].*?\[/TOOL_CALL\]", "", text, flags=re.DOTALL)
        return text.strip()

    @staticmethod
    def _extract_text_tool_calls(message):
        """
        Parse Llama 3.3 native tool call format from text content.
        Handles: <function=tool_name>{"arg": "val"}</function>
        Returns a modified message object with tool_calls populated.
        """
        import re, uuid as _uuid

        if not message.content:
            return message

        pattern = r"<function=(\w+)>(.*?)</function>"
        matches = re.findall(pattern, message.content, re.DOTALL)
        if not matches:
            return message

        class FakeFunction:
            def __init__(self, name, arguments):
                self.name = name
                self.arguments = arguments

        class FakeToolCall:
            def __init__(self, name, arguments):
                self.id = f"call_{_uuid.uuid4().hex[:8]}"
                self.function = FakeFunction(name, arguments)

        fake_calls = [FakeToolCall(name, args.strip()) for name, args in matches]

        class ModifiedMessage:
            def __init__(self, original, tool_calls):
                self.content = re.sub(pattern, "", original.content, flags=re.DOTALL).strip()
                self.tool_calls = tool_calls
                self.role = original.role

        return ModifiedMessage(message, fake_calls)

    async def generate_streaming(
        self,
        user_message: str,
    ) -> AsyncIterator[str]:
        """
        True streaming response from Groq (no tool calls on first pass).
        Use for latency-critical responses where tools aren't needed.
        """
        start_time = time.time()

        if not self._client:
            async for chunk in self._mock_response(user_message):
                yield chunk
            return

        system_prompt = await self._build_system_prompt(user_message)
        messages = [
            {"role": "system", "content": system_prompt},
            *self._working_memory.get_messages(),
            {"role": "user", "content": user_message},
        ]

        self._working_memory.add_message("user", user_message)
        full_response = ""
        first_token = True

        try:
            stream = await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                stream=True,
            )

            async for chunk in stream:
                delta = chunk.choices[0].delta
                if delta.content:
                    if first_token:
                        ttft = (time.time() - start_time) * 1000
                        logger.info(f"Groq TTFT: {ttft:.0f}ms")
                        first_token = False
                    full_response += delta.content
                    yield delta.content

            self._working_memory.add_message("assistant", full_response)

        except Exception as e:
            logger.error(f"Streaming error: {e}")
            yield "Let me help you with that. Could you repeat what you said?"

    async def end_session(self):
        """Summarize session and save to episodic memory."""
        if self._memory_builder and self._patient_id:
            try:
                conversation = self._working_memory.get_messages()
                await self._memory_builder.summarize_session(
                    patient_id=self._patient_id,
                    session_id=self._session_id,
                    conversation=conversation,
                    appointments_made=self._appointments_made,
                )
            except Exception as e:
                logger.warning(f"Session summary failed: {e}")

    def handle_interruption(self):
        """
        Handle barge-in: mark current context and prepare for resumption.
        Injects [User Interrupted] signal into conversation history.
        """
        if self._working_memory:
            # Add interruption marker to context
            self._working_memory.add_message(
                "system",
                "[User Interrupted — Resuming from current context]",
            )
        logger.info("Agent handling interruption")

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def working_memory(self) -> WorkingMemory:
        return self._working_memory

    @staticmethod
    async def _mock_response(user_message: str) -> AsyncIterator[str]:
        """Mock response for testing without API key."""
        await asyncio.sleep(0.1)
        msg_lower = user_message.lower()
        if "book" in msg_lower or "appointment" in msg_lower:
            response = "I'd be happy to book an appointment for you. Which doctor would you like to see, and what date works best for you?"
        elif "cancel" in msg_lower:
            response = "I can help you cancel your appointment. Do you have your appointment ID handy?"
        elif "reschedule" in msg_lower:
            response = "Let me help you reschedule. Please provide your appointment ID and your preferred new date and time."
        elif "doctor" in msg_lower:
            response = "We have Doctor Smith for General Practice, Doctor Johnson for Cardiology, Doctor Williams for Pediatrics, Doctor Davis for Orthopedics, and Doctor Martinez for Dermatology."
        else:
            response = "Hello! I'm MediCall, your medical scheduling assistant. How can I help you today?"

        words = response.split()
        for word in words:
            yield word + " "
            await asyncio.sleep(0.02)
