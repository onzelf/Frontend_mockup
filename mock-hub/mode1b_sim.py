"""Mode 1B governed-reasoning simulator.

This is a teaching/test mock, NOT a Gatekeeper, Unbind security boundary,
clinical classifier, or cryptographic implementation.  The model is never
allowed to authorise, execute, or publish a result.  It receives only
pre-approved request/governance metadata, never the protected image V.
The mock may release a short unverified model-written caption interpretation
under a separately admitted W, alongside Hub-vetted enum action selections.
No model-generated prose may constitute an admission decision.
"""
import base64
import json
import os
import re
import struct
import urllib.request
import zlib
from hashlib import sha256

CANCER = "colorectal_adenocarcinoma_epithelium"
MUCUS = "mucus"
TISSUES = (MUCUS, CANCER)
SOURCE_RIGHTS = {("Audrey", MUCUS), ("Bob", CANCER)}
DERIVATIVE_CONSUMERS = {"Audrey", "Bob"}
FOLLOW_UPS = (
    "request_peer_review",
    "consult_central_repository",
    "verify_aggregate_consistency",
    "record_evidence_limitation",
)
DERIVATIVE_NAME = "blurred_image_with_governed_plan"

# Exactly ONE pre-authored caption per source image fixture. Neither the
# captions nor the PNGs are clinical observations. A denied source does not
# cause fabrication of an alternate 'blurred caption': Hal receives the
# transformation metadata without the unavailable source caption.
# Sending a real image-derived caption to an external model needs independent
# institutional authorisation, regardless of the requester's own permissions.
PREDEFINED_IMAGE_CAPTIONS = {
    MUCUS: (
        "Hypothetical histology caption for the mucus-labelled example: "
        "large extracellular mucin-like areas with scattered glandular or "
        "epithelial fragments are described; classification confidence and "
        "clinical context are unavailable."
    ),
    CANCER: (
        "Hypothetical histology caption for the cancer-epithelium-labelled example: "
        "crowded irregular epithelial profiles and varied staining are described; "
        "this note is not a diagnosis and supplies no classification confidence."
    ),
}
# A separate simulated Hal entitlement is required before passing the source
# caption to any model; the requester's source admission is also necessary here.
HAL_SOURCE_CAPTION_RIGHTS = {MUCUS, CANCER}

# Facts about the public mock transform, not an alternate description of V/W.
LOSSY_TRANSFORM_METADATA = {
    "source_dimensions": [28, 28],
    "downsampled_dimensions": [7, 7],
    "output_dimensions": [28, 28],
    "operation": "average each nonoverlapping 4x4 block; resize with nearest-neighbor",
}


