# Local Hal provider switch — AWS-L1 baseline

This installer applies **only** to the byte-identical `mock-hub/hal.py` copied from `onzelf/openhealth-cdi` (`aws-L1`), Git blob `fd9328ff534c78f4bca01e04eac9815bdbd89a2d`. It refuses a different source, previews the changes by default, and creates a local backup on application. It does not access GitHub or AWS.

From the `Frontend_mockup` checkout (branch `mode1b-hal-portability-refactor`):

```bash
python3 /path/to/apply_hal_provider.py mock-hub/hal.py           # show diff only
python3 /path/to/apply_hal_provider.py mock-hub/hal.py --apply  # apply locally
python3 -m py_compile mock-hub/hal.py
git diff -- mock-hub/hal.py
```

## Provider configuration

| Variable | Default | Description |
| --- | --- | --- |
| `HAL_MODEL_PROVIDER` | `openai` | `openai` or `bedrock` |
| `OPENAI_MODEL` | `gpt-5.6-luna` | OpenAI model, existing unchanged path |
| `OPENAI_ENV_FILE` | `/run/secrets/openai.env` | Existing OpenAI secret mount |
| `BEDROCK_MODEL` | `openai.gpt-oss-120b-1:0` | Bedrock model ID |
| `AWS_REGION` | `eu-west-2` | Bedrock region |
| `BEDROCK_MAX_TOKENS` | `512` | Bedrock Converse maxTokens (OpenAI remains 180) |

The existing prompt, action validation, `/decide`, `/tools/blur`, `/dpop/sign`, identity and signing code are unchanged. Bedrock uses `boto3.client('bedrock-runtime').converse(...)` and requires a valid AWS credential chain. If Bedrock returns a truncated or empty response, Hal returns a 502 rather than acting on it.

## Build a separate Bedrock test container

Don't replace the running `hal-baseline` container. Build a second image with the additional `boto3` dependency:

```bash
docker build -t hal-dual-provider -f - mock-hub <<'EOF'
FROM python:3.12-slim
RUN pip install --no-cache-dir cryptography pillow boto3
WORKDIR /app
COPY hal.py /app/hal.py
CMD ["python", "/app/hal.py"]
EOF
```

Authenticate locally (`aws sso login --profile sandbox-18` if required) and run the test container with your existing AWS config mounted read-only:

```bash
docker run -d --rm \
  --name hal-bedrock-local \
  -p 127.0.0.1:18089:8088 \
  -e HAL_MODEL_PROVIDER=bedrock \
  -e AWS_PROFILE=sandbox-18 \
  -e AWS_REGION=eu-west-2 \
  -v "$HOME/.aws:/root/.aws:ro" \
  --tmpfs /var/lib/hal/identity \
  hal-dual-provider
```

Send the same `/decide` JSON used in the OpenAI baseline to `http://localhost:18089/decide`. The JSON response should report `model: openai.gpt-oss-120b-1:0` and `fallback: false` for a valid decision.

These are **local-only** changes; the run requires actual Bedrock permissions and has not been executed against your AWS account. The original AWS-L1 repository and deployment remain unchanged.
