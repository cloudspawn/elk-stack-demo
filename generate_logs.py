"""
Generates fake JSON logs simulating an HTTP API, written to logs/app.log.
Logstash picks them up, sends them to Elasticsearch, viewable in Kibana.

Usage:
    python generate_logs.py
    python generate_logs.py --n 200 --delay 0.05
"""

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

ENDPOINTS = [
    ("GET", "/items"),
    ("GET", "/items/{id}"),
    ("POST", "/items"),
    ("PATCH", "/items/{id}"),
    ("DELETE", "/items/{id}"),
]

# Weighted distribution: most requests succeed
STATUS = [(200, 0.70), (201, 0.10), (204, 0.05), (404, 0.08), (422, 0.05), (500, 0.02)]


def pick_status() -> int:
    codes, weights = zip(*STATUS)
    return random.choices(codes, weights=weights, k=1)[0]


def make_log() -> dict:
    method, path = random.choice(ENDPOINTS)
    status = pick_status()
    latency = random.gauss(45, 15)
    if status >= 500:
        latency *= 3

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": "ERROR" if status >= 500 else ("WARN" if status >= 400 else "INFO"),
        "service": "demo-api",
        "method": method,
        "path": path,
        "status_code": status,
        "latency_ms": round(max(latency, 1), 2),
        "user_id": f"user_{random.randint(1, 50)}",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=100, help="Number of logs")
    parser.add_argument("--delay", type=float, default=0.1, help="Delay between logs (s)")
    parser.add_argument("--output", default="logs/app.log")
    args = parser.parse_args()

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"Writing {args.n} logs to {out}")
    with out.open("a") as f:
        for i in range(args.n):
            log = make_log()
            f.write(json.dumps(log) + "\n")
            f.flush()
            print(f"  [{i+1}/{args.n}] {log['method']} {log['path']} -> {log['status_code']}")
            time.sleep(args.delay)

    print("Done.")


if __name__ == "__main__":
    main()
