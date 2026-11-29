# Standalone Hal target. Build with: docker compose -f compose.hal.yaml build
FROM python:3.12-slim AS hal

WORKDIR /app
RUN pip install --no-cache-dir 'boto3>=1.35.0' cryptography pillow
COPY hal.py /app/hal.py
EXPOSE 8088

CMD ["python", "-u", "/app/hal.py"]

# Keep the original mock-hub image as the default Dockerfile target.
FROM python:3.12-slim AS mock-hub

WORKDIR /app
COPY mock_hub.py mode1b_sim.py /app/
RUN pip install --no-cache-dir 'boto3>=1.35.0'

RUN mkdir -p /app/state && chown 65534:65534 /app/state && chmod 2770 /app/state
USER 65534:65534
EXPOSE 18080

CMD ["python", "-u", "/app/mock_hub.py", "--host", "0.0.0.0", "--port", "18080"]
