FROM python:3.12-slim

WORKDIR /app
COPY mock_hub.py mode1b_sim.py /app/
RUN pip install --no-cache-dir 'boto3>=1.35.0'

USER 65534:65534
EXPOSE 18080

CMD ["python", "-u", "/app/mock_hub.py", "--host", "0.0.0.0", "--port", "18080"]
