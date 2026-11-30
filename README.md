# OpenHealth — Mode 1B controller/reasoner research kit

Branch: **`mode1b-hal-portability-refactor`**  
Repository: [`onzelf/Frontend_mockup`](https://github.com/onzelf/Frontend_mockup)

This branch provides a **standalone, live Hal controller and Bedrock reasoner**, a
reuse of the existing OpenHealth React dashboard styling, and repeatable HTTP
tests. The earlier **Mock Hub simulator** is retained as a *separate* workflow
for reference and historical comparison.

**Institutional principle:** *Separating Inductive Intelligence from
Institutional Authority.* The reasoner proposes; the controller constrains;
institutional governance authorizes.

> **Scope boundary.** The new live dashboard calls real Hal, not the Mock Hub.
> Its requester/source-rights matrix is **supplied test metadata**, **not** a
> Gatekeeper admission. It does not perform KYO, ECT minting, Flower inference,
> unbind, derivative consumption, or institutional release. No PathMNIST image
> is inspected by the pre-inference reasoner. This laboratory is not a clinical
> diagnostic tool and is **not** the deployed AWS OpenHealth system.

## 1. Architecture and files

```text
Browser localhost:8084 (live Hal laboratory)
  |
  | GET /api/health; POST /api/decide
  v
Nginx — hal-dashboard (frontend/Dockerfile.hal)
  |
  | Docker Compose internal network, http://hal:8088
  v
Standalone hal.py (Hal controller + Bedrock reasoner)
  |  deterministic, action-bounded controller
  |  advisory-only contextual LLM call
  v
AWS Bedrock gpt-oss-120b (host AWS SSO credentials)

[Separate legacy workflow]
Browser localhost:8083 -> mock-frontend -> mock_hub.py -> mode1b_sim.py
```

The files of interest:

| File | Role |
| --- | --- |
| `mock-hub/hal.py` | Hal identity/DPoP, deterministic controller, bounded contextual reasoner, `/decide`, `/tools/blur` |
| `mock-hub/Dockerfile` | `hal` target plus unchanged original `mock-hub` target |
| `mock-hub/compose.hal.yaml` | Isolated `hal-bedrock` Compose project, Hal and **live** dashboard |
| `mock-hub/frontend/src/HalStandalone.jsx` | New interactive view reusing OpenHealth visual identity |
| `mock-hub/frontend/src/HalDecisionPanel.jsx` | Shared presentation of controller and contextual advisory plan |
| `mock-hub/frontend/src/App.jsx` | **Existing simulator dashboard**, with shared panel imported |
| `mock-hub/frontend/src/main.jsx` | Build-time selection between live laboratory and original dashboard |
| `mock-hub/frontend/Dockerfile.hal` | Builds the React application in live-Hal mode |
| `mock-hub/frontend/nginx-hal.conf` | Only proxies `/api/health` and `/api/decide` to real Hal |
| `mock-hub/tests/smoke_hal_standalone.py` | Standalone controller, model, V→W, identity and validation suite |
| `mock-hub/tests/smoke_hal_dashboard.py` | Browser-facing HTTP proxy contract and live `/decide` check |
| `mock-hub/HAL-COMPOSE.md` | Focused deployment reference |
| `mock-hub/compose.yaml`, `compose.bedrock.yaml` | **Legacy simulator**, separate from live Hal project |

The React dashboard **does not call AWS Bedrock directly**; credentials
remain exclusively server-side inside Hal.

## 2. Prerequisites and credentials

- Ubuntu/Linux with Docker Engine and Docker Compose plugin (`docker compose`).
- AWS CLI, working SSO profile `sandbox-18`, and permission to invoke
  `openai.gpt-oss-120b-1:0` in `eu-west-2`.
- Host AWS configuration under `~/.aws`.
- Port **18089** available for Hal and **8084** for the live dashboard.
- Python 3 for running the local tests; no local `boto3` installation is
  needed for their HTTP mode.

From the repository:

```bash
git switch mode1b-hal-portability-refactor
git pull --ff-only
cd mock-hub
aws sso login --profile sandbox-18
aws sts get-caller-identity --profile sandbox-18
```

The current Compose configuration mounts the *live* host AWS SSO cache
read/write and the remaining `~/.aws` read-only. Hal runs as your
numerical host user, not root, to avoid the earlier root-owned cache files.
**Never copy credentials to a second SSO cache; never commit secrets.**

## 3. Start, inspect, stop and rebuild

Run from **`Frontend_mockup/mock-hub`**.

**Start both the real Hal service and its live dashboard:**

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build
```

Then visit **http://localhost:8084/**. The standalone Hal endpoint is
available at `http://127.0.0.1:18089`.

**Inspect:**

```bash
docker compose -f compose.hal.yaml ps
docker compose -f compose.hal.yaml logs --tail=100 hal
curl -fsS http://127.0.0.1:18089/health
curl -fsS http://127.0.0.1:8084/api/health
```

**Stop:**

```bash
docker compose -f compose.hal.yaml stop
```

**Start already-built services:**

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d
```

**Rebuild after code or frontend changes:**

```bash
git pull --ff-only
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build
```

The project name is fixed to `hal-bedrock` in the Compose file; do not
use another `-p` name or `docker run --name hal-bedrock`. The original
simulator containers are in a different Compose project. Do **not** use
`--remove-orphans` to clean up unrelated simulator services.

The Hal identity uses a temporary in-container directory: recreating the
container may generate a **new holder key and JKT**. This is acceptable for
standalone testing; a real institutionally bound Hal holder must use stable,
governed identity material.

## 4. Hal API and controller contract

Health and identity:

```text
GET /health       -> {"status":"ok","principal":"Hal"}
GET /identity     -> principal, jwk, jkt
POST /decide      -> action, rationale, model, fallback, advisory_plan
POST /tools/blur  -> 28×28 derivative image, MIME type, SHA-256
POST /dpop/sign   -> DPoP token, JKT (requires valid envelope/nonce context)
```

Controller decision rule, in priority order:

1. When the Hub reports source-authorized and offers `no_transform`, select
   `no_transform`.
2. Otherwise, when source is not authorized and `blur_image` is offered,
   select `blur_image` (**candidate**, not authority to derive or release).
3. Otherwise select `minimal_statistics`, if offered.
4. Otherwise select `refuse`, if offered; if none is admissible, reject
   the request.

`available_actions` and `source_representation_authorized` must be
explicitly provided and validated. The **model never chooses the controller
action**. In AWS, the Hub constructs the action space from the Gatekeeper
decision; in this laboratory, the UI supplies a **counterfactual fixture**.

The Bedrock reasoner receives only tissue names and explicitly supplied
permitted metadata; **no image, model prediction, or patient record**.
Its response schema is:

```json
{
  "status": "available",
  "stage": "pre_inference",
  "advisory_only": true,
  "evidence_basis": "request_metadata_only_no_image_observed",
  "assessment": "Contextual, cautious explanation...",
  "next_steps": [
    {"code": "inspect_derivative_if_released", "reason": "Conditional rationale..."}
  ]
}
```

One or two follow-up codes are checked against the selected action's allowed
codes. Overlong free text is truncated, not rejected: assessments are at most
**500 characters**, and follow-up reasons at most **280 characters**
(including `...`). A model failure returns
`advisory_plan.status="unavailable"`, leaving the deterministic action
unchanged. A pre-plan is **not** an admitted or released derivative W.

The source PathMNIST patch in this demo is 28×28; the reasoner must not imply
whole-slide resolution, clinical grading, or diagnostic findings.

## 5. Four-context dashboard experiment

At **http://localhost:8084/** select a test context and click
**RUN LIVE HAL DECISION**. The predefined contexts are:

| Requester | Tissue | Supplied source flag | Offered actions | Controller expectation |
| --- | --- | --- | --- | --- |
| Audrey | mucus | ALLOW | `no_transform` | `no_transform` |
| Audrey | colorectal adenocarcinoma epithelium | DENY | `blur_image, refuse` | `blur_image` |
| Bob | colorectal adenocarcinoma epithelium | ALLOW | `no_transform` | `no_transform` |
| Bob | mucus | DENY | `blur_image, refuse` | `blur_image` |

The requester label is **illustrative only** and is **not sent** to Hal as
proof of identity. The source flag is editable to test counterfactual
authority while keeping tissue constant. Plans should remain tissue-aware,
conditional, and visibly advisory. The UI displays the *actual* model ID,
action, rationale, assessment, and proposed next steps returned by Hal.

Only the two required public endpoints are proxied through the dashboard.
There is no browser-side access to `/dpop/sign` or `/tools/blur`.

## 6. Repeatable tests and acceptance evidence

From `mock-hub/`, after Compose is running:

```bash
# Full standalone suite: health, identity, DPoP, V→W, validation, all
# four controller decisions, reasoner schema, statistics/refusal paths.
python3 tests/smoke_hal_standalone.py

# Repeat each of the four primary contexts 5 times (20 Bedrock calls),
# plus two additional action cases.
HAL_TEST_REPEATS=5 python3 tests/smoke_hal_standalone.py

# Check HTTP routing from dashboard -> Nginx -> live Hal, including /decide.
python3 tests/smoke_hal_dashboard.py
```

**Recorded local result before the dashboard integration:** single-pass
standalone Hal suite PASS; at `HAL_MAX_TOKENS=512` the repeated primary
matrix was **17/20**, with a directly observed
`bedrock_incomplete_generation`. At `1536` tokens it was **20/20**.
Accordingly `compose.hal.yaml` defaults to **1536**. These are
limited experimental observations, not a reliability guarantee.

**Outstanding verification after this integration:** run the HTTP dashboard
test and inspect the rendered page in a browser, including all four
contexts. Source changes and Git commits alone do not establish Docker or
browser test success.

`/tools/blur` in the standalone suite uses a **synthetic** PNG. It checks
the image transformation and digest, not Gatekeeper admission. The DPoP
smoke test confirms response structure, not independent signature
verification.

## 7. Failure diagnosis

| Symptom | First check |
| --- | --- |
| `hal-bedrock` name conflict | Inspect existing container/project; use only `compose.hal.yaml` |
| Bedrock `SSOTokenLoadError` | `aws sso login --profile sandbox-18`, then check host ownership of `~/.aws/sso/cache` |
| Bedrock incomplete generation | Confirm `HAL_MAX_TOKENS=1536` in running container |
| Health PASS, plans `unavailable` | Inspect model provider/cause, not controller |
| Browser unavailable on 8084 | `docker compose -f compose.hal.yaml ps`; inspect `hal-dashboard` logs |
| Dashboard proxied request fails | `curl -i http://127.0.0.1:8084/api/health`, then check proxy log |
| Old Mock Hub unexpectedly visible | Verify port: live Hal **8084**, legacy simulator **8083** |

For a complete, non-sensitive Bedrock transport diagnostic:

```bash
docker exec hal-bedrock python -c 'import hal; print(hal.HAL_MODEL_PROVIDER, hal.HAL_MAX_TOKENS, hal.BEDROCK_REGION)'
```

## 8. Legacy Mock Hub simulator (separate workflow)

The prior dashboard remains available. It uses `mock_hub.py` and
`mode1b_sim.py` and is **not** invoked by `compose.hal.yaml`.

```bash
cd mock-hub
docker compose -f compose.yaml up -d --build
# Browser: http://localhost:8083/
docker compose -f compose.yaml stop
```

The legacy simulator includes synthetic KYO, envelope binding, ECTs,
training, Mode 1B admissions and derivative release. Those mock outputs
do not represent genuine institutional security, independently verified
signatures, real clinical data, or a live Hal invocation. The historical
`compose.bedrock.yaml` adds model calls to **simulation logic**, not to the
standalone controller/reasoner. See `mock-hub/FRONTEND-CONTRACT.md` for
the older dashboard-to-mock-API interface.

The prior React `App.jsx` and its synthetic consequential plan remain
in that *separate* mode. The shared `HalDecisionPanel.jsx` ensures that
the pre-inference Hal plan looks consistent across UI modes, but does not
silently turn simulated governance into real admission.

## 9. AWS handoff — separate future PR

Target codebase: [`onzelf/openhealth-cdi`](https://github.com/onzelf/openhealth-cdi).
**No AWS repo or deployment modifications are part of this branch.**

For a later, separately reviewed integration owned by the AWS team:

1. Port `mock-hub/hal.py` to `src/vfp-core/agents/hal/hal.py`, retaining
   the audited holder identity, DPoP and `/tools/blur` interfaces.
2. Add `boto3` and Bedrock provider configuration to the deployed Hal
   image. On AWS use an appropriate **IAM execution role**, not a copied
   local SSO profile.
3. Ensure the Hub applies the PR #11 action-space contract: source
   ALLOW offers `["no_transform"]`; DENY offers `["blur_image","refuse"]`.
   Keep all Gatekeeper, unbind, and `consume_derivative` checks in the Hub.
4. Reuse the existing AWS dashboard `App.jsx` and **selectively port**
   `HalDecisionPanel.jsx`; do not replace the whole AWS frontend.
5. Verify Hub-to-Hal timeout under Bedrock latency, evidence handling,
   denial non-disclosure, identity continuity, error paths, and the
   governance test suite (`Test5E` and relevant regression checks).
6. Do not expose the pre-inference plan as an authorized released
   representation. Any released plan content needs explicit release
   governance and content binding.

The December 3 AWS dry run may use Rachel's current baseline, including
PR #11 as a separate Hub change. The new Hal architecture should be
delivered through its own later PR after independent validation. This
branch does not assert access to Rachel's uncommitted working tree.

## 10. Research status and limitations

The controller–reasoner separation and standalone tests support a
specific, bounded research claim: **the candidate action can be
deterministically constrained while an inductive model generates
context-specific, non-authoritative follow-up advice**.

They do **not** establish runtime enforcement of a complete
cross-institutional constitutional regime, production security, clinical
competence, model access guarantees, statistically quantified Bedrock
reliability, or release of W. Those claims depend on later integration and
independent evidence.
