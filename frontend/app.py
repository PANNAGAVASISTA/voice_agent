"""
MediCall — Phone Call UI
Full-duplex WebSocket: agent speaks first, continuous listening, true barge-in.
Mic → 16kHz PCM → WebSocket → Deepgram STT → Groq LLM → ElevenLabs TTS → Browser audio
"""

import time
import uuid

import requests
import streamlit as st
import streamlit.components.v1 as components

# ─── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="MediCall",
    page_icon="+",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ─── CSS ───────────────────────────────────────────────────────────────────────

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
*, *::before, *::after { box-sizing: border-box; }
html, body, .stApp { background: #f5f5f5 !important; font-family: 'Inter', sans-serif; color: #111; }
#MainMenu, footer, header { visibility: hidden; }
.stDeployButton, [data-testid="stToolbar"] { display: none; }

[data-testid="stSidebar"] { background: #111 !important; border-right: 1px solid #222; }
[data-testid="stSidebar"] * { color: #e5e5e5 !important; }
[data-testid="stSidebar"] hr { border-color: #2a2a2a !important; }
[data-testid="stSidebar"] .stTextInput input {
    background: #1a1a1a !important; border: 1px solid #333 !important;
    color: #fff !important; border-radius: 6px;
}
[data-testid="stSidebar"] .stButton > button {
    background: #1a1a1a !important; border: 1px solid #333 !important;
    color: #ccc !important; border-radius: 6px;
    font-size: 0.82em; width: 100%; text-align: left; padding: 7px 12px;
}
[data-testid="stSidebar"] .stButton > button:hover {
    background: #2a2a2a !important; border-color: #555 !important; color: #fff !important;
}

.topbar {
    display: flex; align-items: center; justify-content: space-between;
    padding: 14px 24px; border-bottom: 1px solid #e0e0e0;
    background: #fff; position: sticky; top: 0; z-index: 100; margin-bottom: 24px;
}
.topbar-logo {
    width: 30px; height: 30px; background: #111; border-radius: 8px;
    display: flex; align-items: center; justify-content: center;
    font-size: 13px; font-weight: 800; color: #fff;
}

.sec {
    font-size: 0.68em; font-weight: 600; letter-spacing: 0.1em;
    text-transform: uppercase; color: #aaa; margin: 18px 0 8px;
}
.pipe-row {
    display: flex; justify-content: space-between; align-items: center;
    padding: 8px 0; border-bottom: 1px solid #f0f0f0; font-size: 0.82em;
}
.apt-card {
    border: 1.5px solid #111; border-radius: 14px; padding: 18px 22px;
    background: #fff; margin: 10px 0; animation: slideIn 0.4s ease;
}
@keyframes slideIn { from { opacity:0; transform:translateY(-10px); } to { opacity:1; transform:translateY(0); } }
.apt-id   { font-size: 0.68em; font-weight: 600; color: #aaa; letter-spacing: 0.1em; text-transform: uppercase; margin-bottom: 6px; }
.apt-doc  { font-size: 1.05em; font-weight: 700; color: #111; }
.apt-time { font-size: 0.85em; color: #555; margin-top: 4px; }
.apt-why  { font-size: 0.78em; color: #999; margin-top: 3px; font-style: italic; }
.apt-badge {
    display: inline-block; background: #111; color: #fff;
    font-size: 0.65em; font-weight: 700; padding: 4px 12px;
    border-radius: 20px; margin-top: 10px; letter-spacing: 0.05em;
}
.sbl {
    font-size: 0.62em; font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase;
    color: #555 !important; border-bottom: 1px solid #222; padding-bottom: 5px; margin: 18px 0 8px;
}
.doc-pill { display: flex; align-items: center; gap: 9px; padding: 7px 9px; border-radius: 7px; margin-bottom: 4px; background: #1a1a1a; }
.doc-av { width: 24px; height: 24px; background: #333; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 0.68em; font-weight: 700; color: #e5e5e5; flex-shrink: 0; }
.doc-name { font-size: 0.8em; font-weight: 600; }
.doc-spec { font-size: 0.7em; color: #777 !important; }
.stButton > button {
    background: #111 !important; color: #fff !important; border: none !important;
    border-radius: 8px !important; font-weight: 600 !important;
    font-size: 0.88em !important; padding: 10px 20px !important;
}
.stButton > button:hover { opacity: 0.8 !important; }
</style>
""", unsafe_allow_html=True)

# ─── Session state ─────────────────────────────────────────────────────────────

def _init():
    defaults = {
        "session_id":       str(uuid.uuid4()),
        "patient_id":       "anonymous",
        "history":          [],
        "latency":          None,
        "backend_url":      "http://localhost:8000",
        "last_voice_check": 0.0,
        "appointments":     [],
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init()

BACKEND = st.session_state.backend_url

# ─── Backend health ────────────────────────────────────────────────────────────

online = False
try:
    online = requests.get(f"{BACKEND}/", timeout=2).status_code == 200
except Exception:
    pass

# ─── Poll for new voice results → chat history ─────────────────────────────────

if online:
    try:
        since = st.session_state.get("last_voice_check", 0.0)
        r = requests.get(
            f"{BACKEND}/results/{st.session_state.session_id}",
            params={"since": since}, timeout=2,
        )
        if r.ok:
            for item in r.json().get("results", []):
                t  = item.get("transcript", "").strip()
                a  = item.get("response",   "").strip()
                ts = item.get("ts", time.time())
                if t:
                    st.session_state.history.append({"role": "user",  "text": t, "ts": ts})
                if a:
                    st.session_state.history.append({"role": "agent", "text": a, "ts": ts + 0.001})
                lat = item.get("latency", {}).get("total_ms")
                if lat:
                    st.session_state.latency = lat
        st.session_state.last_voice_check = time.time()
    except Exception:
        pass

# ─── Poll for booked appointments ─────────────────────────────────────────────

if online:
    try:
        r = requests.get(f"{BACKEND}/appointments/{st.session_state.session_id}", timeout=2)
        if r.ok:
            st.session_state.appointments = r.json().get("appointments", [])
    except Exception:
        pass

# ─── Top bar ──────────────────────────────────────────────────────────────────

dot_c = "#111" if online else "#bbb"
st.markdown(f"""
<div class="topbar">
  <div style="display:flex;align-items:center;gap:10px;">
    <div class="topbar-logo">M</div>
    <span style="font-size:1.05em;font-weight:700;color:#111;">MediCall</span>
    <span style="font-size:0.72em;color:#bbb;">/ Autonomous Voice Agent</span>
  </div>
  <div style="font-size:0.8em;color:{dot_c};">{'● Online' if online else '○ Offline'}</div>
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
    <div style="padding:18px 0 12px;border-bottom:1px solid #222;">
      <div style="font-size:1em;font-weight:700;">MediCall</div>
      <div style="font-size:0.7em;color:#666;margin-top:2px;">Autonomous Voice Scheduling</div>
    </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sbl">Patient</div>', unsafe_allow_html=True)
    name = st.text_input("Name", placeholder="Your name…",
                         label_visibility="collapsed", key="name_input")
    if name.strip():
        st.session_state.patient_id = name.strip().lower().replace(" ", "_")

    st.markdown('<div class="sbl">Doctors</div>', unsafe_allow_html=True)
    for n, sp, ini in DOCTORS:
        st.markdown(f"""
        <div class="doc-pill">
          <div class="doc-av">{ini}</div>
          <div><div class="doc-name">{n}</div><div class="doc-spec">{sp}</div></div>
        </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sbl">Actions</div>', unsafe_allow_html=True)
    if st.button("Refresh Chat"):
        st.rerun()
    if st.button("New Call"):
        st.session_state.history      = []
        st.session_state.latency      = None
        st.session_state.appointments = []
        st.session_state.session_id   = str(uuid.uuid4())
        st.session_state.last_voice_check = 0.0
        st.rerun()

# ─── Main layout ──────────────────────────────────────────────────────────────

col_phone, col_info = st.columns([3, 2], gap="large")

# ─── Phone call component ─────────────────────────────────────────────────────

with col_phone:

    # The phone-call UI is served by the FastAPI backend at /phone/{session_id}.
    # This avoids Streamlit's sandboxed srcdoc iframe which blocks getUserMedia
    # (microphone) and gives WebSocket a null origin.
    _sid = st.session_state.session_id
    _phone_url = f"{BACKEND}/phone/{_sid}"

    st.markdown(f"""
    <iframe
        src="{_phone_url}"
        style="width:100%;height:620px;border:none;border-radius:20px;background:#f5f5f5;"
        allow="microphone;autoplay"
        id="phone-iframe"
    ></iframe>
    """, unsafe_allow_html=True)




    # ── Appointment cards (Python-side) ─────────────────────────────────────────
    if st.session_state.appointments:
        st.markdown('<div class="sec">Appointments Booked This Session</div>',
                    unsafe_allow_html=True)
        for apt in st.session_state.appointments:
            apt_id = apt.get("appointment_id", apt.get("id", "—"))
            doctor = apt.get("doctor", apt.get("doctor_name", "—"))
            date   = apt.get("date", "—")
            apt_time = apt.get("time", "—")
            reason = apt.get("reason", "")
            st.markdown(f"""
            <div class="apt-card">
              <div class="apt-id">Confirmed · {apt_id}</div>
              <div class="apt-doc">{doctor}</div>
              <div class="apt-time">{date} &nbsp;·&nbsp; {apt_time}</div>
              {"<div class='apt-why'>" + reason + "</div>" if reason else ""}
              <span class="apt-badge">Booked</span>
            </div>""", unsafe_allow_html=True)

# ─── Right column: pipeline info + log ────────────────────────────────────────

with col_info:

    st.markdown('<div class="sec">Live Pipeline</div>', unsafe_allow_html=True)
    for label, detail in [
        ("Browser Mic", "Web Audio API → 16 kHz PCM"),
        ("WebSocket",   f"/ws/{st.session_state.session_id[:8]}…"),
        ("STT",         "Deepgram Nova-2 (streaming)"),
        ("VAD",         "Silero (server) + energy (client)"),
        ("LLM",         "Groq LLaMA-3.3-70B + RAG"),
        ("TTS",         "ElevenLabs Turbo v2 (chunked)"),
        ("Memory",      "SQLite episodic + ChromaDB RAG"),
    ]:
        st.markdown(f"""
        <div class="pipe-row">
          <span style="font-weight:600;color:#111;">{label}</span>
          <span style="color:#bbb;font-size:0.78em;">{detail}</span>
        </div>""", unsafe_allow_html=True)

    st.markdown('<div class="sec">Targets</div>', unsafe_allow_html=True)
    lat = st.session_state.latency
    for lbl, val, met in [
        ("TTFA",     "< 400 ms", lat and lat < 400),
        ("WER",      "< 15 %",   None),
        ("Barge-in", "> 90 %",   None),
        ("GPA",      "> 0.8",    None),
    ]:
        col = "#111" if met else ("#aaa" if met is None else "#666")
        tick = " ✓" if met else ""
        st.markdown(f"""
        <div class="pipe-row">
          <span style="color:#aaa;font-size:0.82em;">{lbl}</span>
          <span style="font-weight:700;color:{col};font-size:0.82em;">{val}{tick}</span>
        </div>""", unsafe_allow_html=True)

    if lat:
        lc = "#111" if lat < 400 else "#888"
        st.markdown(f"""
        <div style="padding:14px;background:#fff;border:1px solid #eee;
             border-radius:10px;margin-top:12px;text-align:center;">
          <div style="font-size:1.5em;font-weight:700;color:{lc};">{lat:.0f} ms</div>
          <div style="font-size:0.7em;color:#bbb;margin-top:2px;">Last total latency</div>
        </div>""", unsafe_allow_html=True)

    if st.session_state.history:
        st.markdown('<div class="sec">Conversation Log</div>', unsafe_allow_html=True)
        for m in st.session_state.history[-12:]:
            txt   = m["text"]
            short = txt[:90] + ("…" if len(txt) > 90 else "")
            lbl   = "You" if m["role"] == "user" else "Agent"
            c     = "#111" if m["role"] == "user" else "#555"
            st.markdown(f"""
            <div style="padding:6px 0;border-bottom:1px solid #f0f0f0;font-size:0.78em;">
              <span style="font-weight:600;color:{c};">{lbl}:</span>
              <span style="color:#888;margin-left:6px;">{short}</span>
            </div>""", unsafe_allow_html=True)
