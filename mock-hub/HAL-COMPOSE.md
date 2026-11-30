# Live standalone Hal and dashboard — Compose quick reference

This is a two-service **standalone laboratory**, not the Mock Hub simulator
and not the institutional AWS OpenHealth deployment.

- `hal` runs `hal.py` (controller + Bedrock reasoner), localhost **18089**.
- `hal-dashboard` serves the reused OpenHealth React styling and calls
  live Hal via the private Compose network, localhost **8084**.
- `mock_hub.py`, `mode1b_sim.py`, KYO and Gatekeeper are **not involved**.
- Existing legacy Mock Hub/dashboard Compose remains separate on 8083.

From `Frontend_mockup/mock-hub`:

```bash
git pull --ff-only
aws sso login --profile sandbox-18
aws sts get-caller-identity --profile sandbox-18

LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build

curl -fsS http://127.0.0.1:18089/health
curl -fsS http://127.0.0.1:8084/api/health
python3 tests/smoke_hal_standalone.py
python3 tests/smoke_hal_dashboard.py
HAL_TEST_REPEATS=5 python3 tests/smoke_hal_standalone.py
```

Open http://localhost:8084/ to select the four institutional
**counterfactual fixtures** and view live `agent_decision` and
`advisory_plan`. Source authorization in this view is an **input to
Hal**, not an actual signed admission. No image is inferred from or released
by the dashboard.

**Start** (after first build):

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d
```

**Stop**:

```bash
docker compose -f compose.hal.yaml stop
```

**Rebuild after source updates**:

```bash
git pull --ff-only
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build
```

**Inspect**:

```bash
docker compose -f compose.hal.yaml ps
docker compose -f compose.hal.yaml logs --tail=100 hal hal-dashboard
```

The Compose project name is defined as `hal-bedrock`. **Do not use**
`-p` with another project name or `docker run --name hal-bedrock`.
The live host `~/.aws/sso/cache` is writable inside the container,
and the remainder of `~/.aws` is mounted read-only. Hal runs as the
host UID/GID supplied above so it does not create root-owned cache files.
There is no second cache, `mktemp`, `cp -a`, or
`HAL_SSO_CACHE_DIR`. On SSO expiration, repeat
`aws sso login --profile sandbox-18` on the host.

The Bedrock model defaults to `openai.gpt-oss-120b-1:0` in
`eu-west-2`, and the output-token budget defaults to **1536**.
Previous 512-token experiments had intermittent incomplete generations.
This does not guarantee reliability at 1536; repeat the matrix.

The Hal identity resides on a temporary volume and changes on container
recreation. That is appropriate only for local, standalone testing.

For architecture, test semantics, historical observations, limitations and
the future AWS handoff, see the repository root `README.md`.
