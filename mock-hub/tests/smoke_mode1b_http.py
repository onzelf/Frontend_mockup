#!/usr/bin/env python3
"""End-to-end mock-Hub HTTP smoke test through the existing Nginx /api proxy.

Run AFTER "docker compose up -d --build" in mock-hub/.
Uses only Python's standard library and intentionally no real credentials.
"""
import json
import subprocess
import time
from pathlib import Path
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8083/api"


def api(method, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def wait_ready():
    for _ in range(45):
        try:
            if api("GET", "/experiments/local-pathmnist-ab-001/status"):
                return
        except (OSError, urllib.error.URLError, ValueError):
            time.sleep(1)
    raise AssertionError("mock-frontend /api proxy did not become ready")


def main():
    wait_ready()
    bind = api("POST", "/administration/kyo/binds", {})
    for h in ("hospital-a", "hospital-b"):
        result = api("POST", f"/administration/kyo/{h}/approve",
                     {"bind_id": bind["bind_id"], "code": "123456"})
    envelope = result["approval"]["envelope_id"]
    api("POST", f"/administration/envelopes/{envelope}/select", {})
    for principal in ("Audrey", "Bob", "Charlie", "Hal"):
        api("POST", f"/administration/holders/{principal}/mint-ect",
            {"envelope_id": envelope})
    api("POST", "/experiments/initialise", {
        "run_id": "local-pathmnist-ab-001", "dataset": "pathmnist",
        "dataset_subset": "mock", "phase": "AB_BASE",
        "rounds": 1, "min_clients": 2, "local_epochs": 1,
    })
    api("POST", "/experiments/local-pathmnist-ab-001/start", {})
    for _ in range(15):
        status = api("GET", "/experiments/local-pathmnist-ab-001/status")
        if status["status"] == "completed":
            break
        time.sleep(.5)
    assert status["status"] == "completed", status

    def ask(actor, tissue):
        return api("POST", "/mode1b/agent/request", {
            "requester": actor, "envelope_id": envelope,
            "requested_tissue": tissue, "topk": 3,
        })

    original = ask("Audrey", "mucus")
    assert original["source_admission"]["allow"] is True
    assert original["representation"] == "source"
    assert original["prediction"]["sample_image"]["image_b64"]
    assert original["governed_derivative"]["consequential_plan"]["status"] == "available"
    assert original["release_admission"]["allow"] is True

    w = ask("Audrey", "colorectal_adenocarcinoma_epithelium")
    assert w["source_admission"]["allow"] is False
    assert w["representation"] == "derivative"
    assert "sample_image" not in w["prediction"]
    assert w["release_admission"]["allow"] is True

    b = ask("Bob", "colorectal_adenocarcinoma_epithelium")
    assert b["source_admission"]["allow"] is True
    assert b["representation"] == "source"
    assert b["released"] is True

    charlie = ask("Charlie", "colorectal_adenocarcinoma_epithelium")
    assert charlie["source_admission"]["allow"] is False
    assert charlie["release_admission"]["allow"] is False
    assert "prediction" not in charlie
    assert "governed_derivative" not in charlie
    assert "governed_value_id" not in charlie

    events = api("GET", "/experiments/local-pathmnist-ab-001/events?limit=150")["events"]
    denied = [x for x in events
              if x.get("event_type") == "mode1b_mock_derivative_release"
              and x.get("requester") == "Charlie"]
    assert len(denied) == 1
    assert "governed_value_id" not in denied[0]
    print("PASS: live Compose mock, dashboard proxy, V/W source and release separation, "
          "governed plan, Charlie denial, audit non-disclosure")
    # The mock Hub alone can restart without invalidating KYO, ECT,
    # simulated training, or the recorded governance evidence.
    subprocess.run(["docker", "compose", "restart", "mock-hub"],
                   cwd=Path(__file__).resolve().parents[1], check=True)
    wait_ready()
    persisted_status = api("GET", "/experiments/local-pathmnist-ab-001/status")
    persisted_boundary = api("GET", "/administration/boundary")
    persisted_events = api("GET", "/experiments/local-pathmnist-ab-001/events?limit=150")["events"]
    assert persisted_status["status"] == "completed", persisted_status
    assert persisted_boundary["selected_envelope_id"] == envelope
    holders = {h["principal"]: h["ect_status"] for h in persisted_boundary["holders"]}
    assert all(holders[x] == "ready" for x in ("Audrey", "Bob", "Hal")), holders
    assert any(e.get("event_type") == "mode1b_mock_derivative_release"
               for e in persisted_events)
    again = ask("Audrey", "colorectal_adenocarcinoma_epithelium")
    assert again["released"] is True
    assert again["representation"] == "derivative"
    print("PASS: KYO, ECT, model state, audit trail and W release survive Hub restart")



if __name__ == "__main__":
    main()
