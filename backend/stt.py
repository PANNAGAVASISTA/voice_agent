"""
MediCall — Deepgram Streaming STT + Silero VAD
Handles real-time audio transcription with voice activity detection.
Compatible with deepgram-sdk 6.x.
"""

import asyncio
import os
import time
from collections import deque
from enum import Enum
from typing import AsyncIterator, Callable, Optional

import numpy as np
from loguru import logger


# ─── VAD State ────────────────────────────────────────────────────────────────

class VADState(str, Enum):
    SILENCE = "silence"
    SPEECH = "speech"
    END_OF_SPEECH = "end_of_speech"


# ─── Silero VAD ───────────────────────────────────────────────────────────────

class SileroVAD:
    """
    CPU-friendly Silero VAD for local silence detection.
    Falls back to energy-based VAD if torch not available.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        silence_threshold_ms: int = 350,
        speech_threshold: float = 0.5,
    ):
        self.sample_rate = sample_rate
        self.silence_threshold_ms = silence_threshold_ms
        self.speech_threshold = speech_threshold
        self._model = None
        self._last_speech_time: float = 0
        self._state = VADState.SILENCE
        self._use_energy_vad = False

    def initialize(self):
        """Load Silero VAD model (CPU)."""
        try:
            import torch
            model, _ = torch.hub.load(
                repo_or_dir="snakers4/silero-vad",
                model="silero_vad",
                force_reload=False,
                onnx=False,
            )
            self._model = model
            self._model.eval()
            logger.info("Silero VAD loaded successfully")
        except Exception as e:
            logger.warning(f"Silero VAD load failed ({e}), using energy-based VAD fallback")
            self._use_energy_vad = True

    def is_speech(self, audio_chunk: bytes) -> float:
        """Returns speech probability [0, 1] for an audio chunk."""
        if self._use_energy_vad or self._model is None:
            return self._energy_vad(audio_chunk)
        try:
            import torch
            audio_np = np.frombuffer(audio_chunk, dtype=np.int16).astype(np.float32) / 32768.0
            audio_tensor = torch.FloatTensor(audio_np)
            with torch.no_grad():
                prob = self._model(audio_tensor, self.sample_rate).item()
            return prob
        except Exception:
            return self._energy_vad(audio_chunk)

    def _energy_vad(self, audio_chunk: bytes) -> float:
        """Simple energy-based voice activity detection."""
        audio_np = np.frombuffer(audio_chunk, dtype=np.int16).astype(np.float32)
        rms = np.sqrt(np.mean(np.square(audio_np)))
        return min(1.0, rms / 500.0)

    def process_chunk(self, audio_chunk: bytes) -> VADState:
        """Process an audio chunk and return the current VAD state."""
        prob = self.is_speech(audio_chunk)
        now = time.time()

        if prob >= self.speech_threshold:
            self._last_speech_time = now
            self._state = VADState.SPEECH
        elif self._state == VADState.SPEECH:
            elapsed_ms = (now - self._last_speech_time) * 1000
            if elapsed_ms > self.silence_threshold_ms:
                self._state = VADState.END_OF_SPEECH

        return self._state

    def reset(self):
        self._state = VADState.SILENCE
        self._last_speech_time = 0


# ─── Deepgram Streaming STT (SDK 6.x) ────────────────────────────────────────

class DeepgramSTT:
    """
    Streaming STT using Deepgram Nova-2 model.
    Compatible with deepgram-sdk 6.x.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "nova-2",
        language: str = "en-US",
        on_partial: Optional[Callable[[str], None]] = None,
        on_final: Optional[Callable[[str, float], None]] = None,
        on_speech_started: Optional[Callable[[], None]] = None,
    ):
        self.api_key = api_key or os.environ.get("DEEPGRAM_API_KEY", "")
        self.model = model
        self.language = language
        self.on_partial = on_partial
        self.on_final = on_final
        self.on_speech_started = on_speech_started

        self._client = None
        self._connection = None
        self._connection_task: Optional[asyncio.Task] = None
        self._is_connected = False
        self._transcript_buffer: deque[str] = deque(maxlen=50)
        self._speech_start_time: Optional[float] = None
        self._audio_queue: asyncio.Queue = asyncio.Queue()

    async def connect(self):
        """Establish Deepgram streaming connection."""
        if not self.api_key or self.api_key == "your_deepgram_api_key_here":
            logger.warning("Deepgram API key not set — STT will use mock mode")
            self._is_connected = False
            return

        try:
            from deepgram import AsyncDeepgramClient
            from deepgram.core.events import EventType

            self._client = AsyncDeepgramClient(api_key=self.api_key)
            self._connection_task = asyncio.create_task(self._connection_handler())
            # Give it a moment to connect
            await asyncio.sleep(0.5)
            logger.info("Deepgram STT connecting...")

        except Exception as e:
            logger.error(f"Deepgram connection failed: {e}")
            self._is_connected = False

    async def _connection_handler(self):
        """Manage the Deepgram WebSocket connection lifecycle."""
        try:
            from deepgram.core.events import EventType

            connect_kwargs = {
                "model": self.model,
                "language": self.language,
                "smart_format": True,
                "interim_results": True,
                "utterance_end_ms": 1000,
                "vad_events": True,
                "endpointing": 300,
                "encoding": "linear16",
                "sample_rate": 16000,
            }

            async with self._client.listen.v1.connect(**connect_kwargs) as connection:
                self._connection = connection
                self._is_connected = True
                logger.info("Deepgram STT connected")

                connection.on(EventType.MESSAGE, self._on_message)
                connection.on(EventType.ERROR, self._on_error)

                # Keep sending audio from the queue
                while self._is_connected:
                    try:
                        audio_chunk = await asyncio.wait_for(
                            self._audio_queue.get(), timeout=5.0
                        )
                        if audio_chunk is None:
                            break
                        await connection.send_media(audio_chunk)
                    except asyncio.TimeoutError:
                        continue
                    except Exception as e:
                        logger.error(f"Audio send error: {e}")
                        break

        except Exception as e:
            logger.error(f"Deepgram connection handler error: {e}")
        finally:
            self._is_connected = False
            self._connection = None

    async def send_audio(self, audio_chunk: bytes):
        """Send PCM audio chunk to Deepgram for transcription."""
        if not self._is_connected:
            return
        try:
            await self._audio_queue.put(audio_chunk)
        except Exception as e:
            logger.error(f"Error queuing audio: {e}")

    async def disconnect(self):
        """Close Deepgram connection."""
        self._is_connected = False
        await self._audio_queue.put(None)  # Signal to stop
        if self._connection_task:
            self._connection_task.cancel()
        logger.info("Deepgram STT disconnected")

    async def _on_message(self, message):
        """Handle transcript messages from Deepgram 6.x."""
        try:
            # deepgram 6.x message structure
            if not hasattr(message, "channel"):
                return

            alternatives = message.channel.alternatives
            if not alternatives:
                return

            transcript = alternatives[0].transcript
            if not transcript:
                return

            is_final = getattr(message, "is_final", False)
            confidence = getattr(alternatives[0], "confidence", 0.0) or 0.0

            if is_final:
                self._transcript_buffer.append(transcript)
                if self._speech_start_time:
                    latency_ms = (time.time() - self._speech_start_time) * 1000
                    logger.debug(f"STT final: '{transcript}' ({latency_ms:.0f}ms, conf: {confidence:.2f})")
                if self.on_final:
                    await self._safe_call(self.on_final, transcript, confidence)
            else:
                logger.debug(f"STT partial: '{transcript}'")
                if self.on_partial:
                    await self._safe_call(self.on_partial, transcript)

                # Detect speech start from first partial
                if not self._speech_start_time and transcript:
                    self._speech_start_time = time.time()
                    if self.on_speech_started:
                        await self._safe_call(self.on_speech_started)

        except Exception as e:
            logger.error(f"Error processing transcript: {e}")

    async def _on_error(self, error):
        logger.error(f"Deepgram error: {error}")

    @staticmethod
    async def _safe_call(fn, *args):
        try:
            result = fn(*args)
            if asyncio.iscoroutine(result):
                await result
        except Exception as e:
            logger.error(f"Callback error: {e}")

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def get_recent_transcripts(self, n: int = 5) -> list[str]:
        return list(self._transcript_buffer)[-n:]


# ─── Mock STT (for testing without Deepgram key) ─────────────────────────────

class MockSTT:
    """Mock STT for development and testing without a Deepgram key."""

    def __init__(self, on_final: Optional[Callable] = None):
        self.on_final = on_final

    async def connect(self):
        logger.info("Mock STT connected")

    async def send_audio(self, audio_chunk: bytes):
        pass

    async def simulate_input(self, text: str):
        if self.on_final:
            await self.on_final(text, 0.99)

    async def disconnect(self):
        pass

    @property
    def is_connected(self):
        return True
