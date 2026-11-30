# OpenHealth — Mode 1B live Hal integration

Branch: `mode1b-hal-portability-refactor` in
[`onzelf/Frontend_mockup`](https://github.com/onzelf/Frontend_mockup/tree/mode1b-hal-portability-refactor).

**Objective:** reuse the **original OpenHealth React dashboard**, its KYO,
holders, source / unbind / release visualization, and Mode 1B request flow;
replace its *simulated Hal action selection* with the **actual standalone Hal
controller and Bedrock reasoner**. The V→W blur endpoint also calls real
Hal. The rest of the demonstration still uses a simulated governance backend.

**Architectural principle:** *Separating Inductive Intelligence from
Institutional Authority.* The reasoner proposes. The controller constrains.
Institutional governance authorizes.

## 1. What is real versus simulated

| Layer | Current implementation |
| --- | --- |
| Existing React dashboard (port **8083**) | **Real UI**, reused from the previous simulator |
| `/mode1b/agent/request` | Existing Mock Hub HTTP endpoint, now connected to live Hal |
| Hal `/decide` | **Real deterministic controller** and **Bedrock gpt-oss-120b reasoner** |
| Hal `/tools/blur` | **Real Hal operation** (28→7→28 BOX / NEAREST) |
| Hal `/identity`, `/dpop/sign` | Real cryptographic Hal endpoints, tested separately |
| KYO, ECT, hospital permissions, admissions, training, Flower predictions | **Simulated**, as in the original Mock Hub |
| V image used by Mock Hub | **Synthetic, nonclinical fixture**, not recorded PathMNIST |
| W envelope, release approval, synthetic consequential plan | **Simulated governance**, not signed institutional decisions |
| AWS OpenHealth deployment | **Untouched** by this repository |

This is an **integration demonstrator**, not a claim of actual
cross-institutional security enforcement or clinical diagnosis.

## 2. Runtime architecture

```text
Existing OpenHealth React dashboard (http://localhost:8083)
  |
  | POST /api/mode1b/agent/request
  v
Nginx (mock-frontend) -- HTTP --> Mock Hub (mock_hub.py)
  |                                 |
  | simulated KYO, ECT and source   | POST /decide
  | / unbind / release admissions   v
  |                             REAL Hal (hal.py)
  |                             - deterministic controller
  |                             - contextual Bedrock reasoner
  |                                 |
  |                              AWS Bedrock
  |
  | Mock Hub calls real Hal POST /tools/blur on source DENY
  | only after simulated unbind ALLOW
  v
Dashboard renders controller action + pre-plan,
simulated source/derivative evidence and release outcome
```

The dashboard does **not** call Hal directly. The Mock Hub sends metadata
only to Hal's `/decide`: request goal, requested tissue, a simulated
source-authorized boolean, and a bounded action set. It sends no pixels,
source captions, inference predictions or private records to the model.

The Mock Hub constructs `available_actions` according to the
PR #11-compatible rule:

- Source ALLOW → `["no_transform"]`.
- Source DENY → `["blur_image", "refuse"]`.

Hal validates that action set and chooses the action without the LLM.
The Bedrock model then generates an advisory-only, pre-inference assessment
and one or two conditional follow-up codes. Controller output remains valid
even when the advisory plan is unavailable.

When the Hub receives `no_transform`, it returns the original *synthetic*
source image and does not manufacture W. For `blur_image`, it performs a
simulated unbind admission, calls real `/tools/blur`, verifies the PNG
signature and digest, then runs simulated derivative-consumption admission.
No W, its identifier, or the advisory plan is exposed to a requester
whose simulated release is denied.

The previously implemented `consequential_plan` inside W remains
**synthetic**, and is explicitly labelled `MOCK` in the UI. It must not
be confused with real Hal's **pre-inference advisory_plan**. These are two
different outputs with different governance status.

## 3. Files and responsibilities

| File | Purpose |
| --- | --- |
| `mock-hub/hal.py` | Portable Hal controller/reasoner, identity and transform |
| `mock-hub/Dockerfile` | Two build targets: standalone `hal` and existing `mock-hub` |
| `mock-hub/compose.hal.yaml` | **Integration stack**: Hal, Mock Hub and original frontend |
| `mock-hub/mock_hub.py` | Original dashboard API and simulated governance; live Hal HTTP bridge |
| `mock-hub/mode1b_sim.py` | Synthetic fixture / governance execution, with injected Hal decision and blur |
| `mock-hub/frontend/src/App.jsx` | Original React dashboard; request flow unchanged |
| `mock-hub/frontend/src/HalDecisionPanel.jsx` | Reused panel for real Hal decision and contextual assessment |
| `mock-hub/nginx-mock.conf` | Original `/api/` proxy with adequate Bedrock timeout |
| `mock-hub/tests/test_real_hal_bridge.py` | Offline action-space, blur and denial invariants |
| `mock-hub/tests/smoke_hal_standalone.py` | Real Hal unit/API smoke and repeatability matrix |
| `mock-hub/tests/smoke_hal_dashboard.py` | **Original dashboard** end-to-end API → Mock Hub → Hal test |
| `mock-hub/HAL-COMPOSE.md` | Short operational procedure |

No separate frontend is built for port 8084.

## 4. AWS SSO prerequisites — local workstation only

Docker Engine/Compose, AWS CLI, Python 3 and a valid SSO profile
`sandbox-18` are required. The user must be permitted to invoke
`openai.gpt-oss-120b-1:0` in `eu-west-2`.

```bash
cd ~/HCL_POC/Frontend_mockup/mock-hub
git pull --ff-only
aws sso login --profile sandbox-18
aws sts get-caller-identity --profile sandbox-18
```

`compose.hal.yaml` binds the host's **live** `~/.aws/sso/cache`
read-write and mounts the remaining AWS configuration read-only.
The container runs as the user's numeric UID/GID, avoiding root-owned SSO
tokens. **No cache copies, mktemp, or manual synchronization.** Do not
commit AWS credentials or pass them through the frontend.

This workstation SSO arrangement is **not** the intended AWS deployment
strategy: use the authorized instance/task IAM execution role in AWS.

## 5. Start, stop and rebuild

First stop the **old separate simulator Compose stack**, if its frontend
already occupies port 8083:

```bash
docker compose -f compose.yaml stop
```

Now start the integrated stack, preserving the **same original dashboard**
at http://localhost:8083/:

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build
```

`compose.hal.yaml` sets project name `hal-bedrock`. Do not start a
second manual `docker run --name hal-bedrock`, and do not use
`--remove-orphans`. Its mock state belongs to this Compose project;
**the legacy project's saved simulated ceremony is not automatically
imported**. Complete mock KYO/ECT/training again after first start.

Useful commands:

```bash
docker compose -f compose.hal.yaml ps
curl -fsS http://127.0.0.1:18089/health
curl -fsS http://127.0.0.1:8083/api/experiments/local-pathmnist-ab-001/status
docker compose -f compose.hal.yaml logs --tail=100 hal mock-hub mock-frontend
```

Stop:

```bash
docker compose -f compose.hal.yaml stop
```

Start again:

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d
```

Rebuild after changes:

```bash
git pull --ff-only
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build
```

Avoid `down -v`, which deletes the separate mock state volume.
The Hal identity is on ephemeral tmpfs and may change across container
recreation; production holder identity requires persistent governed keys.

## 6. Original dashboard demonstration

Open **http://localhost:8083/** (not 8084) and complete:

1. In **Administration**, begin mock KYO, approve Hospital A and B, and
   select the resulting envelope.
2. Mint simulated ECTs for **Audrey, Bob and Hal**.
3. Initialize and run the simulated A+B baseline until its status is
   `completed`.
4. In **User / Model use**, select **Mode 1B → LLM Agent**.
5. Run all four cases:

| Requester | Tissue | Simulated source decision | Real Hal controller action |
| --- | --- | --- | --- |
| Audrey | mucus | ALLOW | `no_transform` |
| Audrey | colorectal adenocarcinoma epithelium | DENY | `blur_image` |
| Bob | colorectal adenocarcinoma epithelium | ALLOW | `no_transform` |
| Bob | mucus | DENY | `blur_image` |

Check the **HAL — CONTROLLER / REASONER** panel in this original dashboard:
it must show the actual model name, controller rationale, pre-inference
assessment and conditional follow-ups, not a synthetic Hal action. The
source, unbind and release indicators are still **mock evidence**.

The additional **MOCK — SYNTHETIC CONSEQUENTIAL PLAN** remains visible
only when a simulated governed W is released. It is not produced by the
new reasoner.

## 7. Tests and acceptance

From `mock-hub/`, after the integrated stack has started:

```bash
# Offline Mock Hub + injected real Hal bridge invariants
python3 -m unittest discover -s tests -v

# Standalone Hal API, image/DPoP smoke, four action/controller cases
python3 tests/smoke_hal_standalone.py

# Repeat each tissue/authority case five times (20 Bedrock decisions)
HAL_TEST_REPEATS=5 python3 tests/smoke_hal_standalone.py

# Original dashboard -> Mock Hub -> real Hal.
# Requires completed mock KYO/ECT/training from section 6.
python3 tests/smoke_hal_dashboard.py
```

**Prior evidence:** on the standalone Hal, the primary 20-case matrix
succeeded 17/20 at 512 tokens, including an observed
`bedrock_incomplete_generation` error. At 1536 tokens it succeeded
20/20. The integrated Compose now defaults to `HAL_MAX_TOKENS=1536`.
This is limited evidence, not a statistical reliability guarantee.

**Still to verify on your workstation:** Docker build, all HTTP tests,
and the four-case browser exercise after connecting the original UI.
Source inspection and repository commits cannot establish those results.

The existing `smoke_mode1b_http.py` is a **legacy simulator-only**
test; it also restarts a service in the default simulator Compose project.
Do not confuse it with the new integrated test.

## 8. API contracts and failure behaviour

`hal.py` provides `GET /health`, `GET /identity`, `POST /decide`,
`POST /tools/blur`, and `POST /dpop/sign`.

The controller applies the bounded action set in order:
`no_transform` if source authorized and offered; `blur_image` if
source denied and offered; `minimal_statistics` if offered;
otherwise `refuse` or a validation error.

The `advisory_plan` has `status`, `stage=pre_inference`,
`advisory_only=true`, `evidence_basis`, optional `assessment`,
and at most two coded `next_steps`. Assessments are truncated to
500 characters and follow-up reasons to 280 characters, including
`...`, without invalidating a valid plan.

No invalid or unoffered action may reach inference or release.
A failed live Hal transport returns a sanitized gateway error.
On Bedrock plan failure, the deterministic controller's action
remains unchanged, and the plan is `unavailable`.
The mock still must independently deny a release when its simulated
consumer rule disallows it.

**Known limitation:** a 28×28 PathMNIST synthetic fixture is not a
whole-slide clinical histopathology image. No diagnosis or grading can
be inferred from this experiment.

## 9. Legacy simulator and future AWS port

The original simulator stack is still available independently via
`compose.yaml` (port 8083), but **not concurrently** with the integrated
stack because both use that port. The simulator supports synthetic
training, state persistence and prewritten consequential planning.
The `mock-hub/compose.bedrock.yaml` override is legacy and invokes
an LLM from the simulated planner, not the new Hal controller/reasoner.

**AWS porting is a separate future PR**, in
[`onzelf/openhealth-cdi`](https://github.com/onzelf/openhealth-cdi).
We have not changed Rachel's repository, local Bedrock modifications,
Docker deployment, IAM roles or live infrastructure.

For the later PR, port the validated `hal.py` into
`src/vfp-core/agents/hal/hal.py`, add `boto3` and Bedrock
execution-role configuration, and selectively port
`HalDecisionPanel.jsx` into the **existing AWS App.jsx**. Preserve
PR #11's Hub-bounded action space and independently enforced
source admission, unbind and derivative consumption. Test the
Hub-to-Hal timeout, DPoP identity continuity, error paths and
non-disclosure using real Gatekeeper evidence (`Test5E` and other
regressions). Do not equate this local simulation with institutional
certification.

The December 3 dry run can proceed against Rachel's existing AWS
baseline. This branch is the independent implementation and testbed
for a later change, not a deployment replacement.
