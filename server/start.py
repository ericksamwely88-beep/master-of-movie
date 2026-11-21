#!/usr/bin/env python3
import os
import sys
from urllib.error import URLError
from urllib.request import urlopen
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
HEALTH_URL = "http://127.0.0.1:8000/api/health"


def api_is_running():
    try:
        with urlopen(HEALTH_URL, timeout=2) as response:
            return response.status == 200
    except (OSError, URLError):
        return False


def main():
    if api_is_running():
        print("Master of Movie API listening at http://127.0.0.1:8000 (already running)", flush=True)
        return

    os.chdir(ROOT)
    os.execv(sys.executable, [sys.executable, "-u", str(ROOT / "server" / "app.py")])


if __name__ == "__main__":
    main()
