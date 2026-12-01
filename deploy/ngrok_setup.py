"""
MediCall — ngrok Tunnel Configuration
Sets up a secure public tunnel for hackathon demo.
Exposes both FastAPI backend (8000) and Streamlit frontend (8501).
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger
from typing import Optional

load_dotenv()


# ─── ngrok Setup ──────────────────────────────────────────────────────────────

def setup_ngrok_tunnel(
    backend_port: int = 8000,
    frontend_port: int = 8501,
    auth_token: Optional[str] = None,
) -> dict:
    """
    Set up ngrok tunnels using the Python SDK.
    Returns dict with public URLs.
    """
    token = auth_token or os.environ.get("NGROK_AUTHTOKEN", "")
    if not token or token == "your_ngrok_authtoken_here":
        logger.error("NGROK_AUTHTOKEN not set in .env")
        return {}

    try:
        import ngrok

        ngrok.set_auth_token(token)

        # Backend tunnel (FastAPI + WebSocket)
        backend_listener = ngrok.forward(
            backend_port,
            authtoken=token,
        )
        backend_url = backend_listener.url()
        logger.info(f"Backend tunnel: {backend_url}")

        # Frontend tunnel (Streamlit)
        frontend_listener = ngrok.forward(
            frontend_port,
            authtoken=token,
        )
        frontend_url = frontend_listener.url()
        logger.info(f"Frontend tunnel: {frontend_url}")

        urls = {
            "backend_url": backend_url,
            "frontend_url": frontend_url,
            "ws_url": backend_url.replace("https://", "wss://").replace("http://", "ws://"),
        }

        # Save URLs for frontend to use
        _save_tunnel_config(urls)
        _print_demo_info(urls)

        return urls

    except ImportError:
        logger.error("ngrok Python SDK not installed. Run: pip install ngrok")
        return _fallback_ngrok_cli(backend_port, frontend_port, token)
    except Exception as e:
        logger.error(f"ngrok setup failed: {e}")
        return {}


def _fallback_ngrok_cli(backend_port: int, frontend_port: int, token: str) -> dict:
    """Fallback to ngrok CLI if Python SDK fails."""
    try:
        # Try ngrok CLI
        result = subprocess.run(
            ["ngrok", "version"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise FileNotFoundError("ngrok CLI not found")

        # Set auth token
        subprocess.run(
            ["ngrok", "config", "add-authtoken", token],
            check=True,
            capture_output=True,
        )

        # Start ngrok in background (for backend)
        ngrok_proc = subprocess.Popen(
            ["ngrok", "http", str(backend_port), "--log=stdout"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        time.sleep(3)  # Wait for tunnel

        # Get public URL from ngrok API
        import urllib.request
        with urllib.request.urlopen("http://localhost:4040/api/tunnels") as response:
            tunnels = json.loads(response.read())

        for tunnel in tunnels.get("tunnels", []):
            if str(backend_port) in tunnel.get("config", {}).get("addr", ""):
                backend_url = tunnel["public_url"]
                urls = {
                    "backend_url": backend_url,
                    "frontend_url": f"http://localhost:{frontend_port}",
                    "ws_url": backend_url.replace("https://", "wss://").replace("http://", "ws://"),
                }
                _save_tunnel_config(urls)
                _print_demo_info(urls)
                return urls

    except Exception as e:
        logger.error(f"ngrok CLI fallback failed: {e}")

    return {}


def _save_tunnel_config(urls: dict):
    """Save tunnel URLs to a config file for the frontend to read."""
    config_path = Path("deploy/tunnel_config.json")
    config_path.parent.mkdir(exist_ok=True)
    with open(config_path, "w") as f:
        json.dump(urls, f, indent=2)
    logger.info(f"Tunnel config saved to {config_path}")


def _print_demo_info(urls: dict):
    """Print demo access information."""
    print("\n" + "=" * 60)
    print("🏥 MEDICALL DEMO — PUBLIC URLs")
    print("=" * 60)
    print(f"\n🌐 Frontend (Streamlit):")
    print(f"   {urls.get('frontend_url', 'Not available')}")
    print(f"\n⚙️  Backend (FastAPI):")
    print(f"   {urls.get('backend_url', 'Not available')}")
    print(f"\n📡 WebSocket:")
    print(f"   {urls.get('ws_url', 'Not available')}")
    print("\n📋 Share the Frontend URL with judges!")
    print("=" * 60 + "\n")


# ─── Health Check ─────────────────────────────────────────────────────────────

def check_services() -> dict:
    """Check if all services are running."""
    import urllib.request

    status = {
        "backend": False,
        "frontend": False,
        "ngrok": False,
    }

    # Check backend
    try:
        with urllib.request.urlopen("http://localhost:8000/", timeout=3) as r:
            status["backend"] = r.status == 200
    except Exception:
        pass

    # Check frontend
    try:
        with urllib.request.urlopen("http://localhost:8501/", timeout=3) as r:
            status["frontend"] = r.status == 200
    except Exception:
        pass

    # Check ngrok
    try:
        with urllib.request.urlopen("http://localhost:4040/api/tunnels", timeout=3) as r:
            status["ngrok"] = r.status == 200
    except Exception:
        pass

    return status


# ─── Full Deploy Script ────────────────────────────────────────────────────────

def start_all_services(auto_ngrok: bool = True):
    """
    Start all MediCall services:
    1. FastAPI backend
    2. Streamlit frontend
    3. ngrok tunnel
    """
    print("\n🚀 Starting MediCall services...\n")

    # Start backend
    print("1. Starting FastAPI backend (port 8000)...")
    backend_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host", "0.0.0.0",
            "--port", "8000",
            "--log-level", "info",
        ],
        cwd=str(Path(__file__).parent.parent),
    )
    time.sleep(5)
    print("   Backend started!")

    # Start frontend
    print("2. Starting Streamlit frontend (port 8501)...")
    frontend_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "frontend/app.py",
            "--server.port", "8501",
            "--server.headless", "true",
        ],
        cwd=str(Path(__file__).parent.parent),
    )
    time.sleep(5)
    print("   Frontend started!")

    # Check services
    status = check_services()
    print(f"\n📊 Service Status:")
    for svc, running in status.items():
        icon = "✅" if running else "❌"
        print(f"   {icon} {svc.capitalize()}: {'Running' if running else 'Not running'}")

    # Start ngrok
    if auto_ngrok:
        print("\n3. Setting up ngrok tunnel...")
        urls = setup_ngrok_tunnel()
        if not urls:
            print("   ⚠️  ngrok not available. Demo accessible at:")
            print("   Frontend: http://localhost:8501")
            print("   Backend:  http://localhost:8000")
    else:
        print("\n   Skipping ngrok (use --ngrok flag to enable)")
        print("   Frontend: http://localhost:8501")

    print("\n✅ MediCall is ready for demo!")
    print("\nPress Ctrl+C to stop all services.\n")

    try:
        # Keep running
        while True:
            time.sleep(10)
            # Check if processes are still running
            if backend_proc.poll() is not None:
                logger.warning("Backend process stopped unexpectedly!")
            if frontend_proc.poll() is not None:
                logger.warning("Frontend process stopped unexpectedly!")
    except KeyboardInterrupt:
        print("\nShutting down...")
        backend_proc.terminate()
        frontend_proc.terminate()
        print("All services stopped.")



# ─── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="MediCall Deployment Setup")
    parser.add_argument("--tunnel-only", action="store_true", help="Set up ngrok tunnel only")
    parser.add_argument("--check", action="store_true", help="Check service status only")
    parser.add_argument("--no-ngrok", action="store_true", help="Start services without ngrok")
    args = parser.parse_args()

    if args.check:
        status = check_services()
        print(json.dumps(status, indent=2))
    elif args.tunnel_only:
        urls = setup_ngrok_tunnel()
        print(json.dumps(urls, indent=2))
    else:
        start_all_services(auto_ngrok=not args.no_ngrok)
