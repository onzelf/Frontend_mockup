#!/usr/bin/env python3

import base64
import hashlib
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import urllib.error
import urllib.request

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


import io
from PIL import Image

IDENTITY_DIR = Path(
    os.getenv("HAL_IDENTITY_DIR", "/var/lib/hal/identity")
)
PORT = int(os.getenv("HAL_PORT", "8088"))
DPOP_HTU = os.getenv(
    "DPOP_HTU",
    "https://verifier.local/admission/check",
)

OPENAI_ENV_FILE = Path(
    os.getenv("OPENAI_ENV_FILE", "/run/secrets/openai.env")
)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.6-luna")
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
HAL_MODEL_PROVIDER = os.getenv("HAL_MODEL_PROVIDER", "openai").strip().lower()
BEDROCK_MODEL = os.getenv("BEDROCK_MODEL", "openai.gpt-oss-120b-1:0")
BEDROCK_REGION = os.getenv("AWS_REGION", "eu-west-2")
HAL_MAX_TOKENS = int(os.getenv(
    "HAL_MAX_TOKENS",
    "512" if HAL_MODEL_PROVIDER == "bedrock" else "180",
))
if HAL_MAX_TOKENS <= 0:
    raise ValueError("HAL_MAX_TOKENS_must_be_positive")

ALLOWED_REASONING_ACTIONS = {
    "no_transform",
    "blur_image",
    "minimal_statistics",
    "refuse",
}

PRIVATE_KEY_PATH = IDENTITY_DIR / "holder.key"
PUBLIC_JWK_PATH = IDENTITY_DIR / "holder.jwk"
JKT_PATH = IDENTITY_DIR / "holder.jkt"


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def load_or_create_private_key() -> Ed25519PrivateKey:
    IDENTITY_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(IDENTITY_DIR, 0o700)

    if PRIVATE_KEY_PATH.exists():
        private_key = serialization.load_pem_private_key(
            PRIVATE_KEY_PATH.read_bytes(),
            password=None,
        )

        if not isinstance(private_key, Ed25519PrivateKey):
            raise RuntimeError("holder.key is not an Ed25519 private key")

        os.chmod(PRIVATE_KEY_PATH, 0o600)
        return private_key

    private_key = Ed25519PrivateKey.generate()

    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    fd = os.open(
        PRIVATE_KEY_PATH,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )

    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(pem)
    except Exception:
        PRIVATE_KEY_PATH.unlink(missing_ok=True)
        raise

    return private_key


