# MediCall Voice Agent

Autonomous medical appointment scheduling voice agent built in 24 hours.

## Quick Start

### 1. Setup Environment

```bash
python -m venv venv
venv\Scripts\activate      # Windows
source venv/bin/activate   # macOS/Linux

pip install -r requirements.txt
```

### 2. Configure API Keys

Copy `.env` and fill in your keys:
```
GROQ_API_KEY=...
DEEPGRAM_API_KEY=...
ELEVENLABS_API_KEY=...
NGROK_AUTHTOKEN=...
```

### 3. Run the Agent

```bash
# Terminal 1: Start backend
python -m uvicorn backend.main:app --reload --port 8000

# Terminal 2: Start frontend
streamlit run frontend/app.py

# Open browser: http://localhost:8501
```

### 4. Test without API keys

```bash
python -m uvicorn backend.main:app --reload
# Then use the Streamlit text input or:
curl -X POST http://localhost:8000/text \
  -H "Content-Type: application/json" \
  -d '{"text": "Book an appointment with Dr. Smith"}'
```

## Architecture

```
Browser Mic → WebSocket → Deepgram STT → Groq LLM → ElevenLabs TTS → Browser
                              ↓                ↓
                          Silero VAD     ChromaDB RAG
                                              ↓
                                         SQLite Memory
```

## Evaluation

```bash
# Run automated tests
python evaluation/test_pipeline.py

# Run golden path demo
python evaluation/golden_path.py

# Generate synthetic data
python data/synthetic_data_gen.py
```

## Deploy with ngrok

```bash
python deploy/ngrok_setup.py
```

## Targets

| Metric | Target |
|--------|--------|
| TTFA | < 400ms |
| WER | < 15% |
| Barge-in Recovery | > 90% |
| Agent GPA | > 0.8 |
