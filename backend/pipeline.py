"""
MediCall — Pipecat Cascaded Voice Pipeline
Orchestrates: STT → LLM → TTS with interruption handling and barge-in support.

Pipeline stages:
  AudioInputTransport → DeepgramSTTService → LLMService → ElevenLabsTTSService → AudioOutputTransport
"""

import asyncio
import os
import time
from typing import Callable, Optional

from loguru import logger

# Pipecat imports — graceful fallback if not installed
try:
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.runner import PipelineRunner
    from pipecat.pipeline.task import PipelineParams, PipelineTask
    from pipecat.processors.aggregators.openai_llm_context import OpenAILLMContext
    from pipecat.services.deepgram.stt import DeepgramSTTService
    from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
    from pipecat.services.groq.llm import GroqLLMService
    from pipecat.transports.websocket.server import (
        WebsocketServerParams,
        WebsocketServerTransport,
    )
    PIPECAT_AVAILABLE = True
except ImportError:
    PIPECAT_AVAILABLE = False
    logger.warning("Pipecat not fully installed — using custom pipeline fallback")

from backend.agent import MediCallAgent
from backend.memory import MemoryStore, get_memory_store
from backend.rag import RAGSystem, get_rag_system
from backend.stt import DeepgramSTT, SileroVAD, VADState
from backend.tts import ElevenLabsTTS, get_filler_phrase


# ─── Pipeline State ────────────────────────────────────────────────────────────

class PipelineState:
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"


# ─── Custom Pipeline (WebSocket-based fallback) ───────────────────────────────

