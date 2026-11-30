# Original OpenHealth dashboard + real Hal — Compose quick reference

This integration reuses the **existing React dashboard on port 8083**.
There is no separate dashboard on 8084.

`compose.hal.yaml` starts:
- `hal`: real deterministic controller and Bedrock reasoner, localhost 18089.
- `mock-hub`: original Mock Hub with simulated KYO/ECT/admissions,
  forwarding Mode 1B decisions and blur execution to real Hal.
- `mock-frontend`: original OpenHealth dashboard, localhost 8083.

The institutional governance layer and model inference are **simulated**.
Only the Hal controller/reasoner and Hal's blur service are real. The
original synthetic consequential plan remains labelled as such.

From `Frontend_mockup/mock-hub`:

```bash
git pull --ff-only
aws sso login --profile sandbox-18
aws sts get-caller-identity --profile sandbox-18

# The separate legacy simulator also uses 8083; stop it if running.
docker compose -f compose.yaml stop

LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build

docker compose -f compose.hal.yaml ps
curl -fsS http://127.0.0.1:18089/health
curl -fsS http://127.0.0.1:8083/api/experiments/local-pathmnist-ab-001/status
```

Visit **http://localhost:8083/**. Complete a fresh *mock* KYO
ceremony, select the envelope, mint Audrey/Bob/Hal mock ECTs and
complete synthetic A+B training. Then use Mode 1B → LLM Agent
and test Audrey/mucus, Audrey/cancer, Bob/cancer and Bob/mucus.

After the ceremony, run:

```bash
python3 -m unittest discover -s tests -v
python3 tests/smoke_hal_standalone.py
python3 tests/smoke_hal_dashboard.py
HAL_TEST_REPEATS=5 python3 tests/smoke_hal_standalone.py
```

**Start:**

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d
```

**Stop:**

```bash
docker compose -f compose.hal.yaml stop
```

**Rebuild:**

```bash
git pull --ff-only
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build
```

`compose.hal.yaml` uses project name `hal-bedrock`. Do not use
`--remove-orphans` or run a second container named `hal-bedrock`.
The live host SSO cache is mounted read/write, with other AWS files
read-only. There is no copied cache. Bedrock defaults to
`openai.gpt-oss-120b-1:0`, `eu-west-2`, and 1536 output tokens.
If credentials expire, renew with `aws sso login --profile sandbox-18`.

For architecture, API and release semantics, repeatability evidence,
limitations and the future AWS port, see the root `README.md`.
