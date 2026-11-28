# OpenHealth frontend development kit

## Purpose

This repo is a **portable, independent, all-in-one development kit**. It contains the standalone mock Hub and the **old OpenHealth dashboard** used as a reference client. The frontend engineer **must first build and run the included old dashboard** and validate it against the mock Hub. Only then should they develop a replacement dashboard.

The kit builds its Docker images from the source files in this directory. It does **not** require an existing `fcac/frontend:local` image, an OpenHealth checkout, the `fc` Docker network, AWS, Flower, issuers, Redis, or a real Hub. Docker must be installed; downloading standard base images and application dependencies during the initial build may require Internet access.

This mock simulates behavior; KYO approvals, envelopes, ECTs, model training, metrics, and admission decisions are not genuine security or ML operations.

## 1. Extract and identify the working directory

Open a terminal **inside the`mock-hub/` directory**, where `compose.yaml` is located. **Every `docker-compose` command below must be executed from that directory.** Do not run these commands from `frontend/` or from a separate OpenHealth deployment.


The tree structure is as follows:

```text
mock-hub/
├── FRONTEND-CONTRACT.md
├── mock_hub.py
├── Dockerfile                  # builds the Python mock Hub
├── compose.yaml               # builds and starts both services
├── nginx-mock.conf            # proxies /api/ to the mock Hub
└── frontend/
    ├── Dockerfile              # builds the included old dashboard
    ├── package.json
    ├── package-lock.json
    ├── index.html
    ├── vite.config.js
    ├── src/                    # complete old-dashboard source
    └── ...                     # its other local assets and files
```

```bash
git clone https://github.com/onzelf/Frontend_mockup.git
cd Frontend_mockup/mock-hub
```

The **old dashboard in this kit does not require WebCrypto or `holderCrypto.js`**. Do not add that module or replace the included dashboard with a different frontend revision. The `frontend/` tree must contain all files imported by its own source.

## 2. Mandatory first test — build and run the OLD dashboard

Prerequisites are Docker Engine and **`docker-compose`**. Ensure host port **8083** is available.

From `mock-hub/`, run:

```sh
docker-compose build --no-cache
docker-compose up -d
docker-compose ps
```

The build must produce both services:

- **`mock-hub`** — Python API simulator, accessible to the dashboard as `http://mock-hub:18080` on an isolated Compose network.
- **`mock-frontend`** — the included old React dashboard built from `./frontend/`, served by Nginx on host port **8083**.

Open **http://localhost:8083/**. This must display the **OLD dashboard**, not a new or independently developed frontend.

Verify that its Nginx proxy connects to the mock Hub:

```sh
curl -fsS http://localhost:8083/api/experiments/local-pathmnist-ab-001/status
curl -fsS http://localhost:8083/api/administration/boundary
```

Both should return JSON. The active `/api/` proxy must forward to `http://mock-hub:18080/` (configured in `nginx-mock.conf`, mounted at `/etc/nginx/conf.d/default.conf` by Compose). The real Hub and existing OpenHealth containers are **not** involved.

## 3. Mandatory reference-dashboard acceptance test

In the **old dashboard on port 8083**:

1. **KYO** — Begin the ceremony. Enter any six-digit code for Hospital A and approve, then enter a six-digit code for Hospital B and approve. Confirm an envelope such as `mock-envelope-001` is created.
2. **Envelope** — Select that envelope. Confirm **Bound = Yes**.
3. **Holders and ECT** — The relevant holder identities are Audrey, Bob, Charlie, and Hal, with scenario-appropriate visibility. Hospital organization identifiers (`hospital-a`, `hospital-b`) must not appear as duplicate people. Mint simulated ECTs for Audrey and Bob.
4. **A+B training** — Choose the A+B baseline, initialize training, and start it. Verify progress to `completed` and the appearance of metrics and events. Flower client registration is simulated independently of holder ECT minting.
5. **Mode 1A** — If this scenario is tested, Hospital C is an additional simulated **training client**, not another KYO issuer.
6. **Inference** — Check the holder selection and request path as far as supported by the included old dashboard. Record any limitation rather than claiming that the complete browser inference flow has passed.

**Scope of verification.** KYO, envelope creation, ECT minting, and simulated training were exercised with the reference dashboard during preparation of the kit. The mock API's inference decisions can be tested independently. Do not infer genuine cryptographic validity or successful browser-side inference solely from API-level ALLOW/DENY results. The old dashboard is a reference and is not the replacement deliverable.

If the services fail, inspect:

```sh
docker-compose logs --tail=100 mock-hub mock-frontend
```

## 4. Only after the old dashboard passes — develop the NEW frontend

Use `FRONTEND-CONTRACT.md` as the API specification. The new frontend should send requests to same-origin `/api/...` paths. It can use the packaged mock Hub without access to the real OpenHealth system.

For local development without Docker, from `mock-hub/` start:

```sh
python3 mock_hub.py
```

By default it listens on `127.0.0.1:18080`. In the **new project's** `vite.config.js`, add the following proxy configuration (merge it into the project's existing Vite configuration as needed):

```js
server: {
  port: 5173,
  proxy: {
    '/api': {
      target: 'http://127.0.0.1:18080',
      changeOrigin: true,
      rewrite: (path) => path.replace(/^\/api(?=\/|$)/, ''),
    },
  },
},
```

Use `VITE_RUN_ID=local-pathmnist-ab-001` for the mock experiment. The standalone Python process is an **alternative** to the Docker mock service, not an additional requirement for the old-dashboard test. Simulated ECTs are not real credentials; do not transfer mock shortcuts into production security code.

