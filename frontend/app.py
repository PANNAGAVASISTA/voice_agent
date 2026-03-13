"""
MediCall — Real-Time Voice Agent UI
Browser mic → Deepgram STT → Groq LLM → ElevenLabs TTS
Push-to-talk via MediaRecorder API (no demos, no mocks).
"""

import json
import time
import uuid

import requests
import streamlit as st
import streamlit.components.v1 as components

# ─── Page config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="MediCall",
    page_icon="+",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── CSS ──────────────────────────────────────────────────────────────────────

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

*, *::before, *::after { box-sizing: border-box; }
html, body, .stApp {
    background: #ffffff !important;
    font-family: 'Inter', sans-serif;
    color: #111;
}
#MainMenu, footer, header { visibility: hidden; }
.stDeployButton, [data-testid="stToolbar"] { display: none; }

/* Sidebar */
[data-testid="stSidebar"] {
    background: #111 !important;
    border-right: 1px solid #222;
}
[data-testid="stSidebar"] * { color: #e5e5e5 !important; }
[data-testid="stSidebar"] hr { border-color: #2a2a2a !important; }
[data-testid="stSidebar"] .stTextInput input {
    background: #1a1a1a !important;
    border: 1px solid #333 !important;
    color: #fff !important;
    border-radius: 6px;
}
[data-testid="stSidebar"] .stButton > button {
    background: #1a1a1a !important;
    border: 1px solid #333 !important;
    color: #ccc !important;
    border-radius: 6px;
    font-size: 0.82em;
    width: 100%;
    text-align: left;
    padding: 7px 12px;
}
[data-testid="stSidebar"] .stButton > button:hover {
    background: #2a2a2a !important;
    border-color: #555 !important;
    color: #fff !important;
}

/* Topbar */
.topbar {
    display: flex; align-items: center; justify-content: space-between;
    padding: 16px 28px; border-bottom: 1px solid #eee;
    background: #fff; position: sticky; top: 0; z-index: 100;
}
.topbar-left { display: flex; align-items: center; gap: 10px; }
.topbar-logo {
    width: 32px; height: 32px; background: #111; border-radius: 8px;
    display: flex; align-items: center; justify-content: center;
    font-size: 14px; font-weight: 800; color: #fff;
}
.topbar-title { font-size: 1.1em; font-weight: 700; color: #111; }
.topbar-sub { font-size: 0.75em; color: #999; margin-left: 2px; }
.topbar-right { display: flex; align-items: center; gap: 8px; font-size: 0.8em; color: #666; }
.dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.dot-on  { background: #111; }
.dot-off { background: #ccc; }

/* Stats bar */
.stats-bar {
    display: flex; border: 1px solid #eee; border-radius: 10px;
    overflow: hidden; background: #fafafa; margin: 16px 0;
}
.stat { flex: 1; padding: 13px 16px; border-right: 1px solid #eee; text-align: center; }
.stat:last-child { border-right: none; }
.stat-val { font-size: 1.1em; font-weight: 700; color: #111; }
.stat-lbl { font-size: 0.68em; color: #999; text-transform: uppercase; letter-spacing: 0.05em; margin-top: 2px; }
.stat-val.met { color: #111; }
.stat-val.miss { color: #888; }
.stat-val.na { color: #ccc; }

/* Chat */
.chat-area {
    min-height: 360px; max-height: 440px; overflow-y: auto;
    padding: 4px 0; margin-bottom: 16px;
}
.chat-empty {
    text-align: center; padding: 80px 20px; color: #ccc;
    font-size: 0.88em;
}
.chat-row-user  { display: flex; justify-content: flex-end; margin: 8px 0; }
.chat-row-agent { display: flex; justify-content: flex-start; margin: 8px 0; }
.bubble-user {
    background: #111; color: #fff;
    padding: 10px 15px; border-radius: 18px 18px 4px 18px;
    max-width: 70%; font-size: 0.9em; line-height: 1.55;
}
.bubble-agent {
    background: #f4f4f4; color: #111; border: 1px solid #e8e8e8;
    padding: 10px 15px; border-radius: 18px 18px 18px 4px;
    max-width: 70%; font-size: 0.9em; line-height: 1.55;
}
.bubble-meta { font-size: 0.68em; color: #bbb; margin-top: 3px; padding: 0 3px; }
.av { width: 26px; height: 26px; border-radius: 50%;
      display: flex; align-items: center; justify-content: center;
      font-size: 0.7em; font-weight: 700; flex-shrink: 0; margin-top: 2px; }
.av-a { background: #111; color: #fff; margin-right: 8px; }
.av-u { background: #e8e8e8; color: #555; margin-left: 8px; }

/* Section label */
.sec { font-size: 0.68em; font-weight: 600; letter-spacing: 0.1em;
       text-transform: uppercase; color: #aaa; margin: 20px 0 8px; }

/* Sidebar doc pill */
.doc-pill {
    display: flex; align-items: center; gap: 9px;
    padding: 7px 9px; border-radius: 7px; margin-bottom: 4px;
    background: #1a1a1a;
}
.doc-av {
    width: 24px; height: 24px; background: #333; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 0.68em; font-weight: 700; color: #e5e5e5; flex-shrink: 0;
}
.doc-name { font-size: 0.8em; font-weight: 600; }
.doc-spec { font-size: 0.7em; color: #777 !important; }
.sbl {
    font-size: 0.62em; font-weight: 600; letter-spacing: 0.1em;
    text-transform: uppercase; color: #555 !important;
    border-bottom: 1px solid #222; padding-bottom: 5px; margin: 18px 0 8px;
}

/* Input */
.stTextInput > div > div > input {
    border: 1px solid #e0e0e0 !important; border-radius: 8px !important;
    background: #fff !important; color: #111 !important;
    font-size: 0.9em !important; padding: 10px 14px !important;
    box-shadow: none !important;
}
.stTextInput > div > div > input:focus {
    border-color: #111 !important;
    box-shadow: 0 0 0 2px rgba(0,0,0,0.06) !important;
}
.stButton > button {
    background: #111 !important; color: #fff !important;
    border: none !important; border-radius: 8px !important;
    font-weight: 600 !important; font-size: 0.88em !important;
    padding: 10px 20px !important; transition: opacity 0.15s;
}
.stButton > button:hover { opacity: 0.82 !important; }
.stButton > button:disabled { background: #e0e0e0 !important; color: #aaa !important; }

/* scrollbar */
.chat-area::-webkit-scrollbar { width: 3px; }
.chat-area::-webkit-scrollbar-thumb { background: #ddd; border-radius: 3px; }

[data-testid="stExpander"] {
    border: 1px solid #eee !important; border-radius: 8px !important; background: #fafafa !important;
}
</style>
""", unsafe_allow_html=True)

# ─── Session state ─────────────────────────────────────────────────────────────

def init():
    defaults = {
        "session_id":   str(uuid.uuid4()),
        "patient_id":   "anonymous",
        "history":      [],
        "latency":      None,
        "backend_url":  "http://localhost:8000",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

init()

BACKEND = st.session_state.backend_url

# ─── Backend health ────────────────────────────────────────────────────────────

online = False
try:
    online = requests.get(f"{BACKEND}/", timeout=2).status_code == 200
except Exception:
    pass

# ─── Poll for new voice results (mic → backend → chat history) ─────────────────

if online:
    try:
        since = st.session_state.get("last_voice_check", 0.0)
        r = requests.get(
            f"{BACKEND}/results/{st.session_state.session_id}",
            params={"since": since},
            timeout=2,
        )
        if r.ok:
            for item in r.json().get("results", []):
                t = item.get("transcript", "").strip()
                a = item.get("response", "").strip()
                ts = item.get("ts", time.time())
                if t:
                    st.session_state.history.append(
                        {"role": "user", "text": t, "ts": ts}
                    )
                if a:
                    st.session_state.history.append(
                        {"role": "agent", "text": a, "ts": ts + 0.001}
                    )
                lat = item.get("latency", {}).get("total_ms")
                if lat:
                    st.session_state.latency = lat
            st.session_state.last_voice_check = time.time()
    except Exception:
        pass

# ─── Top bar ──────────────────────────────────────────────────────────────────

dot = "dot-on" if online else "dot-off"
label = "Online" if online else "Offline"
st.markdown(f"""
<div class="topbar">
  <div class="topbar-left">
    <div class="topbar-logo">M</div>
    <span class="topbar-title">MediCall</span>
    <span class="topbar-sub">/ Voice Agent</span>
  </div>
  <div class="topbar-right">
    <span class="dot {dot}"></span>{label}
  </div>
</div>
""", unsafe_allow_html=True)

# ─── Sidebar ──────────────────────────────────────────────────────────────────

DOCTORS = [
    ("Dr. Smith",    "General Practice", "S"),
    ("Dr. Johnson",  "Cardiology",       "J"),
    ("Dr. Williams", "Pediatrics",       "W"),
    ("Dr. Davis",    "Orthopedics",      "D"),
    ("Dr. Martinez", "Dermatology",      "M"),
]

with st.sidebar:
    st.markdown("""
    <div style="padding:22px 0 14px; border-bottom:1px solid #222;">
      <div style="font-size:1em; font-weight:700;">MediCall</div>
      <div style="font-size:0.72em; color:#666; margin-top:2px;">Autonomous Voice Scheduling</div>
    </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sbl">Patient</div>', unsafe_allow_html=True)
    name = st.text_input("Name", placeholder="Your name…",
                         label_visibility="collapsed", key="name_input")
    if name.strip():
        st.session_state.patient_id = name.strip().lower().replace(" ", "_")

    st.markdown('<div class="sbl">Connection</div>', unsafe_allow_html=True)
    new_url = st.text_input("URL", value=BACKEND,
                             label_visibility="collapsed", key="url_inp")
    if new_url != st.session_state.backend_url:
        st.session_state.backend_url = new_url
        st.rerun()

    st.markdown(f"""
    <div style="font-size:0.74em; color:{'#5a5' if online else '#777'};
         padding:5px 0; font-weight:500;">
        {'● Backend connected' if online else '○ Backend offline'}
    </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sbl">Doctors</div>', unsafe_allow_html=True)
    for n, sp, ini in DOCTORS:
        st.markdown(f"""
        <div class="doc-pill">
          <div class="doc-av">{ini}</div>
          <div>
            <div class="doc-name">{n}</div>
            <div class="doc-spec">{sp}</div>
          </div>
        </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sbl">Actions</div>', unsafe_allow_html=True)
    if st.button("Refresh Chat"):
        st.rerun()
    if st.button("Clear conversation"):
        st.session_state.history = []
        st.session_state.latency = None
        st.session_state.session_id = str(uuid.uuid4())
        st.session_state.last_voice_check = 0.0
        st.rerun()

# ─── Main layout ──────────────────────────────────────────────────────────────

left, right = st.columns([2, 1], gap="large")

with left:
    # Stats bar
    n  = len([m for m in st.session_state.history if m["role"] == "user"])
    lat = st.session_state.latency
    lat_str = f"{lat:.0f}ms" if lat else "—"
    lat_cls = ("met" if lat and lat < 400 else ("miss" if lat and lat >= 400 else "na"))
    tgt = ("Met ✓" if lat and lat < 400 else ("—" if not lat else "Missed"))
    tgt_cls = ("met" if tgt == "Met ✓" else ("miss" if tgt == "Missed" else "na"))

    st.markdown(f"""
    <div class="stats-bar">
      <div class="stat"><div class="stat-val">{n}</div><div class="stat-lbl">Turns</div></div>
      <div class="stat"><div class="stat-val {lat_cls}">{lat_str}</div><div class="stat-lbl">Latency</div></div>
      <div class="stat"><div class="stat-val {tgt_cls}">{tgt}</div><div class="stat-lbl">&lt;400ms</div></div>
      <div class="stat"><div class="stat-val">{'On' if online else 'Off'}</div><div class="stat-lbl">Backend</div></div>
    </div>""", unsafe_allow_html=True)

    # ── Voice recorder component ───────────────────────────────────────────────
    st.markdown('<div class="sec">Voice Input</div>', unsafe_allow_html=True)

    recorder_html = f"""
    <div id="recorder-ui" style="
        border:1px solid #e8e8e8; border-radius:12px;
        padding:24px; background:#fafafa; text-align:center; margin-bottom:8px;">

      <div id="status-msg" style="
          font-size:0.82em; color:#999; margin-bottom:16px; font-family:Inter,sans-serif;">
        Click the microphone to start recording
      </div>

      <button id="mic-btn" onclick="toggleRecording()" style="
          width:64px; height:64px; border-radius:50%;
          background:#111; border:none; cursor:pointer;
          display:inline-flex; align-items:center; justify-content:center;
          transition:all 0.2s; box-shadow:0 2px 8px rgba(0,0,0,0.15);">
        <svg id="mic-icon" xmlns="http://www.w3.org/2000/svg" width="26" height="26"
             fill="white" viewBox="0 0 24 24">
          <path d="M12 15c1.66 0 3-1.34 3-3V6c0-1.66-1.34-3-3-3S9 4.34 9 6v6c0 1.66 1.34 3 3 3z"/>
          <path d="M17 12c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-2.08
                   c3.39-.49 6-3.39 6-6.92h-2z"/>
        </svg>
      </button>

      <div id="wave-container" style="
          display:none; margin-top:16px; height:36px;
          align-items:center; justify-content:center; gap:3px;">
        {''.join(f'<div class="wave-bar" style="width:3px;background:#111;border-radius:3px;height:8px;animation:wave 0.8s ease-in-out {i*0.1:.1f}s infinite alternate;"></div>' for i in range(20))}
      </div>

      <div id="transcript-preview" style="
          margin-top:14px; font-size:0.84em; color:#555;
          font-family:Inter,sans-serif; min-height:20px; font-style:italic;">
      </div>
    </div>

    <style>
      @keyframes wave {{
        from {{ transform: scaleY(1); }}
        to   {{ transform: scaleY(4); }}
      }}
      #mic-btn.recording {{
        background: #333 !important;
        box-shadow: 0 0 0 6px rgba(0,0,0,0.1), 0 0 0 12px rgba(0,0,0,0.05) !important;
        animation: pulse-ring 1.2s ease-out infinite;
      }}
      @keyframes pulse-ring {{
        0%   {{ box-shadow: 0 0 0 0 rgba(0,0,0,0.25); }}
        70%  {{ box-shadow: 0 0 0 14px rgba(0,0,0,0); }}
        100% {{ box-shadow: 0 0 0 0 rgba(0,0,0,0); }}
      }}
    </style>

    <script>
      let mediaRecorder = null;
      let audioChunks   = [];
      let recording     = false;

      const btn       = document.getElementById('mic-btn');
      const statusMsg = document.getElementById('status-msg');
      const waveBox   = document.getElementById('wave-container');
      const preview   = document.getElementById('transcript-preview');

      function setStatus(msg, color) {{
        statusMsg.textContent = msg;
        statusMsg.style.color = color || '#999';
      }}

      async function toggleRecording() {{
        if (!recording) {{
          // ── Start recording ──────────────────────────────────────────────
          try {{
            const stream = await navigator.mediaDevices.getUserMedia({{ audio: true }});
            const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
                             ? 'audio/webm;codecs=opus'
                             : 'audio/webm';

            mediaRecorder = new MediaRecorder(stream, {{ mimeType }});
            audioChunks   = [];

            mediaRecorder.ondataavailable = e => {{
              if (e.data.size > 0) audioChunks.push(e.data);
            }};

            mediaRecorder.onstop = async () => {{
              const blob = new Blob(audioChunks, {{ type: mimeType }});
              stream.getTracks().forEach(t => t.stop());
              await sendAudio(blob);
            }};

            mediaRecorder.start(250);  // collect chunks every 250ms
            recording = true;
            btn.classList.add('recording');
            waveBox.style.display = 'flex';
            setStatus('Recording… click again to send', '#111');
          }} catch(err) {{
            setStatus('Microphone access denied: ' + err.message, '#c00');
          }}
        }} else {{
          // ── Stop and send ────────────────────────────────────────────────
          recording = false;
          btn.classList.remove('recording');
          waveBox.style.display = 'none';
          setStatus('Processing…', '#666');
          if (mediaRecorder && mediaRecorder.state !== 'inactive') {{
            mediaRecorder.stop();
          }}
        }}
      }}

      async function sendAudio(blob) {{
        preview.textContent = '';
        setStatus('Sending to server…', '#666');

        const formData = new FormData();
        formData.append('audio', blob, 'recording.webm');
        formData.append('session_id', '{st.session_state.session_id}');
        formData.append('patient_id', '{st.session_state.patient_id}');

        try {{
          const res  = await fetch('{BACKEND}/voice', {{ method:'POST', body:formData }});
          const data = await res.json();

          if (data.error) {{
            setStatus('Error: ' + data.error, '#c00');
            return;
          }}

          // Show transcript preview
          if (data.transcript) {{
            preview.textContent = '"' + data.transcript + '"';
          }}

          // Play TTS audio
          if (data.audio_b64) {{
            const audioBytes = Uint8Array.from(atob(data.audio_b64), c => c.charCodeAt(0));
            const audioBlob  = new Blob([audioBytes], {{ type: 'audio/mpeg' }});
            const audioUrl   = URL.createObjectURL(audioBlob);
            const audio      = new Audio(audioUrl);
            audio.play().catch(e => console.warn('Autoplay blocked:', e));
          }}

          // Update latency display
          const lat = data.latency || {{}};
          const total = lat.total_ms || 0;
          setStatus(
            'Done  ·  STT ' + (lat.stt_ms||0) + 'ms  ·  LLM ' +
            (lat.llm_ms||0) + 'ms  ·  TTS ' + (lat.tts_ms||0) + 'ms', '#555'
          );

          // Send result back to Streamlit via query param hack
          const url = new URL(window.location.href);
          url.searchParams.set('_voice_result', JSON.stringify({{
            transcript: data.transcript,
            response:   data.response,
            total_ms:   total,
          }}));
          // Use postMessage to communicate with parent frame
          window.parent.postMessage({{
            type:       'voice_result',
            transcript: data.transcript,
            response:   data.response,
            total_ms:   total,
          }}, '*');

        }} catch(err) {{
          setStatus('Connection error: ' + err.message, '#c00');
        }}
      }}
    </script>
    """

    components.html(recorder_html, height=220, scrolling=False)

    # Text input fallback
    st.markdown('<div class="sec">Text Input</div>', unsafe_allow_html=True)
    c1, c2 = st.columns([5, 1])
    with c1:
        user_text = st.text_input(
            "msg", placeholder="Type a message…",
            key="txt_in", label_visibility="collapsed"
        )
    with c2:
        send = st.button("Send")

    if not online:
        st.markdown("""
        <div style="margin-top:8px;padding:10px 14px;background:#fafafa;
             border:1px solid #eee;border-radius:8px;font-size:0.8em;color:#888;">
          Start the backend first:
          <code style="background:#f0f0f0;padding:2px 6px;border-radius:4px;color:#333;">
            python -m uvicorn backend.main:app --port 8000
          </code>
        </div>""", unsafe_allow_html=True)

    # Handle text send
    if send and user_text.strip():
        with st.spinner(""):
            try:
                r = requests.post(
                    f"{BACKEND}/text",
                    json={
                        "text": user_text.strip(),
                        "session_id": st.session_state.session_id,
                        "patient_id": st.session_state.patient_id,
                    },
                    timeout=30,
                )
                if r.status_code == 200:
                    d = r.json()
                    st.session_state.history.append(
                        {"role": "user",  "text": user_text.strip(), "ts": time.time()}
                    )
                    resp = d.get("agent_response", "")
                    if resp:
                        st.session_state.history.append(
                            {"role": "agent", "text": resp, "ts": time.time()}
                        )
                    lat = d.get("latency_stats", {}).get("llm_ms")
                    if lat:
                        st.session_state.latency = lat
            except Exception as e:
                st.error(str(e))
        st.rerun()

    # Conversation
    st.markdown('<div class="sec">Conversation</div>', unsafe_allow_html=True)

    if not st.session_state.history:
        st.markdown("""
        <div class="chat-area">
          <div class="chat-empty">
            Speak into the microphone or type a message to begin
          </div>
        </div>""", unsafe_allow_html=True)
    else:
        rows = ""
        for m in st.session_state.history[-30:]:
            txt = m["text"].replace("<", "&lt;").replace(">", "&gt;")
            ts  = time.strftime("%H:%M", time.localtime(m.get("ts", 0)))
            if m["role"] == "user":
                rows += f"""
                <div class="chat-row-user">
                  <div>
                    <div class="bubble-user">{txt}</div>
                    <div class="bubble-meta" style="text-align:right">You · {ts}</div>
                  </div>
                  <div class="av av-u">U</div>
                </div>"""
            else:
                rows += f"""
                <div class="chat-row-agent">
                  <div class="av av-a">M</div>
                  <div>
                    <div class="bubble-agent">{txt}</div>
                    <div class="bubble-meta">MediCall · {ts}</div>
                  </div>
                </div>"""
        st.markdown(f'<div class="chat-area">{rows}</div>', unsafe_allow_html=True)

with right:
    st.markdown('<div class="sec">How It Works</div>', unsafe_allow_html=True)
    st.markdown("""
    <div style="font-size:0.83em;color:#555;line-height:1.8;
         padding:14px;background:#fafafa;border:1px solid #eee;
         border-radius:10px;margin-bottom:14px;">
      <b style="color:#111;">1. Allow microphone</b> when prompted<br>
      <b style="color:#111;">2. Click mic button</b> and speak naturally<br>
      <b style="color:#111;">3. Click again</b> to stop and send<br>
      <b style="color:#111;">4. Agent responds</b> with voice + text<br>
      <b style="color:#111;">5. Or type below</b> for text-only mode
    </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sec">Pipeline</div>', unsafe_allow_html=True)
    steps = [
        ("Mic",      "Browser MediaRecorder"),
        ("STT",      "Deepgram Nova-2"),
        ("LLM",      "Groq LLaMA-3.3-70B"),
        ("TTS",      "ElevenLabs Turbo v2"),
        ("Memory",   "SQLite + ChromaDB"),
    ]
    for step, detail in steps:
        st.markdown(f"""
        <div style="display:flex;justify-content:space-between;align-items:center;
             padding:9px 12px;border-bottom:1px solid #f0f0f0;font-size:0.82em;">
          <span style="font-weight:600;color:#111;">{step}</span>
          <span style="color:#888;">{detail}</span>
        </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sec">Targets</div>', unsafe_allow_html=True)
    for lbl, val in [("TTFA","< 400ms"),("WER","< 15%"),("Barge-in","> 90%"),("GPA","> 0.8")]:
        st.markdown(f"""
        <div style="display:flex;justify-content:space-between;
             padding:8px 12px;border-bottom:1px solid #f0f0f0;font-size:0.82em;">
          <span style="color:#888;">{lbl}</span>
          <span style="font-weight:600;color:#111;">{val}</span>
        </div>""", unsafe_allow_html=True)

    with st.expander("Session"):
        st.markdown(f"""
        <div style="font-size:0.76em;color:#666;line-height:2;">
          <b>Session</b><br>
          <span style="font-family:monospace;color:#333;">{st.session_state.session_id[:18]}…</span><br>
          <b>Patient</b><br>
          <span style="font-family:monospace;color:#333;">{st.session_state.patient_id}</span>
        </div>""", unsafe_allow_html=True)
