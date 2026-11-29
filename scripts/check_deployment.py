"""Warm the demo and verify its public liveness endpoint; no credentials or writes."""

import argparse
import json
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default="https://lexflow-v6t1.onrender.com")
    args = parser.parse_args()
    url = urlsplit(args.url)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.query:
        parser.error("Supply an HTTPS site URL without credentials or a query string.")
    base = args.url.rstrip("/")
    try:
        with urlopen(base + "/", timeout=90) as page:
            if page.status != 200:
                raise ValueError
        with urlopen(base + "/health", timeout=30) as health:
            if health.status != 200 or json.load(health) != {"status": "ok"}:
                raise ValueError
    except (URLError, OSError, ValueError):
        parser.exit(1, "Deployment liveness check failed. Check Render status/logs and retry.\n")
    print("Landing page and /health passed. Verify sign-in and a case workflow next.")
    print("/health is liveness only; it does not establish Supabase database readiness.")


if __name__ == "__main__":
    main()
