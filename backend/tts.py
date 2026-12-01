"""
MediCall — ElevenLabs Streaming TTS
Handles text-to-speech with emotion-tuned voice output.
Streams audio chunks back as soon as first tokens arrive for low latency.
"""

import asyncio
import os
import time
from typing import AsyncIterator, Optional

from elevenlabs import AsyncElevenLabs, VoiceSettings
from loguru import logger


# ─── Emotion Profiles ─────────────────────────────────────────────────────────

EMOTION_PROFILES = {
    "neutral": VoiceSettings(
        stability=0.5,
        similarity_boost=0.8,
        style=0.0,
        use_speaker_boost=True,
    ),
    "warm": VoiceSettings(
        stability=0.4,
        similarity_boost=0.85,
        style=0.3,
        use_speaker_boost=True,
    ),
    "urgent": VoiceSettings(
        stability=0.7,
        similarity_boost=0.8,
        style=0.1,
        use_speaker_boost=True,
    ),
    "apologetic": VoiceSettings(
        stability=0.45,
        similarity_boost=0.8,
        style=0.2,
        use_speaker_boost=True,
    ),
    "confirmatory": VoiceSettings(
        stability=0.55,
        similarity_boost=0.85,
        style=0.25,
        use_speaker_boost=True,
    ),
}

# Emotion keywords for auto-detection
EMOTION_KEYWORDS = {
    "urgent": ["emergency", "urgent", "immediately", "911", "serious", "critical"],
    "warm": ["welcome", "hello", "hi there", "good morning", "how can I help", "of course"],
    "apologetic": ["sorry", "apologize", "unfortunately", "regret", "unable to"],
    "confirmatory": ["confirmed", "booked", "scheduled", "appointment", "success", "great"],
}


def detect_emotion(text: str) -> str:
    """Auto-detect appropriate emotion from response text."""
    text_lower = text.lower()
    for emotion, keywords in EMOTION_KEYWORDS.items():
        if any(kw in text_lower for kw in keywords):
            return emotion
    return "neutral"


# ─── ElevenLabs Streaming TTS ─────────────────────────────────────────────────

class ElevenLabsTTS:
    """
    Streaming TTS using ElevenLabs with sub-400ms first audio latency.
    Supports emotion-tuned voice settings.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        voice_id: Optional[str] = None,
        model_id: str = "eleven_turbo_v2",
        default_emotion: str = "warm",
    ):
        self.api_key = api_key or os.environ.get("ELEVENLABS_API_KEY", "")
        self.voice_id = voice_id or os.environ.get(
            "ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"
        )
        self.model_id = model_id
        self.default_emotion = default_emotion
        self._client: Optional[AsyncElevenLabs] = None
        self._is_ready = False
        self._current_stream_task: Optional[asyncio.Task] = None
        self._interrupted = False
        self._last_error: Optional[str] = None

    def initialize(self):
        """Initialize ElevenLabs client."""
        if not self.api_key or self.api_key == "your_elevenlabs_api_key_here":
            logger.warning("ElevenLabs API key not set — TTS will use mock mode")
            self._is_ready = False
            return

        self._client = AsyncElevenLabs(api_key=self.api_key)
        self._is_ready = True
        logger.info("ElevenLabs TTS initialized")

    async def synthesize_stream(
        self,
        text: str,
        emotion: Optional[str] = None,
        auto_detect_emotion: bool = True,
    ) -> AsyncIterator[bytes]:
        """
        Stream audio chunks for text.
        Yields raw audio bytes (MP3) as they arrive.

        Args:
            text: Text to synthesize
            emotion: Explicit emotion override
            auto_detect_emotion: Whether to auto-detect emotion from text

        Yields:
            bytes: Audio chunks (MP3)
        """
        if not self._is_ready or not self._client:
            async for chunk in self._mock_stream(text):
                yield chunk
            return

        # Determine emotion
        if emotion is None and auto_detect_emotion:
            emotion = detect_emotion(text)
        emotion = emotion or self.default_emotion
        voice_settings = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])

        self._interrupted = False
        start_time = time.time()
        first_chunk = True

        try:
            audio_stream = self._client.text_to_speech.stream(
                voice_id=self.voice_id,
                text=text,
                model_id=self.model_id,
                voice_settings=voice_settings,
                output_format="mp3_44100_128",
            )

            async for chunk in audio_stream:
                if self._interrupted:
                    logger.debug("TTS stream interrupted by barge-in")
                    break

                if isinstance(chunk, bytes) and len(chunk) > 0:
                    if first_chunk:
                        ttfa = (time.time() - start_time) * 1000
                        logger.info(f"TTS TTFA: {ttfa:.0f}ms (emotion: {emotion})")
                        first_chunk = False
                    yield chunk

        except Exception as e:
            logger.error(f"ElevenLabs TTS error: {e}")
            self._last_error = str(e)
            # Signal caller that TTS failed — don't yield empty bytes (falsy, silently dropped)

    async def synthesize_bytes(
        self,
        text: str,
        emotion: Optional[str] = None,
    ) -> bytes:
        """Synthesize full audio bytes (non-streaming). Use for short phrases."""
        audio_bytes = b""
        async for chunk in self.synthesize_stream(text, emotion):
            audio_bytes += chunk
        return audio_bytes

    def interrupt(self):
        """Signal TTS to stop streaming (barge-in handling)."""
        self._interrupted = True
        logger.debug("TTS interrupted")

    def reset_interrupt(self):
        """Reset interrupt flag for next synthesis."""
        self._interrupted = False

    @property
    def is_ready(self) -> bool:
        return self._is_ready

    @staticmethod
    async def _mock_stream(text: str) -> AsyncIterator[bytes]:
        """Mock TTS stream for development without API key."""
        logger.debug(f"[Mock TTS]: {text}")
        await asyncio.sleep(0.1)
        # Return a minimal valid MP3 header to avoid downstream errors
        yield b"\xff\xfb\x90\x00" + b"\x00" * 100


# ─── Filler Phrases (Latency Masking) ─────────────────────────────────────────

FILLER_PHRASES = {
    "thinking": [
        "One moment.",
        "Let me look into that.",
        "Just a moment.",
        "Sure, let me check.",
    ],
    "booking": [
        "Let me pull up the schedule.",
        "One moment while I check availability.",
        "Let me look at those open slots.",
    ],
    "processing": [
        "One moment.",
        "Just a second.",
        "Let me take care of that.",
    ],
}


def get_filler_phrase(context: str = "thinking") -> str:
    """Get a filler phrase to mask LLM latency."""
    import random
    phrases = FILLER_PHRASES.get(context, FILLER_PHRASES["thinking"])
    return random.choice(phrases)
