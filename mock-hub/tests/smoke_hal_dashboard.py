"""Exercise original dashboard API through Nginx, mock governance and real Hal.

Requires previously completed simulated KYO, ECT minting and training.
Run from mock-hub after docker compose -f compose.hal.yaml up -d --build.
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8083/api"
TISSUES = (("Audrey", "mucus", "no_transform"),
           ("Audrey", "colorectal_adenocarcinoma_epithelium", "blur_image"),
           ("Bob", "colorectal_adenocarcinoma_epithelium", "no_transform"),
           ("Bob", "mucus", "blur_image"))


def call(path, data=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(
        BASE + path, data=body,
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=210) as response:
        return json.load(response)


def main():
    status = call("/experiments/local-pathmnist-ab-001/status")
    boundary = call("/administration/boundary")
    envelope = boundary.get("selected_envelope_id")
    assert envelope and status.get("status") == "completed", (
        "Prepare simulated KYO, ECTs and training in dashboard on port 8083")
    print("PASS old dashboard /api route and selected mock envelope")
    for who, tissue, expected in TISSUES:
        response = call("/mode1b/agent/request", {
            "requester": who, "envelope_id": envelope,
            "requested_tissue": tissue, "topk": 3})
        decision = response["agent_decision"]
        assert decision["action"] == expected, decision
        assert decision.get("model") == "openai.gpt-oss-120b-1:0", decision
        assert decision.get("advisory_plan", {}).get("status") == "available", decision
        assert response.get("representation") == (
            "source" if expected == "no_transform" else "derivative"), response
        if expected == "blur_image":
            assert response["release_admission"]["allow"] is True
            assert response["governed_derivative"]["derivative_sha256"]
        print("PASS", who, tissue, expected, "with real Hal", flush=True)
    print("PASS old dashboard -> Mock Hub -> live Hal HTTP integration")


if __name__ == "__main__":
    main()
