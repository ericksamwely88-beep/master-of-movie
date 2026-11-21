#!/usr/bin/env python3
import time
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen


HEALTH_URL = "http://127.0.0.1:8000/api/health"
CUSTOMER_URL = "http://127.0.0.1:8000/frontend/movies.html"


def main():
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            with urlopen(HEALTH_URL, timeout=2) as response:
                if response.status == 200:
                    webbrowser.open(CUSTOMER_URL)
                    return
        except (OSError, URLError):
            time.sleep(0.5)
    raise SystemExit(f"Master of Movie API did not become available at {HEALTH_URL}")


if __name__ == "__main__":
    main()