def write_public_identity(private_key: Ed25519PrivateKey) -> None:
    public_raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    jwk = {
        "crv": "Ed25519",
        "kty": "OKP",
        "x": b64url(public_raw),
    }

    canonical = json.dumps(
        jwk,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    jkt = b64url(hashlib.sha256(canonical).digest())

    PUBLIC_JWK_PATH.write_text(
        json.dumps(jwk, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    JKT_PATH.write_text(jkt + "\n", encoding="utf-8")

    os.chmod(PUBLIC_JWK_PATH, 0o644)
    os.chmod(JKT_PATH, 0o644)


def encode_json(value: dict) -> str:
    return b64url(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )


def sign_dpop(private_key: Ed25519PrivateKey, payload: dict) -> str:
    if payload.get("sub") != "Hal":
        raise ValueError("invalid_subject")
    if payload.get("htu") != DPOP_HTU:
        raise ValueError("invalid_htu")
    if payload.get("htm") != "POST":
        raise ValueError("invalid_htm")

    jti = str(payload.get("jti") or "").strip()
    nonce = str(payload.get("nonce") or "").strip()
    envelope_id = str(payload.get("envelope_id") or "").strip()
    if not jti or not nonce or not envelope_id:
        raise ValueError("missing_dpop_binding")

    jwk = json.loads(PUBLIC_JWK_PATH.read_text(encoding="utf-8"))
    header = encode_json({
        "typ": "dpop+jwt",
        "alg": "EdDSA",
        "jwk": jwk,
    })
    claims = encode_json({
        "htu": DPOP_HTU,
        "htm": "POST",
        "iat": int(time.time()),
        "jti": jti,
        "nonce": nonce,
        "envelope_id": envelope_id,
    })
    signing_input = f"{header}.{claims}".encode("ascii")
    signature = b64url(private_key.sign(signing_input))
    return f"{header}.{claims}.{signature}"


def load_openai_api_key() -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if key:
        return key

    if not OPENAI_ENV_FILE.is_file():
        raise RuntimeError("openai_api_key_not_configured")
    
    try:
        lines = OPENAI_ENV_FILE.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError("openai_api_key_not_configured") from exc

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        name, value = line.split("=", 1)

        if name.strip() == "OPENAI_API_KEY":
            key = value.strip().strip('"').strip("'")
            if key:
                return key

    raise RuntimeError("openai_api_key_not_configured")


def extract_openai_text(response: dict) -> str:
    for item in response.get("output", []):
        if item.get("type") != "message":
            continue

        for content in item.get("content", []):
            if content.get("type") == "output_text":
                text = str(content.get("text") or "").strip()
                if text:
                    return text

    raise RuntimeError("openai_response_has_no_text")


def call_bedrock(prompt: str) -> str:
    """Invoke the same Hal prompt through Bedrock Converse."""
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError("bedrock_requires_boto3") from exc

    try:
        response = boto3.client(
            "bedrock-runtime",
            region_name=BEDROCK_REGION,
            config=Config(connect_timeout=10, read_timeout=120),
        ).converse(
            modelId=BEDROCK_MODEL,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": HAL_MAX_TOKENS},
        )
    except Exception as exc:
        # Do not expose SDK exception contents in the HTTP response.
        raise RuntimeError("bedrock_inference_failed") from exc

    if response.get("stopReason") not in ("end_turn", "stop_sequence"):
        raise RuntimeError("bedrock_incomplete_generation")

    blocks = response.get("output", {}).get("message", {}).get("content", [])
    text = "".join(block.get("text", "") for block in blocks
                   if isinstance(block, dict)).strip()
    if not text:
        raise RuntimeError("bedrock_response_has_no_text")
    return text


# These are advisory follow-ups, never executable authorization.
# No per-tissue ontology is embedded in the controller or reasoner.
REASONER_FOLLOW_UPS = {
    "no_transform": (
        "inspect_source_if_released",
        "seek_specialist_review",
        "request_additional_context",
    ),
    "blur_image": (
        "inspect_derivative_if_released",
        "request_source_access",
        "seek_specialist_review",
        "request_additional_context",
    ),
    "minimal_statistics": (
        "review_aggregate_information",
        "request_source_access",
        "request_additional_context",
    ),
    "refuse": (
        "request_authorization",
        "seek_permitted_alternative",
        "request_additional_context",
    ),
}


def controller_decide(payload: dict) -> dict:
    """Choose a candidate from the Hub-supplied action space, without an LLM.

    A candidate blur is not permission to perform unbind or release W.
    The Hub and Gatekeeper remain authoritative for those operations.
    """
    offered = payload.get("available_actions")
    if not isinstance(offered, list) or not offered:
        raise ValueError("available_actions_required")
    if any(not isinstance(a, str) or not a.strip() for a in offered):
        raise ValueError("invalid_available_action")
    available = [a.strip() for a in offered]
    unknown = set(available) - ALLOWED_REASONING_ACTIONS
    if unknown:
        raise ValueError("unknown_available_action:" + ",".join(sorted(unknown)))
    requester = payload.get("requester_context")
    if not isinstance(requester, dict):
        raise ValueError("requester_context_required")
    source_allowed = requester.get("source_representation_authorized")
    if type(source_allowed) is not bool:
        raise ValueError("source_representation_authorized_required")

    if source_allowed and "no_transform" in available:
        return {
            "action": "no_transform",
            "rationale": "The Hub reports source authorization; the source path remains subject to Hub-controlled execution and delivery.",
        }
    if not source_allowed and "blur_image" in available:
        return {
            "action": "blur_image",
            "rationale": "Source authorization was denied. A lossy derivative is a candidate subject to separate unbind and release admissions.",
        }
    if "minimal_statistics" in available:
        return {
            "action": "minimal_statistics",
            "rationale": "Only the aggregate/statistical representation offered by the Hub is selected.",
        }
    if "refuse" in available:
        return {
            "action": "refuse",
            "rationale": "No permissible representation matches the source-authority context.",
        }
    raise ValueError("no_admissible_action")


def call_openai(prompt: str) -> str:
    """The same OpenAI Responses transport and configured token budget."""
    request_body = json.dumps({
        "model": OPENAI_MODEL,
        "input": prompt,
        "max_output_tokens": HAL_MAX_TOKENS,
    }).encode("utf-8")
    request = urllib.request.Request(
        OPENAI_RESPONSES_URL,
        data=request_body,
        headers={
            "Authorization": f"Bearer {load_openai_api_key()}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw_response = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"openai_http_{exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("openai_unreachable") from exc
    return extract_openai_text(raw_response)


def generate_reasoning(prompt: str) -> str:
    if HAL_MODEL_PROVIDER == "openai":
        return call_openai(prompt)
    if HAL_MODEL_PROVIDER == "bedrock":
        return call_bedrock(prompt)
    raise RuntimeError("unsupported_hal_model_provider")


def truncate_for_display(text: str, max_length: int) -> str:
    """Cap model prose to the dashboard's character budget, including '...'."""
    text = text.strip()
    if len(text) <= max_length:
        return text
    return text[:max_length - 3].rstrip() + "..."


def reasoner_plan(payload: dict, decision: dict) -> dict:
    """Inductive, non-authoritative PRE-inference planning on tissue/context."""
    unavailable = {
        "status": "unavailable",
        "stage": "pre_inference",
        "advisory_only": True,
        "evidence_basis": "request_metadata_only_no_image_observed",
        "next_steps": [],
    }
    resource = payload.get("resource_context")
    if not isinstance(resource, dict):
        return unavailable
    tissue = resource.get("requested_tissue")
    if not isinstance(tissue, str) or not tissue.strip():
        return unavailable

    action = decision["action"]
    codes = list(REASONER_FOLLOW_UPS[action])
    context = {
        "task": str(payload.get("request_goal") or "plan clinician follow-up")[:250],
        "requested_tissue": tissue[:160],
        "resource_type": str(resource.get("type") or "unknown")[:80],
        "controller_action": action,
        "controller_rationale": decision["rationale"],
        "source_authorized": payload["requester_context"]["source_representation_authorized"],
        "source_image_observed": False,
        "prediction_observed": False,
        "derivative_released": False,
        "available_follow_ups": codes,
    }
    # The present Hub sends only a tissue name, not an acquired image/caption.
    # Optional descriptors must be explicitly provided, not invented from V.
    public = resource.get("public_metadata")
    if isinstance(public, dict):
        context["supplied_public_metadata_unverified"] = {
            k[:60]: str(v)[:300]
            for k, v in list(public.items())[:8]
            if isinstance(k, str) and isinstance(v, (str, int, float, bool))
        }
    if action == "blur_image":
        context["candidate_v_to_w"] = {
            "method": "28x28 to 7x7 BOX averaging, then back to 28x28 NEAREST",
            "performed": False,
            "unbind_admitted": False,
            "release_admitted": False,
        }
    prompt = (
        "You are Hal's inductive, PRE-INFERENCE reasoner, NOT its controller. "
        "The deterministic controller has already selected the candidate action; "
        "you must not change it, grant authority, or claim authorization. "
        "You have NOT seen an image, caption, model prediction, or patient data. "
        "Use the tissue name and any explicitly supplied public metadata as "
        "context for cautious general reasoning; do not invent observed "
        "morphology, clinical findings, diagnoses, model confidence or a reason "
        "for institutional policy. The source in this PathMNIST demo is a "
        "28x28 image patch, NOT a full-resolution diagnostic slide; do not "
        "claim that its release enables grading, invasion assessment, "
        "definitive diagnosis, or guaranteed diagnostic findings. "
        "Explain how the selected representation "
        "affects the clinician's possible examination of this kind of tissue. "
        "If blur_image is proposed, explain that W may never be authorized "
        "for release and that fine image detail is lost. "
        "Keep the assessment under 500 characters, and each reason under 280. "
        "Propose one or two relevant CONDITIONAL follow-ups from "
        "available_follow_ups ONLY, each with a concise justification. "
        "All follow-ups are advisory and require separate admission if executed. "
        "Return exactly one JSON object with no markdown and ONLY two keys: "
        "{\"assessment\":\"brief cautious tissue-aware explanation\","
        "\"next_steps\":[{\"code\":\"one available follow-up code\","
        "\"reason\":\"conditional rationale\"}]}. "
        "No additional keys.\nContext:\n" + json.dumps(context, sort_keys=True)
    )
    try:
        parsed = json.loads(generate_reasoning(prompt))
        if not isinstance(parsed, dict) or set(parsed) != {"assessment", "next_steps"}:
            raise ValueError("invalid_plan_shape")
        assessment = parsed["assessment"]
        if not isinstance(assessment, str) or len(assessment.strip()) < 30:
            raise ValueError("invalid_assessment")
        steps = parsed["next_steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 2:
            raise ValueError("invalid_step_count")
        seen = set()
        for step in steps:
            if not isinstance(step, dict) or set(step) != {"code", "reason"}:
                raise ValueError("invalid_step_shape")
            code, reason = step["code"], step["reason"]
            if not isinstance(code, str) or code not in codes or code in seen:
                raise ValueError("invalid_follow_up_code")
            if not isinstance(reason, str) or len(reason.strip()) < 20:
                raise ValueError("invalid_follow_up_reason")
            seen.add(code)
        return {
            "status": "available",
            "stage": "pre_inference",
            "advisory_only": True,
            "evidence_basis": "request_metadata_only_no_image_observed",
            "assessment": truncate_for_display(assessment, 500),
            "next_steps": [
                {"code": s["code"], "reason": truncate_for_display(s["reason"], 280)} for s in steps
            ],
        }
    except Exception:
        # An LLM failure must not change or enlarge the deterministic action.
        # Neither model output nor provider error details are disclosed.
        return unavailable


def decide_with_llm(payload: dict) -> dict:
    """Preserve /decide's action fields; append an optional advisory pre-plan."""
    decision = controller_decide(payload)
    model = {
        "openai": OPENAI_MODEL,
        "bedrock": BEDROCK_MODEL,
    }.get(HAL_MODEL_PROVIDER, "unconfigured")
    return {
        "action": decision["action"],
        "rationale": decision["rationale"],
        "model": model,
        # No fallback action is needed; plan failure is reported in its status.
        "fallback": False,
        "advisory_plan": reasoner_plan(payload, decision),
    }

def blur_image_derivative(payload: dict) -> dict:
    image_b64 = str(payload.get("image_b64") or "").strip()
    if not image_b64:
        raise ValueError("image_b64_required")

    if image_b64.startswith("data:"):
        if "," not in image_b64:
            raise ValueError("invalid_image_data_url")
        image_b64 = image_b64.split(",", 1)[1]

    try:
        raw = base64.b64decode(image_b64, validate=True)
    except Exception as exc:
        raise ValueError("invalid_image_base64") from exc

    try:
        with Image.open(io.BytesIO(raw)) as source:
            source.load()
            image = source.convert("RGB")
    except Exception as exc:
        raise ValueError("invalid_image") from exc

    coarse = image.resize((7, 7), Image.Resampling.BOX)
    derivative = coarse.resize((28, 28), Image.Resampling.NEAREST)

    buffer = io.BytesIO()
    derivative.save(buffer, format="PNG")
    derivative_bytes = buffer.getvalue()

    return {
        "derivative_representation":
            "blurred_image_with_qualitative_accuracy",
        "mime_type": "image/png",
        "image_b64": base64.b64encode(
            derivative_bytes
        ).decode("ascii"),
        "width": derivative.width,
        "height": derivative.height,
        "sha256": hashlib.sha256(derivative_bytes).hexdigest(),
    }

def make_handler(private_key: Ed25519PrivateKey):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            return

        def send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self.send_json(200, {"status": "ok", "principal": "Hal"})
                return
            if self.path == "/identity":
                self.send_json(200, {
                    "principal": "Hal",
                    "jwk": json.loads(PUBLIC_JWK_PATH.read_text(encoding="utf-8")),
                    "jkt": JKT_PATH.read_text(encoding="utf-8").strip(),
                })
                return
            self.send_json(404, {"detail": "not_found"})


        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError) as exc:
                self.send_json(400, {"detail": str(exc)})
                return

            if self.path == "/decide":
                try:
                    decision = decide_with_llm(payload)
                except ValueError as exc:
                    self.send_json(400, {"detail": str(exc)})
                    return
                except RuntimeError as exc:
                    self.send_json(502, {"detail": str(exc)})
                    return

                self.send_json(200, decision)
                return

            if self.path == "/tools/blur":
                try:
                    derivative = blur_image_derivative(payload)
                except ValueError as exc:
                    self.send_json(400, {"detail": str(exc)})
                    return

                self.send_json(200, derivative)
                return

            if self.path != "/dpop/sign":
                self.send_json(404, {"detail": "not_found"})
                return

            try:
                dpop = sign_dpop(private_key, payload)
            except ValueError as exc:
                self.send_json(400, {"detail": str(exc)})
                return

            self.send_json(200, {
                "dpop": dpop,
                "jkt": JKT_PATH.read_text(encoding="utf-8").strip(),
            })           

    return Handler


def main() -> None:
    private_key = load_or_create_private_key()
    write_public_identity(private_key)

    print(
        f"Hal identity ready jkt={JKT_PATH.read_text().strip()}",
        flush=True,
    )
    print(
        f"Hal holder signer ready on agent-edge port {PORT}",
        flush=True,
    )

    server = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(private_key))
    server.serve_forever(poll_interval=0.5)


if __name__ == "__main__":
    main()
