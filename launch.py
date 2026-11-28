"""One-command local setup + launch. Python 3.10+ and Node 20+ required."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
FRONTEND = ROOT / "frontend"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
URL = "http://127.0.0.1:5173"


def run(args, *, cwd=ROOT):
    print(f"\n$ {' '.join(str(x) for x in args)}", flush=True)
    subprocess.run(args, cwd=cwd, check=True)


NPM = "npm.cmd" if os.name == "nt" else "npm"


def setup():
    if sys.version_info < (3, 10):
        raise RuntimeError("Python 3.10+ is required. Visit https://python.org/downloads/")
    if not shutil.which("npm") and not shutil.which("npm.cmd"):
        raise RuntimeError("Node.js 20+ and npm are required. Visit https://nodejs.org/")
    if not PYTHON.exists():
        print("Creating isolated Python environment...", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    run([str(PYTHON), "-m", "pip", "install", "-r", "backend/requirements.txt"])
    run([NPM, "install", "--no-audit", "--no-fund"], cwd=FRONTEND)


def wait_for_api(seconds=15):
    for _ in range(seconds * 2):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=0.4) as res:
                if res.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main():
    parser = argparse.ArgumentParser(description="Start AgentPulse full-stack AG-UI demo")
    parser.add_argument("--skip-install", action="store_true", help="Use existing .venv and frontend/node_modules")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    args = parser.parse_args()
    if not args.skip_install:
        setup()
    if not PYTHON.exists() or not (FRONTEND / "node_modules").exists():
        raise RuntimeError("Dependencies missing. Run 'python launch.py' without --skip-install.")

    print("\nLaunching backend at http://127.0.0.1:8000 ...", flush=True)
    api = subprocess.Popen([str(PYTHON), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"], cwd=ROOT)
    ui = None
    try:
        if not wait_for_api():
            raise RuntimeError("Backend did not start. Check the terminal for errors.")
        print("Launching frontend at " + URL + " ...", flush=True)
        ui = subprocess.Popen([NPM, "run", "dev"], cwd=FRONTEND)
        time.sleep(2)
        if not args.no_browser:
            webbrowser.open(URL)
        print("\nREADY: " + URL, flush=True)
        print("Press Ctrl+C to stop both servers.\n", flush=True)
        while True:
            if api.poll() is not None:
                raise RuntimeError("Backend exited unexpectedly.")
            if ui.poll() is not None:
                raise RuntimeError("Frontend exited unexpectedly.")
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping AgentPulse...", flush=True)
    finally:
        for proc in [ui, api]:
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(f"\nSETUP / LAUNCH ERROR: {error}", file=sys.stderr)
        sys.exit(1)
