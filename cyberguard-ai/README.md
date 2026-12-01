# CyberGuard AI — Week 1–3 Foundational MVP

**An Evidence-Driven Autonomous Cybersecurity Investigation and Digital Forensics Framework**  
Mini-Project Work (BAI586) · Dept. of AIML, JNNCE

## Tech Stack
- **Frontend:** React (Vite + Tailwind CSS) with dark-mode SOC aesthetic (`#0B1120`, `#111827`, cyan/emerald accents, `JetBrains Mono`)
- **Backend:** FastAPI (Python) + SQLAlchemy ORM + PyJWT + Bcrypt
- **Database:** SQLite (`backend/data/cyberguard.db`, auto-created & auto-seeded on startup)

## Quick Start

### 1. Start FastAPI Backend
From `c:\Users\panna\voice_agent` (using the existing Python venv):
```powershell
cd cyberguard-ai\backend
..\..\venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
API docs available at `http://127.0.0.1:8000/docs`.

### 2. Start React Frontend
```powershell
cd cyberguard-ai\frontend
npm.cmd install
npm.cmd run dev
```
Open `http://localhost:5173`.

## Demo Role Accounts (One-Click Login Available)
| Role | Username | Password | Allowed Modules |
|---|---|---|---|
| Admin | `admin` | `admin123` | Full access + User & Role Management |
| Security Analyst | `analyst` | `analyst123` | Dashboard, Log Ingestion, Threat Detection & Timeline |
| Forensics Investigator | `investigator` | `investigator123` | Dashboard, Digital Evidence Vault, Incident Timeline |
| IT Manager | `manager` | `manager123` | Dashboard, Investigation Reports (PDF), AI Assistant |
