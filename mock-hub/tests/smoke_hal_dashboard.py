#!/usr/bin/env python3
"""Check the standalone dashboard -> nginx -> real Hal HTTP route.

This does NOT establish governance admission, clinical inference, or browser rendering.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("HAL_DASHBOARD_URL", "http://127.0.0.1:8084").rstrip("/")


def fetch(path, payload=None):
    raw = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=raw,
        method="POST" if raw is not None else "GET",
        headers={"Content-Type": "application/json"} if raw is not None else {},
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        return response.status, response.read()


def main():
    status, html = fetch("/")
    assert status == 200 and b"Hal Laboratory (8084)" in html, (
        status, html[:300])
    print("PASS standalone Hal dashboard index")

    status, body = fetch("/api/health")
    health = json.loads(body)
    assert status == 200 and health.get("principal") == "Hal" and health.get("status") == "ok"
    print("PASS frontend proxy -> real Hal /health")

    offered = ["no_transform"]
    status, body = fetch("/api/decide", {
        "request_goal": "Assist a clinician examining pathology",
        "requester_context": {"source_representation_authorized": True},
        "resource_context": {"type": "pathology_image", "requested_tissue": "mucus"},
        "available_actions": offered,
    })
    decision = json.loads(body)
    assert status == 200 and decision.get("action") == "no_transform", decision
    assert decision.get("advisory_plan", {}).get("status") == "available", decision
    print("PASS frontend proxy -> real Hal /decide + available contextual plan")
    print("PASS dashboard HTTP integration (browser visuals require manual inspection)")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, ValueError) as exc:
        print("FAIL dashboard HTTP integration:", repr(exc), file=sys.stderr)
        raise SystemExit(1)
