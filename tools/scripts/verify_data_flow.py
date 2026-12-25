"""Check that Simulator readings reach the API served through the frontend proxy."""
from datetime import datetime, timedelta, timezone
import json
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

BASE = "http://127.0.0.1:8080/api/v1"
DEVICES = ("A-01", "A-02", "B-01")
METRICS = ("power_kw", "energy_kwh")


def count(device, metric):
    now = datetime.now(timezone.utc)
    query = urlencode({
        "metric": metric,
        "start": (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    with urlopen(f"{BASE}/devices/{device}/readings?{query}", timeout=10) as response:
        return len(json.load(response)["data"])


def main():
    deadline = time.monotonic() + 30
    while True:
        counts = {(d, m): count(d, m) for d in DEVICES for m in METRICS}
        missing = [f"{d}/{m}" for (d, m), n in counts.items() if n < 1]
        if not missing:
            print(f"PASS: {sum(counts.values())} readings for 3 devices and 2 metrics.")
            return 0
        if time.monotonic() > deadline:
            print("FAIL: no readings for " + ", ".join(missing), file=sys.stderr)
            return 1
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
