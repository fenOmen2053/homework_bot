FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HWBOT_STORAGE=postgres
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY hwbot/ ./hwbot/
COPY fonts/ ./fonts/
COPY examples/ ./examples/
COPY run.py .

RUN python -c "from hwbot.main import main; from hwbot.postgres_records import PostgresRecords"

USER 10001:10001
CMD ["python", "run.py"]
