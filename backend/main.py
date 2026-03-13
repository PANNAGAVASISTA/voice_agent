"""
MediCall — FastAPI + WebSocket Server
Main entry point for the voice agent backend.

Endpoints:
  GET  /          — Health check
  GET  /status    — Pipeline status + latency stats
  WS   /ws/{session_id} — WebSocket voice pipeline
  POST /text      — Text-only interface (for testing)
  GET  /sessions  — Active sessions
"""

import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from typing import Optional

import base64
import io
import time

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from loguru import logger

from backend.pipeline import MediCallPipeline, PipelineState
from backend.rag import get_rag_system

# Load environment variables
load_dotenv()

# ─── App Initialization ───────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize global resources on startup."""
    logger.info("Starting MediCall Voice Agent Server")

    # Pre-load RAG system (takes ~5s first time for embedding model)
    logger.info("Loading RAG system...")
    try:
        rag = get_rag_system()
        logger.info(f"RAG ready with {rag._collection.count() if rag._collection else 0} documents")
    except Exception as e:
        logger.error(f"RAG initialization failed: {e}")

    yield

    # Cleanup
    logger.info("Shutting down MediCall server")
    for session_id in list(active_sessions.keys()):
        pipeline = active_sessions.get(session_id)
        if pipeline:
            await pipeline.disconnect()


app = FastAPI(
    title="MediCall Voice Agent",
    description="Autonomous medical appointment scheduling via voice",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS for browser WebSocket/fetch
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Active sessions registry
active_sessions: dict[str, MediCallPipeline] = {}

# Text-mode agent registry (for /text endpoint — no audio pipeline)
_text_agents: dict = {}

# Event queues for each session (sends events to frontend)
session_event_queues: dict[str, asyncio.Queue] = {}

# Voice results store — lets Streamlit poll for mic results without postMessage hacks
_voice_results: dict[str, list] = {}  # session_id → [{transcript, response, latency, ts}]


# ─── REST Endpoints ────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "service": "MediCall Voice Agent",
        "status": "online",
        "version": "1.0.0",
        "active_sessions": len(active_sessions),
    }


@app.get("/status")
async def status():
    sessions_info = []
    for sid, pipeline in active_sessions.items():
        sessions_info.append({
            "session_id": sid,
            "state": pipeline.state,
            "latency_stats": pipeline.get_latency_stats(),
        })
    return {
        "status": "online",
        "active_sessions": len(active_sessions),
        "sessions": sessions_info,
    }


@app.get("/sessions")
async def list_sessions():
    return {"sessions": list(active_sessions.keys())}


@app.get("/results/{session_id}")
async def get_voice_results(session_id: str, since: float = 0.0):
    """
    Return new voice results for a session since a given timestamp.
    Streamlit polls this after voice input to sync chat history.
    """
    results = _voice_results.get(session_id, [])
    new = [r for r in results if r["ts"] > since]
    return {"results": new}


@app.post("/text")
async def text_input(body: dict):
    """
    Text-only interface for testing the agent without audio.
    Calls the LLM agent directly — no audio pipeline needed.
    Body: {"text": "...", "session_id": "...", "patient_id": "..."}
    """
    text = body.get("text", "").strip()
    session_id = body.get("session_id", str(uuid.uuid4()))
    patient_id = body.get("patient_id", "test_patient")

    if not text:
        return JSONResponse({"error": "text field required"}, status_code=400)

    import time
    from backend.agent import MediCallAgent
    from backend.rag import get_rag_system
    from backend.memory import get_memory_store

    # Reuse or create an agent for this session
    if session_id not in _text_agents:
        rag = get_rag_system()
        memory = await get_memory_store()
        agent = MediCallAgent(
            groq_api_key=os.environ.get("GROQ_API_KEY"),
            rag_system=rag,
            memory_store=memory,
        )
        agent.initialize(patient_id=patient_id)
        _text_agents[session_id] = agent

    agent = _text_agents[session_id]

    start = time.time()
    response_chunks = []
    async for chunk in agent.generate_response(text, stream=False):
        response_chunks.append(chunk)
    latency_ms = (time.time() - start) * 1000

    return {
        "session_id": session_id,
        "user_text": text,
        "agent_response": "".join(response_chunks),
        "latency_stats": {"llm_ms": latency_ms},
    }


