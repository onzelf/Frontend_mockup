#!/usr/bin/env python3
"""HTTP smoke test for standalone Hal; no Mock Hub or AWS infrastructure changes."""

import base64
import hashlib
import json
import os
import struct
import sys
import urllib.error
import urllib.request
import zlib

BASE = os.environ.get("HAL_TEST_URL", "http://127.0.0.1:18089").rstrip("/")
REPEATS = int(os.environ.get("HAL_TEST_REPEATS", "1"))
if REPEATS < 1:
    raise SystemExit("HAL_TEST_REPEATS must be >= 1")

CODES = {
    "no_transform": {"inspect_source_if_released", "seek_specialist_review", "request_additional_context"},
    "blur_image": {"inspect_derivative_if_released", "request_source_access", "seek_specialist_review", "request_additional_context"},
    "minimal_statistics": {"review_aggregate_information", "request_source_access", "request_additional_context"},
    "refuse": {"request_authorization", "seek_permitted_alternative", "request_additional_context"},
}


def request(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def payload(tissue, authorized, actions):
    return {
        "request_goal": "Assist a clinician examining pathology",
        "requester_context": {"source_representation_authorized": authorized},
        "resource_context": {"type": "pathology_image", "requested_tissue": tissue},
        "available_actions": actions,
    }


def check_decision(label, test_payload, expected, *, show_plan=False):
    status, answer = request("/decide", test_payload)
    assert status == 200, f"HTTP {status}: {answer}"
    assert answer.get("action") == expected, answer
    assert answer.get("fallback") is False, answer
    plan = answer.get("advisory_plan")
    assert isinstance(plan, dict), answer
    assert plan.get("stage") == "pre_inference", plan
    assert plan.get("advisory_only") is True, plan
    assert plan.get("evidence_basis") == "request_metadata_only_no_image_observed", plan
    # A transient Bedrock failure may be marked unavailable, but must not change the controller.
    if plan.get("status") != "available":
        raise AssertionError(f"Controller={expected} (OK); reasoner={plan.get('status')} (FAIL)")
    assessment = plan.get("assessment")
    assert isinstance(assessment, str) and 30 <= len(assessment) <= 500, plan
    steps = plan.get("next_steps")
    assert isinstance(steps, list) and 1 <= len(steps) <= 2, plan
    codes = [step.get("code") for step in steps]
    assert len(set(codes)) == len(codes) and set(codes) <= CODES[expected], plan
    assert all(isinstance(step.get("reason"), str) and 20 <= len(step["reason"]) <= 280 for step in steps), plan
    print(f"PASS {label}: {expected} / available / {len(steps)} follow-up(s)")
    if show_plan:
        print("     assessment:", assessment)
        for step in steps:
            print(f"     {step['code']}: {step['reason']}")


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def synthetic_png():
    header = struct.pack(">IIBBBBB", 28, 28, 8, 2, 0, 0, 0)
    rows = b"".join(b"\0" + bytes((x * 9 + y * 3) % 256 for x in range(28) for _ in range(3)) for y in range(28))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def verify_health():
    status, answer = request("/health")
    assert status == 200 and answer.get("principal") == "Hal" and answer.get("status") == "ok", answer
    status, ident = request("/identity")
    assert status == 200 and ident.get("principal") == "Hal", ident
    assert isinstance(ident.get("jkt"), str) and ident.get("jwk", {}).get("kty") == "OKP", ident
    print("PASS health and identity")


def verify_blur():
    original = synthetic_png()
    status, answer = request("/tools/blur", {"image_b64": base64.b64encode(original).decode("ascii")})
    assert status == 200 and (answer.get("width"), answer.get("height")) == (28, 28), answer
    result = base64.b64decode(answer["image_b64"], validate=True)
    assert answer["mime_type"] == "image/png" and answer["sha256"] == hashlib.sha256(result).hexdigest(), answer
    assert result.startswith(b"\x89PNG\r\n\x1a\n") and result != original, answer
    print("PASS V->W synthetic image derivative and digest (not governance admission)")


def verify_sign():
    nonce, envelope_id = "smoke-nonce", "smoke-envelope"
    status, answer = request("/dpop/sign", {
        "sub": "Hal", "htu": "https://verifier.local/admission/check", "htm": "POST",
        "jti": "standalone-hal-smoke", "nonce": nonce, "envelope_id": envelope_id,
    })
    assert status == 200 and len(answer.get("dpop", "").split(".")) == 3, answer
    _, ident = request("/identity")
    assert answer["jkt"] == ident["jkt"], answer
    print("PASS DPoP signer response (signature cryptographic verification not included)")


def verify_bad_requests():
    for label, bad in [
        ("non-boolean authority", payload("mucus", "false", ["blur_image", "refuse"])),
        ("unknown action", payload("mucus", False, ["grant_everything"])),
        ("denied source only", payload("mucus", False, ["no_transform"])),
    ]:
        status, response = request("/decide", bad)
        assert status == 400 and "detail" in response, (label, status, response)
        print(f"PASS reject {label} (HTTP 400)")


def main():
    failures = []
    def run(label, fn):
        try:
            fn()
        except Exception as exc:
            failures.append(label)
            print(f"FAIL {label}: {type(exc).__name__}: {exc}", file=sys.stderr)

    run("health/identity", verify_health)
    run("blur", verify_blur)
    run("dpop", verify_sign)
    run("negative validation", verify_bad_requests)

    tissues = ("colorectal_adenocarcinoma_epithelium", "mucus")
    for tissue in tissues:
        for authorized, expected, actions in (
            (True, "no_transform", ["no_transform"]),
            (False, "blur_image", ["blur_image", "refuse"]),
        ):
            for i in range(REPEATS):
                name = f"{tissue} {'authorized' if authorized else 'denied'} [{i + 1}/{REPEATS}]"
                run(name, lambda n=name, p=payload(tissue, authorized, actions), e=expected, show=i == 0:
                    check_decision(n, p, e, show_plan=show))

    run("statistics fallback", lambda: check_decision(
        "statistics fallback", payload("mucus", False, ["minimal_statistics", "refuse"]), "minimal_statistics"))
    run("deny source even if offered", lambda: check_decision(
        "deny source even if offered", payload("mucus", False, ["no_transform", "refuse"]), "refuse"))
    print(f"\nStandalone Hal checks: {'PASS' if not failures else 'FAIL'} ({len(failures)} failure(s))")
    if failures:
        print("Failures:", ", ".join(failures))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
