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
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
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



@app.get("/phone/{session_id}", response_class=HTMLResponse)
async def phone_page(session_id: str, patient_id: str = "anonymous"):
    """
    Serve the phone-call UI as a full HTML page.
    Runs in the backend's origin so WebSocket + getUserMedia work.
    """
    host = os.environ.get("APP_HOST", "localhost")
    port = os.environ.get("APP_PORT", "8000")
    backend_http = f"http://{host}:{port}" if host != "0.0.0.0" else f"http://localhost:{port}"
    ws_url = backend_http.replace("http://", "ws://").replace("https://", "wss://")

    return _build_phone_html(session_id, patient_id, backend_http, ws_url)


def _build_phone_html(session_id: str, patient_id: str, backend_http: str, ws_url: str) -> str:
    """Build the full phone-call HTML page."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>MediCall — Call</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
*,*::before,*::after {{ box-sizing:border-box; }}
html,body {{ margin:0; padding:0; background:#f5f5f5; font-family:'Inter',sans-serif; color:#111; }}
@keyframes orbPulse {{
  0%,100% {{ transform:scale(1); }}
  50%     {{ transform:scale(1.08); }}
}}
@keyframes ringPing {{
  0%   {{ transform:scale(1); opacity:0.6; }}
  100% {{ transform:scale(1.6); opacity:0; }}
}}
@keyframes slideIn {{ from {{ opacity:0; transform:translateY(-10px); }} to {{ opacity:1; transform:translateY(0); }} }}
</style>
</head>
<body>
<div id="phone-root" style="font-family:'Inter',sans-serif;max-width:580px;margin:0 auto;padding:16px;">

<!-- ══ IDLE SCREEN ══════════════════════════════════════════════════════════ -->
<div id="scr-idle" style="
    border-radius:20px; background:#fff; border:1px solid #e0e0e0;
    padding:48px 32px; text-align:center;">
  <div style="width:76px;height:76px;border-radius:50%;background:#111;
       display:inline-flex;align-items:center;justify-content:center;
       font-size:24px;font-weight:800;color:#fff;margin-bottom:20px;">M</div>
  <div style="font-size:1.5em;font-weight:700;color:#111;margin-bottom:8px;">MediCall</div>
  <div style="font-size:0.86em;color:#999;margin-bottom:28px;line-height:1.6;">
    Autonomous medical appointment scheduling.<br>
    The agent greets you immediately on connection.
  </div>
  <div style="margin-bottom:20px;">
    <input id="pt-name-input" type="text" placeholder="Your name (optional)"
      value="{patient_id if patient_id != 'anonymous' else ''}"
      style="border:1px solid #ddd;border-radius:8px;padding:10px 14px;
             font-size:0.88em;font-family:Inter,sans-serif;width:220px;
             outline:none;color:#111;background:#fafafa;"
      onkeydown="if(event.key==='Enter') startCall()"/>
  </div>
  <button onclick="startCall()" id="btn-start-call" style="
      display:inline-flex;align-items:center;gap:10px;
      background:#111;color:#fff;border:none;border-radius:50px;
      padding:15px 36px;font-size:1em;font-weight:600;cursor:pointer;
      box-shadow:0 6px 20px rgba(0,0,0,0.2);transition:opacity 0.2s;">
    <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" fill="white" viewBox="0 0 24 24">
      <path d="M6.6 10.8c1.4 2.8 3.8 5.1 6.6 6.6l2.2-2.2c.3-.3.7-.4 1-.2
               1.1.4 2.3.6 3.6.6.6 0 1 .4 1 1V20c0 .6-.4 1-1 1C8.6 21 3 15.4 3 8.5
               c0-.6.4-1 1-1h3.5c.6 0 1 .4 1 1 0 1.3.2 2.5.6 3.6.1.3 0 .7-.2 1L6.6 10.8z"/>
    </svg>
    Connect to MediCall
  </button>
  <div style="margin-top:16px;font-size:0.75em;color:#ccc;">
    Allow microphone access when prompted
  </div>
</div>

<!-- ══ IN-CALL SCREEN ═══════════════════════════════════════════════════════ -->
<div id="scr-call" style="display:none;
    border-radius:20px; background:#0a0a0a; border:1px solid #1a1a1a;
    padding:26px 24px; text-align:center; position:relative;">

  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:22px;">
    <div style="font-size:0.68em;font-weight:600;color:#444;letter-spacing:0.1em;text-transform:uppercase;">
      MediCall
    </div>
    <div id="call-timer" style="
        font-size:0.88em;font-weight:600;color:#555;font-variant-numeric:tabular-nums;">
      0:00
    </div>
    <div id="state-badge" style="
        font-size:0.65em;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;
        padding:4px 12px;border-radius:20px;background:#1a1a1a;color:#555;">
      Connecting
    </div>
  </div>

  <div style="position:relative;width:120px;height:120px;margin:0 auto 18px;">
    <div id="ring-outer" style="
        position:absolute;inset:0;border-radius:50%;
        border:2px solid #222;transition:all 0.5s;"></div>
    <div id="ring-inner" style="
        position:absolute;inset:10px;border-radius:50%;
        border:1px solid #1a1a1a;transition:all 0.5s;"></div>
    <div id="orb" style="
        position:absolute;inset:18px;border-radius:50%;
        background:linear-gradient(135deg,#181818,#242424);
        display:flex;align-items:center;justify-content:center;
        font-size:20px;font-weight:800;color:#444;
        transition:all 0.5s;">M</div>
  </div>

  <div style="font-size:0.82em;font-weight:600;color:#555;margin-bottom:3px;">MediCall AI</div>
  <div id="agent-sub" style="font-size:0.72em;color:#333;margin-bottom:18px;">Connecting…</div>

  <canvas id="viz-canvas" width="320" height="36" style="
      display:block;margin:0 auto 18px;border-radius:4px;opacity:0.9;"></canvas>

  <div id="transcript-outer" style="
      min-height:80px;max-height:130px;overflow-y:auto;
      text-align:left;padding:10px 14px;
      background:#111;border-radius:10px;margin-bottom:20px;
      scrollbar-width:thin;scrollbar-color:#333 transparent;">
    <div id="transcript-inner" style="font-size:0.79em;color:#444;font-style:italic;">
      Establishing connection…
    </div>
  </div>

  <div id="apt-cards-live" style="margin:0 0 16px;text-align:left;"></div>

  <button onclick="endCall()" style="
      width:62px;height:62px;border-radius:50%;
      background:#b91c1c;border:none;cursor:pointer;
      display:inline-flex;align-items:center;justify-content:center;
      box-shadow:0 4px 18px rgba(185,28,28,0.45);transition:opacity 0.2s;">
    <svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" fill="white"
         viewBox="0 0 24 24" style="transform:rotate(135deg)">
      <path d="M6.6 10.8c1.4 2.8 3.8 5.1 6.6 6.6l2.2-2.2c.3-.3.7-.4 1-.2
               1.1.4 2.3.6 3.6.6.6 0 1 .4 1 1V20c0 .6-.4 1-1 1C8.6 21 3 15.4 3 8.5
               c0-.6.4-1 1-1h3.5c.6 0 1 .4 1 1 0 1.3.2 2.5.6 3.6.1.3 0 .7-.2 1L6.6 10.8z"/>
    </svg>
  </button>
  <div style="font-size:0.68em;color:#333;margin-top:6px;letter-spacing:0.05em;">END CALL</div>
</div>

<!-- ══ POST-CALL SCREEN ══════════════════════════════════════════════════════ -->
<div id="scr-ended" style="display:none;
    border-radius:20px;background:#f8f8f8;border:1px solid #e0e0e0;
    padding:32px 24px;text-align:center;">
  <div style="display:flex;align-items:center;justify-content:center;gap:8px;margin-bottom:4px;">
    <div style="width:28px;height:28px;border-radius:50%;background:#111;
         display:inline-flex;align-items:center;justify-content:center;
         font-size:13px;color:#fff;font-weight:800;">M</div>
    <span style="font-size:0.88em;font-weight:700;color:#111;">MediCall</span>
  </div>
  <div id="ended-dur"   style="font-size:0.78em;color:#aaa;margin-bottom:2px;"></div>
  <div id="ended-turns" style="font-size:0.75em;color:#ccc;margin-bottom:20px;"></div>
  <div id="apt-cards-ended"></div>
  <div id="no-apt-msg" style="font-size:0.84em;color:#bbb;margin-bottom:24px;">
    No appointments were booked this call.
  </div>
  <button onclick="resetIdle()" style="
      background:#111;color:#fff;border:none;border-radius:50px;
      padding:12px 28px;font-size:0.88em;font-weight:600;cursor:pointer;
      box-shadow:0 4px 14px rgba(0,0,0,0.15);">
    Start New Call
  </button>
</div>

</div><!-- phone-root -->

<script>
(function() {{
  const WS_URL      = '{ws_url}/ws/{session_id}';
  const SESSION_ID  = '{session_id}';
  const BACKEND_HTTP = '{backend_http}';

  const scrIdle    = document.getElementById('scr-idle');
  const scrCall    = document.getElementById('scr-call');
  const scrEnded   = document.getElementById('scr-ended');
  const badgeEl    = document.getElementById('state-badge');
  const agentSubEl = document.getElementById('agent-sub');
  const timerEl    = document.getElementById('call-timer');
  const txInner    = document.getElementById('transcript-inner');
  const txOuter    = document.getElementById('transcript-outer');
  const orbEl      = document.getElementById('orb');
  const ringOuter  = document.getElementById('ring-outer');
  const ringInner  = document.getElementById('ring-inner');
  const canvas     = document.getElementById('viz-canvas');
  const ctx2d      = canvas.getContext('2d');

  let ws            = null;
  let audioCtx      = null;
  let micStream     = null;
  let processor     = null;
  let analyser      = null;
  let pbCtx         = null;
  let nextPlayTime  = 0;
  let activeSrcs    = [];
  let mp3Buf        = new Uint8Array(0);
  const MIN_PLAY    = 8192;
  let agentSpeaking = false;
  let callStart     = null;
  let timerIv       = null;
  let vizRaf        = null;
  let txLog         = [];
  let browserSTT    = null;
  let lastAgentText = '';
  let ttsTimer      = null;
  let sttPaused     = false;   // true while agent is speaking — blocks STT restart
  let lastSentText  = '';      // debounce: skip if same text sent within 3s
  let lastSentTime  = 0;
  const USE_BROWSER_STT = !!(window.SpeechRecognition || window.webkitSpeechRecognition);

  function show(id) {{
    scrIdle.style.display  = id === 'idle'  ? 'block' : 'none';
    scrCall.style.display  = id === 'call'  ? 'block' : 'none';
    scrEnded.style.display = id === 'ended' ? 'block' : 'none';
  }}

  function startTimer() {{
    callStart = Date.now();
    timerIv = setInterval(() => {{
      const s = Math.floor((Date.now() - callStart) / 1000);
      timerEl.textContent = Math.floor(s/60) + ':' + String(s%60).padStart(2,'0');
    }}, 500);
  }}

  function setCallState(state) {{
    const CFG = {{
      connecting:  {{ badge:'Connecting',  bc:'#1a1a1a', fc:'#555',    orb:'#111',    oc:'#444',    sub:'Connecting to MediCall…',      ring:'#222' }},
      ready:       {{ badge:'Listening',   bc:'#0d2b1a', fc:'#4ade80', orb:'#0a1f12', oc:'#4ade80', sub:'Listening — speak naturally',    ring:'#4ade80' }},
      listening:   {{ badge:'Listening',   bc:'#0d2b1a', fc:'#4ade80', orb:'#0a1f12', oc:'#4ade80', sub:'Listening — speak naturally',    ring:'#4ade80' }},
      processing:  {{ badge:'Processing',  bc:'#1c1500', fc:'#fbbf24', orb:'#1a1200', oc:'#fbbf24', sub:'Processing your request…',      ring:'#fbbf24' }},
      speaking:    {{ badge:'Speaking',    bc:'#0f1829', fc:'#93c5fd', orb:'#0d1a30', oc:'#93c5fd', sub:'Speaking — interrupt anytime',  ring:'#93c5fd' }},
      interrupted: {{ badge:'Interrupted', bc:'#1c0900', fc:'#fb923c', orb:'#1a0800', oc:'#fb923c', sub:'Interrupted — resuming…',       ring:'#fb923c' }},
    }};
    const c = CFG[state] || CFG.connecting;
    badgeEl.textContent        = c.badge;
    badgeEl.style.background   = c.bc;
    badgeEl.style.color        = c.fc;
    agentSubEl.textContent     = c.sub;
    orbEl.style.background     = 'linear-gradient(135deg,' + c.orb + ',' + c.orb + 'cc)';
    orbEl.style.color          = c.oc;
    ringOuter.style.borderColor = c.ring;
    ringOuter.style.boxShadow  = '0 0 18px ' + c.ring + '44';
    ringInner.style.borderColor = c.ring + '66';
    agentSpeaking = (state === 'speaking');
    if (state === 'speaking') {{
      orbEl.style.animation = 'orbPulse 1.4s ease-in-out infinite';
    }} else {{
      orbEl.style.animation = 'none';
    }}
  }}

  function addTx(role, text, partial) {{
    if (partial) {{
      txInner.innerHTML =
        '<span style="color:#444;font-style:italic;">' + escHtml(text) + '\\u2026</span>';
      return;
    }}
    txLog.push({{ role, text }});
    const colors = {{ user:'#aaa', agent:'#93c5fd' }};
    const labels = {{ user:'YOU', agent:'MEDICALL' }};
    let html = '';
    txLog.slice(-10).forEach(m => {{
      html += '<div style="margin-bottom:7px;">'
            + '<span style="font-size:0.72em;font-weight:700;color:'
            + (colors[m.role]||'#aaa') + ';margin-right:6px;">'
            + (labels[m.role]||m.role)
            + '</span><span style="color:#ccc;">' + escHtml(m.text) + '</span></div>';
    }});
    txInner.innerHTML = html;
    txInner.style.fontStyle = 'normal';
    txOuter.scrollTop = txOuter.scrollHeight;
  }}

  function escHtml(s) {{
    return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  }}

  async function fetchAndRenderApts() {{
    try {{
      const r = await fetch(BACKEND_HTTP + '/appointments/' + SESSION_ID);
      if (!r.ok) return;
      const data = await r.json();
      renderAptCards(data.appointments || []);
    }} catch(e) {{}}
  }}

  function renderAptCards(apts) {{
    const el      = document.getElementById('apt-cards-live');
    const elEnded = document.getElementById('apt-cards-ended');
    if (!apts.length) return;
    let html = '<div style="font-size:0.62em;font-weight:700;letter-spacing:0.1em;'
             + 'text-transform:uppercase;color:#444;margin-bottom:8px;">Booked</div>';
    apts.forEach(a => {{
      const id     = a.appointment_id || a.id || '—';
      const doc    = a.doctor || a.doctor_name || '—';
      const date   = a.date || '—';
      const time   = a.time || '—';
      const reason = a.reason || '';
      html += '<div style="background:#0f1a0f;border:1px solid #1a3d1a;border-radius:10px;'
            + 'padding:12px 14px;margin-bottom:8px;animation:slideIn 0.4s ease;">'
            + '<div style="font-size:0.62em;color:#4ade8066;letter-spacing:0.1em;'
            + 'text-transform:uppercase;margin-bottom:4px;">Confirmed · ' + escHtml(id) + '</div>'
            + '<div style="font-size:0.92em;font-weight:700;color:#4ade80;">' + escHtml(doc) + '</div>'
            + '<div style="font-size:0.78em;color:#6b9f6b;margin-top:3px;">'
            + escHtml(date) + ' &nbsp;·&nbsp; ' + escHtml(time) + '</div>'
            + (reason ? '<div style="font-size:0.72em;color:#4a7a4a;margin-top:2px;font-style:italic;">'
                      + escHtml(reason) + '</div>' : '')
            + '</div>';
    }});
    if (el) el.innerHTML = html;
    if (elEnded) {{
      const noAptMsg = document.getElementById('no-apt-msg');
      if (!apts.length) {{
        elEnded.innerHTML = '';
        if (noAptMsg) noAptMsg.style.display = 'block';
        return;
      }}
      if (noAptMsg) noAptMsg.style.display = 'none';

      const now = new Date();
      const issuedAt = now.toLocaleDateString('en-US', {{month:'short',day:'numeric',year:'numeric'}})
                     + ' at ' + now.toLocaleTimeString('en-US', {{hour:'numeric',minute:'2-digit'}});

      let html2 = '';
      apts.forEach((a, idx) => {{
        const id     = a.appointment_id || a.id || '—';
        const doc    = a.doctor || a.doctor_name || '—';
        const date   = a.date  || '—';
        const time   = a.time  || '—';
        const reason = a.reason || 'Medical appointment';
        const pat    = a.patient_name || '';

        html2 +=
          '<div style="background:#fff;border:1px solid #d0d0d0;border-radius:14px;'
        + 'overflow:hidden;margin-bottom:16px;text-align:left;'
        + 'box-shadow:0 2px 12px rgba(0,0,0,0.06);animation:slideIn 0.45s ease;">'

        + '<div style="background:#111;padding:14px 18px;display:flex;'
        + 'align-items:center;justify-content:space-between;">'
        + '<div style="display:flex;align-items:center;gap:8px;">'
        + '<div style="width:20px;height:20px;border-radius:50%;background:#4ade80;'
        + 'display:flex;align-items:center;justify-content:center;font-size:11px;'
        + 'font-weight:800;color:#0a2a0a;">✓</div>'
        + '<span style="font-size:0.82em;font-weight:700;color:#fff;letter-spacing:0.03em;">'
        + 'Appointment Confirmed</span>'
        + '</div>'
        + '<span style="font-size:0.65em;color:#555;font-weight:600;">'
        + 'RECEIPT ' + (idx+1) + '</span>'
        + '</div>'

        + '<div style="background:#f9f9f9;border-bottom:1px dashed #e0e0e0;'
        + 'padding:10px 18px;display:flex;align-items:center;justify-content:space-between;">'
        + '<span style="font-size:0.65em;font-weight:700;color:#aaa;letter-spacing:0.12em;'
        + 'text-transform:uppercase;">Appointment ID</span>'
        + '<span style="font-size:0.82em;font-weight:800;color:#111;'
        + 'font-family:monospace;letter-spacing:0.08em;">' + escHtml(id) + '</span>'
        + '</div>'

        + '<div style="padding:16px 18px;">'
        + _receiptRow('Doctor',   doc)
        + _receiptRow('Date',     date)
        + _receiptRow('Time',     time)
        + _receiptRow('Reason',   reason)
        + (pat ? _receiptRow('Patient', pat) : '')
        + '<div style="border-top:1px dashed #e8e8e8;margin:14px 0 12px;"></div>'
        + '<div style="display:flex;align-items:center;justify-content:space-between;">'
        + '<span style="font-size:0.68em;color:#bbb;">Issued ' + issuedAt + '</span>'
        + '</div>'
        + '</div>'
        + '</div>';
      }});
      elEnded.innerHTML = html2;
    }}
  }}

  function _receiptRow(label, value) {{
    return '<div style="display:flex;justify-content:space-between;align-items:baseline;'
         + 'padding:5px 0;border-bottom:1px solid #f5f5f5;">'
         + '<span style="font-size:0.72em;font-weight:600;color:#aaa;'
         + 'text-transform:uppercase;letter-spacing:0.06em;">' + label + '</span>'
         + '<span style="font-size:0.84em;font-weight:600;color:#111;text-align:right;'
         + 'max-width:60%;">' + escHtml(value) + '</span>'
         + '</div>';
  }}

  function accum(bytes) {{
    const m = new Uint8Array(mp3Buf.length + bytes.length);
    m.set(mp3Buf); m.set(bytes, mp3Buf.length); mp3Buf = m;
    if (mp3Buf.length >= MIN_PLAY) {{ const b = mp3Buf; mp3Buf = new Uint8Array(0); schedulePlay(b); }}
  }}

  async function schedulePlay(bytes) {{
    if (!pbCtx) {{ pbCtx = new AudioContext(); nextPlayTime = 0; }}
    try {{
      const ab  = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
      const buf = await pbCtx.decodeAudioData(ab);
      const src = pbCtx.createBufferSource();
      src.buffer = buf; src.connect(pbCtx.destination);
      const when = Math.max(pbCtx.currentTime + 0.02, nextPlayTime);
      src.start(when); nextPlayTime = when + buf.duration;
      activeSrcs.push(src);
      src.onended = () => {{ activeSrcs = activeSrcs.filter(x => x !== src); }};
    }} catch(e) {{ console.warn('Audio decode:', e.message); }}
  }}

  function clearAudio() {{
    nextPlayTime = 0; mp3Buf = new Uint8Array(0);
    activeSrcs.forEach(s => {{ try {{ s.stop(); }} catch(_) {{}} }});
    activeSrcs = [];
  }}

  async function startMic() {{
    audioCtx  = new AudioContext({{ sampleRate: 16000 }});
    micStream = await navigator.mediaDevices.getUserMedia({{
      audio: {{ channelCount: 1, echoCancellation: true, noiseSuppression: true }}
    }});
    const src = audioCtx.createMediaStreamSource(micStream);
    analyser  = audioCtx.createAnalyser();
    analyser.fftSize = 128;
    processor = audioCtx.createScriptProcessor(4096, 1, 1);

    processor.onaudioprocess = (e) => {{
      const f32 = e.inputBuffer.getChannelData(0);

      if (agentSpeaking) {{
        let energy = 0;
        for (let i = 0; i < f32.length; i++) energy += Math.abs(f32[i]);
        if (energy / f32.length > 0.018) {{
          if (ws && ws.readyState === 1) ws.send(JSON.stringify({{ type: 'interrupt' }}));
          clearAudio();
          if ('speechSynthesis' in window) window.speechSynthesis.cancel();
          agentSpeaking = false;
          setCallState('interrupted');
          setTimeout(() => {{ setCallState('listening'); resumeSTT(); }}, 500);
        }}
      }}

      // Only send binary PCM to Deepgram when browser STT is unavailable
      if (!USE_BROWSER_STT && ws && ws.readyState === 1) {{
        const i16 = new Int16Array(f32.length);
        for (let i = 0; i < f32.length; i++)
          i16[i] = Math.max(-32768, Math.min(32767, f32[i] * 32768));
        ws.send(i16.buffer);
      }}
    }};

    src.connect(analyser);
    analyser.connect(processor);
    processor.connect(audioCtx.destination);
    drawViz();
  }}

  function stopMic() {{
    if (vizRaf)   {{ cancelAnimationFrame(vizRaf); vizRaf = null; }}
    if (processor) {{ processor.disconnect(); processor = null; }}
    if (micStream) {{ micStream.getTracks().forEach(t => t.stop()); micStream = null; }}
    if (audioCtx)  {{ audioCtx.close().catch(()=>{{}}); audioCtx = null; analyser = null; }}
    ctx2d.clearRect(0, 0, canvas.width, canvas.height);
  }}

  function drawViz() {{
    vizRaf = requestAnimationFrame(drawViz);
    ctx2d.clearRect(0, 0, canvas.width, canvas.height);
    if (!analyser) return;
    const data = new Uint8Array(analyser.frequencyBinCount);
    analyser.getByteFrequencyData(data);
    const bars  = 48;
    const bw    = canvas.width / bars;
    const step  = Math.floor(data.length / bars);
    for (let i = 0; i < bars; i++) {{
      const v = data[i * step] / 255;
      const h = Math.max(2, v * canvas.height);
      const y = (canvas.height - h) / 2;
      ctx2d.fillStyle = v > 0.55 ? '#4ade80' : v > 0.25 ? '#777' : '#2a2a2a';
      ctx2d.beginPath();
      ctx2d.roundRect(i * bw + 1, y, bw - 2, h, 2);
      ctx2d.fill();
    }}
  }}

  function connectWS() {{
    const PATIENT = document.getElementById('pt-name-input')?.value?.trim() || 'anonymous';
    ws = new WebSocket(WS_URL);

    ws.onopen = () => {{
      ws.send(JSON.stringify({{ type: 'init', patient_id: PATIENT }}));
    }};

    ws.onmessage = (evt) => {{
      const d = JSON.parse(evt.data);
      switch (d.type) {{

        case 'ready':
          setCallState('listening');
          addTx('agent', 'Connected — starting session…', false);
          startMic().catch(err => addTx('agent', 'Mic error: ' + err.message, false));
          startBrowserSTT();
          break;

        case 'ping':
          ws.send(JSON.stringify({{ type: 'pong' }}));
          break;

        case 'transcript':
          if (d.text) addTx('user', d.text, !d.is_final);
          break;

        case 'agent_response':
          if (d.text) {{
            addTx('agent', d.text, false);
            lastAgentText = d.text;
            // Auto-fallback: if no audio/tts_fallback arrives in 1.5s, speak via browser
            if (ttsTimer) clearTimeout(ttsTimer);
            ttsTimer = setTimeout(() => {{
              if (lastAgentText && 'speechSynthesis' in window) {{
                doTtsFallback(lastAgentText);
                lastAgentText = '';
              }}
            }}, 1500);
          }}
          fetchAndRenderApts();
          break;

        case 'tts_fallback':
          if (ttsTimer) {{ clearTimeout(ttsTimer); ttsTimer = null; }}
          lastAgentText = '';
          if (d.text) doTtsFallback(d.text);
          break;

        case 'state':
          setCallState(d.state);
          break;

        case 'audio':
          if (ttsTimer) {{ clearTimeout(ttsTimer); ttsTimer = null; }}
          lastAgentText = '';
          accum(new Uint8Array(d.data));
          break;

        case 'latency':
          if (mp3Buf.length > 0) {{ schedulePlay(mp3Buf); mp3Buf = new Uint8Array(0); }}
          break;

        case 'error':
          addTx('agent', 'Error: ' + d.message, false);
          break;
      }}
    }};

    ws.onerror = () => {{
      addTx('agent', 'Connection error — is the backend running on port 8000?', false);
    }};

    ws.onclose = () => {{ stopMic(); stopBrowserSTT(); }};
  }}

  window.startCall = function() {{
    show('call');
    setCallState('connecting');
    startTimer();
    connectWS();
  }};

  window.endCall = function() {{
    if (ws) {{ ws.send(JSON.stringify({{ type: 'end_session' }})); ws.close(); }}
    clearInterval(timerIv);
    stopMic();
    clearAudio();
    const dur    = callStart ? Math.floor((Date.now() - callStart) / 1000) : 0;
    const turns  = txLog.filter(m => m.role === 'user').length;
    document.getElementById('ended-dur').textContent   =
      'Duration: ' + Math.floor(dur/60) + ':' + String(dur%60).padStart(2,'0');
    document.getElementById('ended-turns').textContent =
      turns + ' exchange' + (turns !== 1 ? 's' : '') + ' completed';
    show('ended');
    fetchAndRenderApts();
  }};

  window.resetIdle = function() {{
    txLog = []; show('idle');
  }};

  // ── Browser STT — single instance, pause/resume around agent speech ──────
  function _makeSR() {{
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return null;
    const r          = new SR();
    r.continuous     = true;
    r.interimResults = true;
    r.lang           = 'en-US';
    r.maxAlternatives = 1;

    r.onresult = (e) => {{
      if (sttPaused) return;            // agent is speaking — discard
      let interim = '', final_text = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {{
        const t = e.results[i][0].transcript;
        e.results[i].isFinal ? (final_text += t) : (interim += t);
      }}
      if (interim) addTx('user', interim, true);
      if (final_text.trim()) {{
        const txt = final_text.trim();
        const now = Date.now();
        // Debounce: skip if identical text sent within 3 seconds
        if (txt === lastSentText && now - lastSentTime < 3000) return;
        lastSentText = txt; lastSentTime = now;
        addTx('user', txt, false);
        if (ws && ws.readyState === 1)
          ws.send(JSON.stringify({{ type: 'text_input', text: txt }}));
      }}
    }};
    r.onerror = (e) => {{
      if (e.error === 'no-speech' || e.error === 'aborted') return;
      setTimeout(() => {{ if (!sttPaused && browserSTT) try {{ browserSTT.start(); }} catch(_) {{}} }}, 300);
    }};
    r.onend = () => {{
      // Auto-restart unless paused (agent speaking) or call ended
      if (!sttPaused && scrCall.style.display !== 'none' && browserSTT)
        try {{ browserSTT.start(); }} catch(_) {{}}
    }};
    return r;
  }}

  function startBrowserSTT() {{
    if (!USE_BROWSER_STT || browserSTT) return;   // only one instance ever
    sttPaused  = false;
    browserSTT = _makeSR();
    if (browserSTT) try {{ browserSTT.start(); }} catch(_) {{}}
  }}

  function pauseSTT() {{
    sttPaused = true;                             // discard results while agent speaks
  }}

  function resumeSTT() {{
    if (!USE_BROWSER_STT) return;
    sttPaused = false;
    if (!browserSTT) {{
      browserSTT = _makeSR();
    }}
    if (browserSTT) try {{ browserSTT.start(); }} catch(_) {{}}
  }}

  function stopBrowserSTT() {{
    sttPaused = true;
    if (browserSTT) {{ try {{ browserSTT.abort(); }} catch(_) {{}} browserSTT = null; }}
  }}

  // ── Browser TTS (agent voice output) ─────────────────────────────────────
  function doTtsFallback(text) {{
    if (!text || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    pauseSTT();                          // stop listening while agent speaks

    function _speak(voices) {{
      const utt  = new SpeechSynthesisUtterance(text);
      utt.rate   = 0.92;
      utt.pitch  = 1.0;
      utt.volume = 1.0;
      const v = voices.find(v => /zira|samantha|karen|moira|aria|jenny|sonia/i.test(v.name))
             || voices.find(v => /en[-_]US/i.test(v.lang))
             || voices.find(v => /en/i.test(v.lang))
             || voices[0];
      if (v) utt.voice = v;

      utt.onstart = () => {{ setCallState('speaking'); agentSpeaking = true; }};
      utt.onend   = () => {{
        agentSpeaking = false;
        setCallState('listening');
        setTimeout(resumeSTT, 400);      // resume listening 400ms after agent stops
      }};
      utt.onerror = () => {{
        agentSpeaking = false;
        setCallState('listening');
        setTimeout(resumeSTT, 400);
      }};
      window.speechSynthesis.speak(utt);
      if (window.speechSynthesis.resume) window.speechSynthesis.resume();
    }}

    const voices = window.speechSynthesis.getVoices();
    if (voices.length > 0) {{
      _speak(voices);
    }} else {{
      window.speechSynthesis.onvoiceschanged = () => {{
        window.speechSynthesis.onvoiceschanged = null;
        _speak(window.speechSynthesis.getVoices());
      }};
    }}
  }}

}})();
</script>
</body>
</html>"""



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


