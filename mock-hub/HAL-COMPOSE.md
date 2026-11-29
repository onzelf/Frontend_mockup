# Standalone Bedrock Hal via Docker Compose

This starts **hal.py only**, not the Mock Hub simulator or frontend.
It does not change AWS infrastructure.

From `Frontend_mockup/mock-hub`:

```bash
git pull --ff-only
aws sso login --profile sandbox-18
aws sts get-caller-identity --profile sandbox-18

# One-time migration from the former Compose configuration:
# docker compose -p hal-bedrock -f compose.hal.yaml down
# (This is only needed if the old hal-bedrock container already exists.)

LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" \
  docker compose -f compose.hal.yaml up -d --build

curl -fsS http://127.0.0.1:18089/health
python3 tests/smoke_hal_standalone.py
```

`compose.hal.yaml` sets project name `hal-bedrock`; there is no need
for `-p`. It binds the host's **live** `~/.aws/sso/cache` read/write,
while mounting the rest of `~/.aws` read-only under `/aws/.aws`.
Hal runs with the host's numeric UID/GID (pass `LOCAL_UID` and
`LOCAL_GID` as shown), so SSO refreshes do not create root-owned files.
The DPoP holder identity uses an ephemeral tmpfs owned by that same UID.
No cache copying or `HAL_SSO_CACHE_DIR` variable is needed.

Start (already built):

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" docker compose -f compose.hal.yaml up -d
```

Stop:

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" docker compose -f compose.hal.yaml stop
```

Rebuild after `hal.py` changes:

```bash
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" docker compose -f compose.hal.yaml up -d --build
```

Troubleshooting:

```bash
docker compose -f compose.hal.yaml logs --tail=100 hal
```

If Bedrock reports expired SSO credentials, authenticate on the host
again with `aws sso login --profile sandbox-18`; no cache copying is
necessary. Existing root-owned files in the host cache (if any) may
need ownership repaired once, but only after confirming their ownership.

The original `compose.yaml` and `compose.bedrock.yaml` target the
separate simulator/dashboard workflow. The Dockerfile's default image
target remains the original Mock Hub; the standalone file explicitly
builds target `hal`.