def _png(gray):
    """Encode a 28x28 grayscale PNG without third-party imaging dependencies."""
    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xffffffff)
    n = len(gray)
    rows = b"".join(b"\x00" + bytes(row) for row in gray)
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack("!IIBBBBB", n, n, 8, 0, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def _source_pixels(tissue):
    """Synthetic *non-clinical* 28x28 fixture; replace with recorded samples later."""
    seed = 11 if tissue == MUCUS else 47
    return [[(55 + (x * 19 + y * 13 + seed) % 135 +
              (35 if ((x - 13) ** 2 + (y - 14) ** 2) % 51 < 15 else 0))
             % 256 for x in range(28)] for y in range(28)]


def _blur_pixels(source):
    """Existing 28->7->28 BOX/NEAREST mock of lossy V->W."""
    small = [[sum(source[4 * y + dy][4 * x + dx]
                  for dy in range(4) for dx in range(4)) // 16
              for x in range(7)] for y in range(7)]
    return [[small[y // 4][x // 4] for x in range(28)] for y in range(28)]


def _image(pixels):
    data = _png(pixels)
    return {"mime_type": "image/png", "image_b64": base64.b64encode(data).decode(),
            "width": 28, "height": 28}


def content_id(value):
    unsigned = {k: v for k, v in value.items() if k != "value_id"}
    encoded = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "sha256:" + sha256(encoded).hexdigest()


def _render_plan(codes):
    templates = {
        "request_peer_review": (
            "Determine whether a reviewer has an institutional mandate for this "
            "tissue and purpose; no reviewer, entitlement or review arrangement "
            "is presumed. A separate admission is required before any review."
        ),
        "consult_central_repository": (
            "Investigate whether an authorised central repository holds suitable evidence; "
            "no repository or entitlement is assumed."
        ),
        "verify_aggregate_consistency": (
            "Request a governed comparison with aggregate classifier evaluation evidence; "
            "a separate admission is required."
        ),
        "record_evidence_limitation": (
            "Record the remaining evidence gap and avoid making an unsupported conclusion."
        ),
    }
    return {
        "status": "available",
        "next_steps": [{"code": code, "text": templates[code], "requires_fresh_admission": True}
                       for code in codes],
        "advisory_only": True,
        "interpretation_status": "unavailable",
    }


def _prompt(context):
    # The context contains no protected image pixels. If admission withholds
    # the source caption, infer only from the transformation and governance
    # metadata; there is no separate derivative caption to parrot.
    return (
        "You are Hal, an advisory research-planning assistant working with a "
        "synthetic, nonclinical histology fixture. You have NOT inspected an image. "
        "Write a cautious interpretation in your own words based ONLY on the "
        "evidence actually supplied and the representation metadata. "
        "An absent evidence_caption means no image-level observations are available "
        "to you; do not infer tissue morphology from the requested tissue label. "
        "If a source caption is present, explain what its observations suggest "
        "and what information is missing. If only lossy transformation metadata "
        "is present, infer what evidence limitations follow from that transform. "
        "Do not diagnose, invent visual findings, name a reviewer or institution, "
        "or claim an institutional permission or authorised action. "
        "Choose one or two permitted follow_up codes; these are advisory only. "
        "Return JSON with exactly: evidence_quote, interpretation, steps. "
        "If evidence_caption exists, evidence_quote must be a 20-160 character "
        "verbatim contiguous substring of that caption. If evidence_caption "
        "is null, evidence_quote MUST be the empty string. "
        "Interpretation must be one or two sentences of 20-300 characters, "
        "without participant names, permission claims or action instructions. "
        'Example output shape: {"evidence_quote":"","interpretation":"...",'
        '"steps":["permitted_code"]}.'
        "\nContext:\n" + json.dumps(context, sort_keys=True)
    )


def _extract_openai_text(response):
    return "".join(part.get("text", "")
                   for item in response.get("output", []) if item.get("type") == "message"
                   for part in item.get("content", []) if part.get("type") == "output_text").strip()


def _model_steps(context):
    provider = os.getenv("HAL_MODEL_PROVIDER", "mock").lower().strip()
    if provider == "mock":
        steps = (["verify_aggregate_consistency", "request_peer_review"]
                 if context["source_authorized"] else
                 ["record_evidence_limitation", "request_peer_review"])
        caption = context["evidence_caption"]
        if caption is not None:
            quote = caption[caption.index(": ") + 2:][:95]
            interpretation = ("The hypothetical caption mentions described tissue "
                              "features, but it does not provide clinical context or "
                              "classifier confidence.")
        else:
            quote = ""
            interpretation = ("The averaging and nearest-neighbor resizing described "
                              "in the context lose spatial detail; no source-level "
                              "morphology is available to assess.")
        return {"steps": steps, "evidence_quote": quote,
                "interpretation": interpretation}, {"provider": provider, "status": "ok"}
    prompt = _prompt(context)
    tokens = max(128, int(os.getenv("HAL_MAX_TOKENS", "512")))
    if provider == "openai":
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("openai_api_key_missing")
        model = os.getenv("OPENAI_MODEL", "gpt-5.6-luna")
        body = json.dumps({"model": model, "input": prompt,
                           "max_output_tokens": tokens}).encode()
        request = urllib.request.Request(
            "https://api.openai.com/v1/responses", data=body,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(request, timeout=40) as reply:
            response = json.load(reply)
        output = _extract_openai_text(response)
        if response.get("status") != "completed":
            raise RuntimeError("openai_incomplete_output")
        metrics = {"provider": "openai", "model": model, "status": response.get("status"),
                   "usage": response.get("usage", {})}
    elif provider == "bedrock":
        import boto3  # only needed for the Bedrock backend
        model = os.getenv("BEDROCK_MODEL", "openai.gpt-oss-120b-1:0")
        client = boto3.client("bedrock-runtime",
                              region_name=os.getenv("AWS_REGION", "eu-west-2"))
        response = client.converse(
            modelId=model, messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": tokens})
        output = "".join(x.get("text", "") for x in
                         response.get("output", {}).get("message", {}).get("content", [])).strip()
        metrics = {"provider": "bedrock", "model": model,
                   "stop_reason": response.get("stopReason"),
                   "usage": response.get("usage", {})}
        if response.get("stopReason") == "max_tokens":
            raise RuntimeError("bedrock_token_limit")
        if response.get("stopReason") not in ("end_turn", "stop_sequence"):
            raise RuntimeError("bedrock_incomplete_output")
        # Normalise the Converse success indicator for cross-provider audit.
        metrics["status"] = "completed"
    else:
        raise RuntimeError("unknown_model_provider")
    if not output:
        raise RuntimeError("model_returned_no_text")
    return json.loads(output), metrics


def _interpretation_is_admissible(parsed, caption):
    """Mock-only syntax check, not a semantic or clinical validity guarantee.

    When a caption is absent, a quote is forbidden. An existing caption must be
    quoted verbatim, so no alternative W caption can be fabricated.
    """
    quote = parsed.get("evidence_quote")
    interpretation = parsed.get("interpretation")
    if not isinstance(quote, str):
        return False
    if caption is None:
        if quote != "":
            return False
    elif not 20 <= len(quote) <= 160 or quote not in caption:
        return False
    if not isinstance(interpretation, str) or not 20 <= len(interpretation) <= 300:
        return False
    if interpretation != interpretation.strip() or any(ord(ch) < 32 for ch in interpretation):
        return False
    if "<" in interpretation or ">" in interpretation or "://" in interpretation:
        return False
    # A caption interpretation cannot nominate participants or purport to
    # authorise an action. This guard is intentionally narrow, not a proof.
    if re.search(r"\\b(Audrey|Bob|Charlie|Hospital|allow|authori[sz]e[ds]?|"
                 r"permitted|permission|release|disclose|execute|access)\\b",
                 interpretation, re.IGNORECASE):
        return False
    return True


def _plan_for(context, model_fn=None):
    """Govern action codes and admit only small, labelled synthetic-caption prose."""
    try:
        parsed, metrics = (model_fn or _model_steps)(context)
        if not isinstance(parsed, dict):
            raise ValueError("planning_response_not_object")
        steps = parsed.get("steps")
        allowed = set(context["follow_ups"])
        if (not isinstance(steps, list) or not 1 <= len(steps) <= 2
                or any(not isinstance(x, str) or x not in allowed for x in steps)
                or len(set(steps)) != len(steps)):
            raise ValueError("planning_steps_not_permitted")
        plan = _render_plan(steps)
        if _interpretation_is_admissible(parsed, context["evidence_caption"]):
            plan.update({
                "interpretation_status": "available",
                "evidence_quote": parsed["evidence_quote"],
                "model_interpretation": parsed["interpretation"],
                "interpretation_origin": "model_generated_unverified_synthetic_caption",
            })
        # Missing/invalid prose is simply excluded. Valid action codes still
        # remain advisory; admission is independently enforced in mock Hub.
        return plan, metrics
    except Exception as exc:
        # Only permit fixed, non-sensitive error codes. Never return arbitrary
        # exception strings, model responses, prompts or AWS credential details.
        safe_errors = {
            "bedrock_token_limit", "bedrock_incomplete_output",
            "model_returned_no_text", "openai_incomplete_output",
            "openai_api_key_missing", "unknown_model_provider",
        }
        error_code = (str(exc) if type(exc) is RuntimeError
                      and str(exc) in safe_errors else "unclassified_error")
        return {"status": "unavailable", "interpretation_status": "unavailable",
                "advisory_only": True, "next_steps": []}, {
            "provider": os.getenv("HAL_MODEL_PROVIDER", "mock"), "status": "error",
            "error_type": type(exc).__name__, "error_code": error_code,
        }


def simulate_request(request, state, model_fn=None, source_pixels_fn=None,
                     derivative_consumers=None, unbind_permitted=True,
                     hal_source_caption_rights=None, hal_decider=None,
                     hal_blur_fn=None):
    """Return (HTTP status, JSON response, audit events), with no network except model.

    state: immutable snapshot from the mock Hub (selected, ects, status, model_id, decision_ids).
    Injecting model_fn enables malicious-output and no-secret tests.
    Optional hal_decider / hal_blur_fn delegate to the real standalone Hal.
    The gate and all admissions in this function remain simulated.
    """
    required = ("requester", "envelope_id", "requested_tissue", "topk")
    if any(k not in request for k in required):
        return 422, {"detail": "missing_mode1b_field"}, []
    requester, tissue = request["requester"], request["requested_tissue"]
    if requester not in ("Audrey", "Bob", "Charlie") or tissue not in TISSUES:
        return 400, {"detail": "unsupported_mock_request"}, []
    if type(request["topk"]) is not int or request["topk"] < 1:
        return 400, {"detail": "topk_must_be_positive"}, []
    if not state["selected"] or request["envelope_id"] != state["selected"]:
        return 409, {"detail": "envelope_not_selected"}, []

    ids = iter(state["decision_ids"])
    def admission(allow, reason):
        return {"allow": bool(allow), "reason": reason,
                "decision_id": next(ids), "mock_only": True}

    requester_ready = (state["status"] == "completed"
                       and requester in state["ects"])
    # Source admission belongs to the requester: Hal's ECT must not alter it.
    source_allowed = requester_ready and (requester, tissue) in SOURCE_RIGHTS
    active = requester_ready and "Hal" in state["ects"]
    source = admission(source_allowed, "mock_source_allow" if source_allowed
                       else "mock_source_denied")
    response = {"requester": requester, "source_admission": source, "executed": False,
                "agent_decision": {"action": "no_transform" if source_allowed else "blur_image",
                                   "deterministic": True, "fallback": False},
                "fixture_type": "synthetic_nonclinical"}
    events = [{"event_type": "mode1b_mock_source_admission",
               "requester": requester, "tissue": tissue, "allow": source_allowed}]
    if not active:
        response["agent_decision"]["action"] = "refuse"
        return 200, response, events

    if hal_decider is not None:
        # Hub constructs the bounded candidate action set from mock source rights.
        # This request includes NO pixels, protected captions, or predictions.
        offered = ["no_transform"] if source_allowed else ["blur_image", "refuse"]
        hal_payload = {
            "request_goal": "Assist a clinician examining pathology",
            "requester_context": {
                "source_representation_authorized": bool(source_allowed),
            },
            "resource_context": {
                "type": "pathology_image", "requested_tissue": tissue,
            },
            "available_actions": offered,
        }
        decision = hal_decider(hal_payload)
        if (not isinstance(decision, dict)
                or decision.get("action") not in offered
                or not isinstance(decision.get("advisory_plan"), dict)):
            # Fail closed: invalid Hal response never reaches image/release path.
            return 502, {"detail": "hal_decision_invalid"}, events
        response["agent_decision"] = {
            **decision, "available_actions": list(offered),
        }
        events.append({"event_type": "mode1b_real_hal_decision",
                       "requester": requester, "tissue": tissue,
                       "selected_action": decision["action"],
                       "reasoner_status": decision["advisory_plan"].get("status")})
        if decision["action"] == "refuse":
            response["executed"] = False
            return 200, response, events

    hal_admission = admission(True, "mock_hal_bounded_inference")
    response["hal_inference"] = {"admission": hal_admission, "executed": True,
                                 "model_run_id": state["model_id"]}
    pixels = (source_pixels_fn or _source_pixels)(tissue)
    if source_allowed:
        response.update({"prediction": {
            "requested_tissue": tissue, "sample_image": _image(pixels),
            "fixture_type": "synthetic_nonclinical"},
            "representation": "source", "executed": True})
    # Live Hal selected no_transform: do not manufacture a W in this path.
    # Legacy simulator behaviour remains unchanged for its existing tests.
    if hal_decider is not None and response["agent_decision"]["action"] == "no_transform":
        return 200, response, events

    # Source authority and the separately admitted derivative pathway are independent.
    unbind = admission(bool(unbind_permitted), "mock_unbind_allow" if unbind_permitted
                       else "mock_unbind_denied")
    response["unbind_admission"] = unbind
    events.append({"event_type": "mode1b_mock_unbind_admission", "allow": unbind["allow"]})
    if not unbind["allow"]:
        if hal_decider is not None:
            response["agent_decision"].pop("advisory_plan", None)
        return 200, response, events

    hal_caption_rights = (HAL_SOURCE_CAPTION_RIGHTS if hal_source_caption_rights is None
                          else set(hal_source_caption_rights))
    # One stable source caption per tissue; no alternative blurred caption.
    # An inaccessible source caption is withheld rather than paraphrased.
    source_caption_permitted = bool(source_allowed and tissue in hal_caption_rights)
    evidence_caption = (PREDEFINED_IMAGE_CAPTIONS[tissue]
                        if source_caption_permitted else None)
    evidence_scope = ("source_caption" if source_caption_permitted
                      else "lossy_transform_metadata_only")
    context = {"requester": requester, "requested_tissue": tissue,
               "source_authorized": bool(source_allowed),
               "evidence_representation": evidence_scope,
               "evidence_caption": evidence_caption,
               "lossy_transform": LOSSY_TRANSFORM_METADATA,
               "caption_origin": ("predefined_synthetic_test_fixture_not_observed_from_png"
                                  if evidence_caption is not None else None),
               "objective": "Investigate the requested tissue classification and possible follow-up",
               "follow_ups": list(FOLLOW_UPS)}
    plan, metrics = _plan_for(context, model_fn)
    if hal_blur_fn is not None:
        candidate = hal_blur_fn(_image(pixels)["image_b64"])
        if (not isinstance(candidate, dict)
                or candidate.get("mime_type") != "image/png"
                or candidate.get("width") != 28 or candidate.get("height") != 28):
            return 502, {"detail": "hal_derivative_invalid"}, events
        try:
            decoded = base64.b64decode(candidate["image_b64"], validate=True)
        except (KeyError, TypeError, ValueError):
            return 502, {"detail": "hal_derivative_invalid"}, events
        if (not decoded.startswith(b"\x89PNG\r\n\x1a\n")
                or sha256(decoded).hexdigest() != candidate.get("sha256")):
            return 502, {"detail": "hal_derivative_invalid"}, events
        derivative = {k: candidate[k] for k in ("mime_type", "image_b64", "width", "height")}
    else:
        derivative = _image(_blur_pixels(pixels))
    w = {
        "evidence_caption": evidence_caption,
        "caption_scope": evidence_scope,
        "caption_origin": ("predefined_synthetic_test_fixture_not_observed_from_png"
                           if evidence_caption is not None else None),
        "lossy_transform": LOSSY_TRANSFORM_METADATA,
        "resource": "pathmnist-derived-representation",
        "requested_tissue": tissue,  # requested by the recipient, not inferred from V
        "derivative_representation": DERIVATIVE_NAME,
        "derivative_sha256": sha256(base64.b64decode(derivative["image_b64"])).hexdigest(),
        "derivative_image": derivative,
        "consequential_plan": plan,
        "fixture_type": "synthetic_nonclinical",
    }
    w["value_id"] = content_id(w)
    consumers = DERIVATIVE_CONSUMERS if derivative_consumers is None else set(derivative_consumers)
    release_allowed = requester in consumers
    release = admission(release_allowed, "mock_derivative_allow" if release_allowed
                        else "mock_derivative_denied")
    if release_allowed:
        release.update({"governed_value_id": w["value_id"],
                        "governed_value_binding_result": "verified"})
    # W's content identifier is itself potentially observable metadata:
    # do not disclose it when consume_derivative is DENY.
    response.update({"release_admission": release, "released": release_allowed})
    if not release_allowed and hal_decider is not None:
        # Suppress even metadata-only advisory text on mock consumption denial.
        response["agent_decision"].pop("advisory_plan", None)
    audit = {"event_type": "mode1b_mock_derivative_release",
             "requester": requester, "allow": release_allowed,
             "model_provider": metrics.get("provider"), "model_status": metrics.get("status")}
    if release_allowed:
        audit.update({"governed_value_id": w["value_id"], "plan_status": plan["status"]})
    events.append(audit)
    if release_allowed:
        if content_id(w) != w["value_id"] or release["governed_value_id"] != w["value_id"]:
            raise RuntimeError("governed_value_binding_failed")
        # In this synthetic mock, W contains validated action codes plus a bounded,
        # explicitly unverified model interpretation of the scoped text caption.
        response["governed_value_id"] = w["value_id"]
        response["governed_derivative"] = w
        response["planning_diagnostics"] = metrics
        if not source_allowed:
            response.update({"prediction": w, "representation": "derivative", "executed": True})
    return 200, response, events