@app.get("/appointments/{session_id}")
async def get_appointments(session_id: str):
    """Return appointments booked this session (from agent tool call log)."""
    pipeline = active_sessions.get(session_id)
    if pipeline and pipeline.agent:
        return {"appointments": pipeline.agent._appointments_made}
    agent = _text_agents.get(session_id)
    if agent:
        return {"appointments": agent._appointments_made}
    return {"appointments": []}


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
            audio_stream = el.text_to_speech.stream(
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

    # Track last final transcript to pair with agent_response in results store
    _ws_ctx: dict = {"last_transcript": ""}

    async def on_ws_transcript(text: str, is_final: bool):
        if is_final and text.strip():
            _ws_ctx["last_transcript"] = text
        await emit({"type": "transcript", "text": text, "is_final": is_final})

    async def on_ws_agent_response(text: str):
        # Store for Streamlit polling
        if session_id not in _voice_results:
            _voice_results[session_id] = []
        _voice_results[session_id].append({
            "transcript": _ws_ctx.get("last_transcript", ""),
            "response": text,
            "latency": {},
            "ts": time.time(),
        })
        _voice_results[session_id] = _voice_results[session_id][-50:]
        await emit({"type": "agent_response", "text": text})

    async def on_ws_latency(stats: dict):
        # Patch the last stored result with real latency
        if session_id in _voice_results and _voice_results[session_id]:
            _voice_results[session_id][-1]["latency"] = stats
        await emit({"type": "latency", "stats": stats})

    try:
        # Wait for init message
        init_data = await asyncio.wait_for(websocket.receive_json(), timeout=10.0)
        patient_id = init_data.get("patient_id", str(uuid.uuid4()))

        logger.info(f"Session init: {session_id}, patient: {patient_id}")

        # Create pipeline with event callbacks
        pipeline = await _create_session(
            session_id=session_id,
            patient_id=patient_id,
            on_transcript=lambda t, f: asyncio.create_task(on_ws_transcript(t, f)),
            on_agent_response=lambda t: asyncio.create_task(on_ws_agent_response(t)),
            on_audio_chunk=lambda c: asyncio.create_task(
                emit({"type": "tts_fallback", "text": c[len(b"\x00TTS_FALLBACK\x00"):].decode("utf-8", errors="replace")})
                if c[:len(b"\x00TTS_FALLBACK\x00")] == b"\x00TTS_FALLBACK\x00"
                else emit({"type": "audio", "data": list(c)})
            ),
            on_state_change=lambda s: asyncio.create_task(
                emit({"type": "state", "state": s})
            ),
            on_latency=lambda l: asyncio.create_task(on_ws_latency(l)),
        )

        await emit({"type": "ready", "session_id": session_id})

        # Agent speaks first — just like a real receptionist answering the phone
        asyncio.create_task(pipeline.speak_greeting())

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