class MediCallPipeline:
    """
    Cascaded voice pipeline for MediCall.
    Handles the full STT → LLM → TTS loop with interruption support.
    Compatible with WebSocket audio streaming from browser.
    """

    def __init__(
        self,
        patient_id: str = "anonymous",
        on_transcript: Optional[Callable[[str, bool], None]] = None,
        on_agent_response: Optional[Callable[[str], None]] = None,
        on_audio_chunk: Optional[Callable[[bytes], None]] = None,
        on_state_change: Optional[Callable[[str], None]] = None,
        on_tool_call: Optional[Callable[[str, dict], None]] = None,
        on_latency: Optional[Callable[[dict], None]] = None,
    ):
        self.patient_id = patient_id
        self.on_transcript = on_transcript
        self.on_agent_response = on_agent_response
        self.on_audio_chunk = on_audio_chunk
        self.on_state_change = on_state_change
        self.on_tool_call = on_tool_call
        self.on_latency = on_latency

        # Pipeline components
        self.stt: Optional[DeepgramSTT] = None
        self.vad: Optional[SileroVAD] = None
        self.agent: Optional[MediCallAgent] = None
        self.tts: Optional[ElevenLabsTTS] = None

        # State
        self._state = PipelineState.IDLE
        self._current_response_task: Optional[asyncio.Task] = None
        self._audio_buffer: list[bytes] = []
        self._speech_start_time: Optional[float] = None
        self._last_transcript = ""
        self._is_agent_speaking = False
        self._initialized = False

        # Latency tracking
        self._latency_log: list[dict] = []

    async def initialize(self):
        """Initialize all pipeline components."""
        if self._initialized:
            return

        # RAG system
        rag = get_rag_system()

        # Memory store
        memory = await get_memory_store(
            os.environ.get("SQLITE_DB_PATH", "data/medicall.db")
        )

        # STT
        self.stt = DeepgramSTT(
            api_key=os.environ.get("DEEPGRAM_API_KEY"),
            on_partial=self._on_partial_transcript,
            on_final=self._on_final_transcript,
            on_speech_started=self._on_speech_started,
        )

        # VAD
        self.vad = SileroVAD(
            silence_threshold_ms=350,
            speech_threshold=0.5,
        )
        self.vad.initialize()

        # Agent
        self.agent = MediCallAgent(
            groq_api_key=os.environ.get("GROQ_API_KEY"),
            rag_system=rag,
            memory_store=memory,
        )
        self.agent.initialize(patient_id=self.patient_id)

        # TTS
        self.tts = ElevenLabsTTS(
            api_key=os.environ.get("ELEVENLABS_API_KEY"),
            voice_id=os.environ.get("ELEVENLABS_VOICE_ID"),
        )
        self.tts.initialize()

        # Connect STT
        await self.stt.connect()

        self._initialized = True
        self._set_state(PipelineState.LISTENING)
        logger.info(f"MediCall pipeline initialized for patient: {self.patient_id}")

    async def process_audio(self, audio_chunk: bytes):
        """
        Main entry point: receive raw PCM audio from WebSocket.
        Handles VAD + STT input.
        """
        if not self._initialized:
            return

        # VAD processing
        vad_state = self.vad.process_chunk(audio_chunk)

        # Barge-in detection: if agent is speaking and user starts talking
        if vad_state == VADState.SPEECH and self._is_agent_speaking:
            await self._handle_barge_in()

        # Send to Deepgram regardless (Deepgram has its own VAD too)
        await self.stt.send_audio(audio_chunk)

    async def _on_speech_started(self):
        """Called when Deepgram detects speech start."""
        self._speech_start_time = time.time()
        self._set_state(PipelineState.LISTENING)
        logger.debug("Speech started")

    async def _on_partial_transcript(self, text: str):
        """Called with interim transcription results."""
        if self.on_transcript:
            await self._safe_call(self.on_transcript, text, False)

    async def _on_final_transcript(self, text: str, confidence: float):
        """
        Called when Deepgram finalizes a transcript.
        Triggers the LLM → TTS pipeline.
        """
        if not text.strip():
            return

        self._last_transcript = text
        stt_latency = (time.time() - self._speech_start_time) * 1000 if self._speech_start_time else 0
        logger.info(f"Final transcript: '{text}' (conf: {confidence:.2f}, STT: {stt_latency:.0f}ms)")

        if self.on_transcript:
            await self._safe_call(self.on_transcript, text, True)

        # Trigger response pipeline
        self._set_state(PipelineState.PROCESSING)
        await self._generate_and_speak(text, stt_latency=stt_latency)

    async def _generate_and_speak(self, user_text: str, stt_latency: float = 0):
        """
        Full response generation pipeline:
        1. Play filler phrase immediately (latency masking)
        2. Generate LLM response
        3. Stream TTS audio
        """
        # Cancel any ongoing response
        if self._current_response_task and not self._current_response_task.done():
            self._current_response_task.cancel()

        self._current_response_task = asyncio.create_task(
            self._response_task(user_text, stt_latency)
        )

    async def _response_task(self, user_text: str, stt_latency: float):
        """Async task for full response generation."""
        pipeline_start = time.time()

        try:
            # Step 1: Smart filler phrase — mask LLM latency without misfiring
            txt_lower = user_text.lower()
            word_count = len(user_text.split())

            # Short answers (yes/no/ok/thanks) and greeting triggers don't need fillers
            _skip_patterns = ["yes", "no", "ok", "sure", "great", "thanks", "bye",
                              "hello", "hi", "okay", "yep", "nope", "correct", "right"]
            _is_short_answer = word_count <= 3 and any(p in txt_lower for p in _skip_patterns)

            # Negation guard — "I need to cancel my booking" should use cancel filler, not booking
            _booking_kw  = ["book", "schedule", "appointment", "available", "slot", "when"]
            _cancel_kw   = ["cancel", "remove", "delete"]
            _reschedule_kw = ["reschedule", "change", "move", "different time"]

            if not _is_short_answer and word_count > 3:
                if any(kw in txt_lower for kw in _cancel_kw):
                    filler = get_filler_phrase("processing")
                elif any(kw in txt_lower for kw in _reschedule_kw):
                    filler = get_filler_phrase("processing")
                elif any(kw in txt_lower for kw in _booking_kw):
                    filler = get_filler_phrase("booking")
                else:
                    filler = get_filler_phrase("thinking")
                await self._speak(filler, is_filler=True)

            # Step 2: Generate LLM response
            llm_start = time.time()
            full_response = ""

            async for chunk in self.agent.generate_response(user_text, stream=False):
                full_response += chunk

            llm_latency = (time.time() - llm_start) * 1000
            logger.info(f"LLM latency: {llm_latency:.0f}ms")

            if self.on_agent_response:
                await self._safe_call(self.on_agent_response, full_response)

            # Step 3: Stream TTS for actual response
            if full_response.strip():
                await self._speak(full_response, is_filler=False)

            # Log total latency
            total_latency = (time.time() - pipeline_start) * 1000
            ttfa = stt_latency + llm_latency  # Approximate TTFA

            latency_record = {
                "stt_ms": stt_latency,
                "llm_ms": llm_latency,
                "total_ms": total_latency,
                "ttfa_ms": ttfa,
                "timestamp": time.time(),
            }
            self._latency_log.append(latency_record)

            if self.on_latency:
                await self._safe_call(self.on_latency, latency_record)

            logger.info(f"Pipeline total: {total_latency:.0f}ms (TTFA: {ttfa:.0f}ms)")

        except asyncio.CancelledError:
            logger.debug("Response task cancelled (barge-in)")
        except Exception as e:
            logger.error(f"Response task error: {e}")
        finally:
            self._set_state(PipelineState.LISTENING)

    async def _speak(self, text: str, is_filler: bool = False):
        """Stream TTS audio to client."""
        if not text.strip():
            return

        self._is_agent_speaking = True
        self.tts.reset_interrupt()
        self._set_state(PipelineState.SPEAKING)

        tts_start = time.time()
        first_chunk = True

        chunks_sent = 0
        try:
            async for audio_chunk in self.tts.synthesize_stream(text):
                if self.tts._interrupted:
                    break
                if audio_chunk and self.on_audio_chunk:
                    if first_chunk:
                        tts_latency = (time.time() - tts_start) * 1000
                        logger.debug(f"TTS first chunk: {tts_latency:.0f}ms")
                        first_chunk = False
                    chunks_sent += 1
                    await self._safe_call(self.on_audio_chunk, audio_chunk)

            # TTS produced nothing — ElevenLabs likely failed. Signal browser fallback.
            if chunks_sent == 0 and self.on_audio_chunk and not is_filler:
                await self._safe_call(self.on_audio_chunk, b"\x00TTS_FALLBACK\x00" + text.encode())
        finally:
            self._is_agent_speaking = False

    async def _handle_barge_in(self):
        """Handle user interruption during agent speech."""
        logger.info("Barge-in detected!")

        # Stop TTS
        if self.tts:
            self.tts.interrupt()

        # Cancel response task
        if self._current_response_task and not self._current_response_task.done():
            self._current_response_task.cancel()

        # Update agent context
        if self.agent:
            self.agent.handle_interruption()

        self._is_agent_speaking = False
        self._set_state(PipelineState.INTERRUPTED)

        # Small delay before resuming listening
        await asyncio.sleep(0.1)
        self._set_state(PipelineState.LISTENING)

    def _set_state(self, new_state: str):
        if self._state != new_state:
            self._state = new_state
            if self.on_state_change:
                asyncio.create_task(self._safe_call(self.on_state_change, new_state))

    async def inject_text(self, text: str):
        """Inject text directly (for testing without microphone)."""
        if self.on_transcript:
            await self._safe_call(self.on_transcript, text, True)
        await self._generate_and_speak(text)

    async def speak_greeting(self):
        """
        Agent-initiated opening greeting — no user transcript emitted.
        Called automatically when a WebSocket call connects so the agent speaks first,
        just like a real receptionist answering the phone.
        """
        if self._current_response_task and not self._current_response_task.done():
            return
        greeting_prompt = (
            "Please greet the caller warmly, introduce yourself as MediCall, "
            "and ask how you can help them schedule their medical appointment today. "
            "Keep it under two sentences and speak naturally."
        )
        self._current_response_task = asyncio.create_task(
            self._response_task(greeting_prompt, stt_latency=0)
        )

    async def disconnect(self):
        """Clean up pipeline resources."""
        if self.stt:
            await self.stt.disconnect()
        if self.agent:
            await self.agent.end_session()
        self._set_state(PipelineState.IDLE)
        logger.info("Pipeline disconnected")

    def get_latency_stats(self) -> dict:
        """Get aggregate latency statistics."""
        if not self._latency_log:
            return {}
        records = self._latency_log
        return {
            "count": len(records),
            "avg_ttfa_ms": sum(r["ttfa_ms"] for r in records) / len(records),
            "avg_llm_ms": sum(r["llm_ms"] for r in records) / len(records),
            "p95_ttfa_ms": sorted(r["ttfa_ms"] for r in records)[int(len(records) * 0.95)],
            "target_met_pct": sum(1 for r in records if r["ttfa_ms"] < 400) / len(records) * 100,
        }

    @property
    def state(self) -> str:
        return self._state

    @staticmethod
    async def _safe_call(fn, *args):
        try:
            result = fn(*args)
            if asyncio.iscoroutine(result):
                await result
        except Exception as e:
            logger.error(f"Callback error: {e}")


