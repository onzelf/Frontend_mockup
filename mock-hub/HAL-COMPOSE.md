# Standalone Hal (Bedrock) via Docker Compose

This deployment runs **`hal.py` only**, with the deterministic controller
and Bedrock advisory reasoner. It does **not** launch `mock_hub.py`,
`mode1b_sim.py`, or the dashboard. It does not change AWS infrastructure.

Run these commands from `Frontend_mockup/mock-hub`:

```bash
git pull --ff-only
aws sso login --profile sandbox-18

# Create a writable copy of the SSO cache, as used by the previous
# working docker run. Keep the path for later Compose commands.
export HAL_SSO_CACHE_DIR="$(mktemp -d)"
cp -a "$HOME/.aws/sso/cache/." "$HAL_SSO_CACHE_DIR/"

# If migrating from the previous manually started container, stop it
# once so Compose can take ownership of the name and host port.
docker stop hal-bedrock

docker compose -f compose.hal.yaml up -d --build
docker compose -f compose.hal.yaml ps
curl -fsS http://127.0.0.1:18089/health
```

The local `HAL_SSO_CACHE_DIR` must be a **nonempty absolute path to an
existing writable cache directory**. Compose mounts host `~/.aws`
read-only and overlays only the copied cache read-write. This avoids the
SSO token refresh failure observed with a fully read-only `~/.aws` mount.
The environment variable must be set again in new shells; reuse the
same directory or create another copy. Don't commit AWS credentials.
The identity key resides on an ephemeral tmpfs and is regenerated when
the container is recreated.

The Compose service is `hal`, and its container name remains
`hal-bedrock` to ease migration from the original manual run.
`HAL_MODEL_PROVIDER=bedrock`, `HAL_MAX_TOKENS=512`,
`AWS_PROFILE=sandbox-18`, and `AWS_REGION=eu-west-2` are its defaults.
Run `docker compose -f compose.hal.yaml logs --tail=100 hal` for
runtime diagnostics.

Stop only this standalone Hal instance with:

```bash
docker compose -f compose.hal.yaml down
```

The existing `compose.yaml` and `compose.bedrock.yaml` still describe
the **separate simulator/dashboard workflow** and are not used here.
The Dockerfile's default target remains the original mock-hub image;
`compose.hal.yaml` explicitly selects the new `hal` build target.