## 5. Stop the kit

From the same `mock-hub/` directory:

```sh
docker-compose down
```

This removes only the kit's Compose containers and network, not the existing OpenHealth deployment.

## Distribution check

Extract it into a fresh directory and repeat **Section 2** from that extraction. A successful run must build both images from the extracted sources and display the old dashboard at `http://localhost:8083/` without relying on any preexisting OpenHealth images or files outside the archive.


## Mode 1B governed planning simulation (experimental branch)

Branch: `mode1b-governed-planning-sim`. **Keep the original two Docker
containers and existing ICE/BADGE UI tests.** No changes are made to L0,
AWS or PR #11.

The extended `POST /mode1b/agent/request` uses a simulated Gatekeeper
matrix, a deterministic synthetic V (28x28 pixels), mock Hal inference,
lossy V→W (7x7 BOX then 28x28 NEAREST), a content-addressed W, an
independent `consume_derivative` admission, and a plan shown under
the existing LLM-agent request button.

**No recorded PathMNIST images or authentic classifier scores are yet
bundled**. Images are explicitly tagged `synthetic_nonclinical`; replace
these with properly sourced recorded fixtures before making claims about
PathMNIST model behaviour. The KYO/ECT, admission IDs and content checks
are mocked, not cryptographic security guarantees.

### Run the offline governance tests

```bash
git switch mode1b-governed-planning-sim
python3 -m unittest discover -s mock-hub/tests -v
cd mock-hub
docker compose up --build -d
docker compose ps
```

Open http://localhost:8083 and complete the existing KYO, envelope,
holder ECT and A+B training simulation. Choose Mode 1B → LLM Agent and
run Audrey/mucus, Audrey/cancer, Bob/cancer and Bob/mucus.
Charlie/cancer can be checked through the API (Charlie is intentionally
not in the normal requester's UI selector).

At the end:

```bash
docker compose down
```

### Model provider selection

By default `HAL_MODEL_PROVIDER=mock` produces deterministic *plan-code*
selections, with no external API. For OpenAI, put this in a local,
untracked `mock-hub/.env` (chmod 600):

```dotenv
HAL_MODEL_PROVIDER=openai
OPENAI_API_KEY=YOUR_LOCAL_KEY
OPENAI_MODEL=gpt-5.6-luna
HAL_MAX_TOKENS=512
```

Start the same Compose services with `docker compose up --build -d`.
Never place the key in frontend source or commit the local .env.

For Bedrock, first authenticate on the **Ubuntu host** with the existing
AWS SSO profile and verify the expected account/assumed role:

```bash
aws sso login --profile sandbox-18
aws sts get-caller-identity --profile sandbox-18
```

Then use the optional Compose override which mounts `~/.aws`
read-only; no additional service is created. The host UID allows
reading owner-protected SSO cache files, while group 65534 can access
the mock state volume:

```bash
AWS_PROFILE=sandbox-18 LOCAL_UID="$(id -u)" \
  docker compose -f compose.yaml -f compose.bedrock.yaml up -d --build --force-recreate mock-hub
```

The default Bedrock model is `openai.gpt-oss-120b-1:0` in `eu-west-2`;
confirm that your AWS account has permission in that region and override
`BEDROCK_MODEL`/`AWS_REGION` if needed. The override does not inject an
OpenAI API key into the Bedrock-only container. Do not commit credentials.

### Persistence across provider changes

The mock stores **simulated** KYO, envelope, ECT, training state and
a bounded event trail in the Docker named volume `mock-hub-state`.
This is not real cryptographic evidence. State is written atomically,
and a corrupt or mismatched state causes startup to fail rather than
silently recreating authorisations. A running simulated training
sequence resumes from its wall-clock start time.

The first deployment of this persistence feature **cannot import
pre-existing in-memory state** from the old container. Complete the
mock KYO/training once after updating the branch. Subsequent
`docker compose up -d --force-recreate mock-hub` and provider switches
preserve the selected envelope and ready mock ECTs. Avoid
`docker compose down -v`, which intentionally deletes the volume.

Run the live restart test with:

```bash
python3 tests/smoke_mode1b_http.py
```

This command resets the mock KYO ceremony, then restarts `mock-hub`
and verifies that the simulated governance context survives. It is a
destructive **mock-only** test, not a read-only inspection.

### Mode 1B contract and limitations

- A source ALLOW can return V unchanged and, **independently**, a governed W.
- A source DENY can return W only after Unbind ALLOW and consumption ALLOW.
- Charlie receives neither W nor the planning text under consumption DENY.
- The *entire* released W includes the limited plan and is content-addressed.
- A denied W hides its image, text **and content identifier**.
- Hal never sees V or its source-derived annotations. It receives permitted
  request and governance metadata and proposes **one or two enumerated steps**.
  The Hub maps those codes to vetted advisory text.
- The model response cannot create authority, execute a follow-up, alter
  Unbind or release decisions, or append unrestricted prose to W.
- Invalid model output yields `plan.status=unavailable`; the already
  independently authorised lossy image may still be released.
- A context reset during an external model call aborts that request.

This is a *governance-aware planning scaffold*, not yet a demonstration of
image-based semantic understanding or a general security proof. It is
deliberately more restrictive than free-form model generation to preserve
the non-disclosure invariant.

Run the existing KYO/ECT and dashboard acceptance tests in addition to the
new unit tests. GitHub Actions contains an optional branch workflow for
offline tests and a React build; its execution must be verified separately.