# ─── Pipecat Native Pipeline (when fully installed) ──────────────────────────

async def create_pipecat_pipeline(websocket_port: int = 8765) -> Optional[object]:
    """
    Create a native Pipecat pipeline (requires full pipecat-ai installation).
    Falls back to MediCallPipeline if Pipecat not available.
    """
    if not PIPECAT_AVAILABLE:
        logger.info("Using custom pipeline (Pipecat not available)")
        return None

    logger.info("Creating Pipecat native pipeline")

    transport = WebsocketServerTransport(
        params=WebsocketServerParams(
            audio_out_enabled=True,
            add_wav_header=True,
            vad_enabled=True,
            vad_analyzer=SileroVADAnalyzer(),
            vad_audio_passthrough=True,
        )
    )

    stt = DeepgramSTTService(
        api_key=os.environ.get("DEEPGRAM_API_KEY", ""),
        live_options={
            "model": "nova-2",
            "language": "en-US",
            "smart_format": True,
            "interim_results": True,
        },
    )

    llm = GroqLLMService(
        api_key=os.environ.get("GROQ_API_KEY", ""),
        model="llama-3.3-70b-versatile",
    )

    tts = ElevenLabsTTSService(
        api_key=os.environ.get("ELEVENLABS_API_KEY", ""),
        voice_id=os.environ.get("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
        model="eleven_turbo_v2",
    )

    context = OpenAILLMContext()
    pipeline = Pipeline([
        transport.input(),
        stt,
        llm,
        tts,
        transport.output(),
    ])

    task = PipelineTask(
        pipeline,
        PipelineParams(allow_interruptions=True),
    )

    return task