@app.post("/voice")
async def voice_input(
    audio: UploadFile = File(...),
    session_id: str = Form(default=""),
    patient_id: str = Form(default="anonymous"),
):
    """
    Full real-time voice pipeline:
    1. Receive audio from browser mic (webm/ogg/wav)
    2. Transcribe with Deepgram
    3. Generate response with Groq LLM
    4. Synthesize TTS with ElevenLabs
    Returns: {transcript, response, audio_b64, latency}
    """
    from backend.agent import MediCallAgent
    from backend.rag import get_rag_system
    from backend.memory import get_memory_store

    pipeline_start = time.time()
    sid = session_id or str(uuid.uuid4())

    # ── 1. Read audio bytes ──────────────────────────────────────────────────
    audio_bytes = await audio.read()
    if not audio_bytes:
        return JSONResponse({"error": "Empty audio"}, status_code=400)

    logger.info(f"Voice input: {len(audio_bytes)} bytes, content_type={audio.content_type}")

    # ── 2. Deepgram STT ───────────────────────────────────────────────────────
    transcript = ""
    stt_ms = 0
    deepgram_key = os.environ.get("DEEPGRAM_API_KEY", "")

    if deepgram_key and deepgram_key != "your_deepgram_api_key_here":
        try:
            from deepgram import AsyncDeepgramClient
            stt_start = time.time()
            dg = AsyncDeepgramClient(api_key=deepgram_key)
            result = await dg.listen.v1.media.transcribe_file(
                request=audio_bytes,
                model="nova-2",
                language="en-US",
                smart_format=True,
                punctuate=True,
            )
            stt_ms = (time.time() - stt_start) * 1000
            transcript = result.results.channels[0].alternatives[0].transcript
            logger.info(f"Deepgram transcript: '{transcript}' ({stt_ms:.0f}ms)")
        except Exception as e:
            logger.error(f"Deepgram STT failed: {e}")
            return JSONResponse({"error": f"STT failed: {e}"}, status_code=500)
    else:
        return JSONResponse({"error": "Deepgram API key not configured"}, status_code=400)

    if not transcript.strip():
        return JSONResponse({"transcript": "", "response": "", "audio_b64": "", "latency": {}})

    # ── 3. Groq LLM ───────────────────────────────────────────────────────────
    if sid not in _text_agents:
        rag = get_rag_system()
        memory = await get_memory_store()
        agent = MediCallAgent(
            groq_api_key=os.environ.get("GROQ_API_KEY"),
            rag_system=rag,
            memory_store=memory,
        )
        agent.initialize(patient_id=patient_id)
        _text_agents[sid] = agent

    agent = _text_agents[sid]
    llm_start = time.time()
    response_chunks = []
    async for chunk in agent.generate_response(transcript, stream=False):
        response_chunks.append(chunk)
    response_text = "".join(response_chunks)
    llm_ms = (time.time() - llm_start) * 1000
    logger.info(f"LLM response: '{response_text[:80]}...' ({llm_ms:.0f}ms)")

    # ── 4. ElevenLabs TTS ─────────────────────────────────────────────────────
    audio_b64 = ""
    tts_ms = 0
    elevenlabs_key = os.environ.get("ELEVENLABS_API_KEY", "")

    if elevenlabs_key and elevenlabs_key != "your_elevenlabs_api_key_here":
        try:
            from elevenlabs import AsyncElevenLabs, VoiceSettings
            tts_start = time.time()
            el = AsyncElevenLabs(api_key=elevenlabs_key)
            audio_stream = await el.text_to_speech.convert_as_stream(
                voice_id=os.environ.get("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
                text=response_text,
                model_id="eleven_turbo_v2",
                voice_settings=VoiceSettings(stability=0.4, similarity_boost=0.85, style=0.2),
                output_format="mp3_44100_128",
            )
            audio_bytes_out = b""
            async for chunk in audio_stream:
                if isinstance(chunk, bytes):
                    audio_bytes_out += chunk
            tts_ms = (time.time() - tts_start) * 1000
            audio_b64 = base64.b64encode(audio_bytes_out).decode()
            logger.info(f"TTS audio: {len(audio_bytes_out)} bytes ({tts_ms:.0f}ms)")
        except Exception as e:
            logger.warning(f"ElevenLabs TTS failed: {e}")

    total_ms = (time.time() - pipeline_start) * 1000
    latency_data = {
        "stt_ms": round(stt_ms),
        "llm_ms": round(llm_ms),
        "tts_ms": round(tts_ms),
        "total_ms": round(total_ms),
    }

    # Store result so Streamlit can poll and update chat history
    if sid not in _voice_results:
        _voice_results[sid] = []
    _voice_results[sid].append({
        "transcript": transcript,
        "response": response_text,
        "latency": latency_data,
        "ts": time.time(),
    })
    # Keep last 50 results per session
    _voice_results[sid] = _voice_results[sid][-50:]

    return {
        "transcript": transcript,
        "response": response_text,
        "audio_b64": audio_b64,
        "session_id": sid,
        "latency": latency_data,
    }


@app.delete("/sessions/{session_id}")
async def end_session(session_id: str):
    """End an active session."""
    if session_id not in active_sessions:
        return JSONResponse({"error": "Session not found"}, status_code=404)

    pipeline = active_sessions.pop(session_id)
    await pipeline.disconnect()

    if session_id in session_event_queues:
        del session_event_queues[session_id]

    return {"message": f"Session {session_id} ended"}


# ─── WebSocket Voice Pipeline ─────────────────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def websocket_voice(websocket: WebSocket, session_id: str):
    """
    WebSocket endpoint for real-time voice streaming.

    Protocol:
    - Client sends: binary audio frames (16-bit PCM, 16kHz, mono)
    - Client sends: JSON control messages {"type": "init", "patient_id": "..."}
    - Server sends: JSON events {"type": "transcript", "text": "...", "is_final": bool}
                                {"type": "agent_response", "text": "..."}
                                {"type": "audio", "data": <base64>}
                                {"type": "state", "state": "..."}
                                {"type": "latency", "stats": {...}}
                                {"type": "error", "message": "..."}
    """
    await websocket.accept()
    logger.info(f"WebSocket connected: {session_id}")

    patient_id = "anonymous"
    pipeline: Optional[MediCallPipeline] = None
    event_queue: asyncio.Queue = asyncio.Queue()
    session_event_queues[session_id] = event_queue

    # Event sender task
    async def send_events():
        while True:
            try:
                event = await asyncio.wait_for(event_queue.get(), timeout=30.0)
                if event is None:
                    break
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                # Heartbeat
                try:
                    await websocket.send_json({"type": "ping"})
                except Exception:
                    break
            except Exception as e:
                logger.error(f"Event send error: {e}")
                break

    sender_task = asyncio.create_task(send_events())

    async def emit(event: dict):
        await event_queue.put(event)

    try:
        # Wait for init message
        init_data = await asyncio.wait_for(websocket.receive_json(), timeout=10.0)
        patient_id = init_data.get("patient_id", str(uuid.uuid4()))

        logger.info(f"Session init: {session_id}, patient: {patient_id}")

        # Create pipeline with event callbacks
        pipeline = await _create_session(
            session_id=session_id,
            patient_id=patient_id,
            on_transcript=lambda t, f: asyncio.create_task(
                emit({"type": "transcript", "text": t, "is_final": f})
            ),
            on_agent_response=lambda t: asyncio.create_task(
                emit({"type": "agent_response", "text": t})
            ),
            on_audio_chunk=lambda c: asyncio.create_task(
                emit({"type": "audio", "data": list(c)})
            ),
            on_state_change=lambda s: asyncio.create_task(
                emit({"type": "state", "state": s})
            ),
            on_latency=lambda l: asyncio.create_task(
                emit({"type": "latency", "stats": l})
            ),
        )

        await emit({"type": "ready", "session_id": session_id})

        # Main receive loop
        while True:
            try:
                message = await asyncio.wait_for(
                    websocket.receive(),
                    timeout=60.0,
                )

                if "bytes" in message:
                    # Binary audio data
                    audio_data = message["bytes"]
                    await pipeline.process_audio(audio_data)

                elif "text" in message:
                    # JSON control message
                    try:
                        data = json.loads(message["text"])
                        msg_type = data.get("type", "")

                        if msg_type == "text_input":
                            # Text input for testing (no audio needed)
                            text = data.get("text", "")
                            if text:
                                await pipeline.inject_text(text)

                        elif msg_type == "interrupt":
                            if pipeline.tts:
                                pipeline.tts.interrupt()

                        elif msg_type == "end_session":
                            break

                        elif msg_type == "pong":
                            pass  # Heartbeat response

                    except json.JSONDecodeError:
                        pass

            except asyncio.TimeoutError:
                logger.warning(f"Session {session_id} timed out")
                break

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: {session_id}")
    except asyncio.TimeoutError:
        logger.warning(f"Session {session_id}: init timeout")
    except Exception as e:
        logger.error(f"WebSocket error for {session_id}: {e}")
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        # Cleanup
        sender_task.cancel()
        await event_queue.put(None)  # Signal sender to stop

        if session_id in active_sessions:
            pipeline = active_sessions.pop(session_id)
            if pipeline:
                await pipeline.disconnect()

        if session_id in session_event_queues:
            del session_event_queues[session_id]

        logger.info(f"Session {session_id} cleaned up")


# ─── Session Factory ───────────────────────────────────────────────────────────

async def _create_session(
    session_id: str,
    patient_id: str,
    **callbacks,
) -> MediCallPipeline:
    """Create and initialize a new pipeline session."""
    pipeline = MediCallPipeline(
        patient_id=patient_id,
        **callbacks,
    )
    await pipeline.initialize()
    active_sessions[session_id] = pipeline
    return pipeline


# ─── Entry Point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    host = os.environ.get("APP_HOST", "0.0.0.0")
    port = int(os.environ.get("APP_PORT", "8000"))
    log_level = os.environ.get("LOG_LEVEL", "info").lower()

    logger.info(f"Starting MediCall server on {host}:{port}")

    uvicorn.run(
        "backend.main:app",
        host=host,
        port=port,
        log_level=log_level,
        reload=False,
        ws_ping_interval=20,
        ws_ping_timeout=30,
    )
