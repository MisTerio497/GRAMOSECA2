FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY dist/ ./dist/
COPY api/ ./api/
COPY run.py .

RUN groupadd -g 1000 appgroup && \
    useradd -u 1000 -g appgroup -m -s /bin/bash appuser

RUN mkdir -p /app/db /app/output && \
    chown -R appuser:appgroup /app

USER appuser

CMD ["uvicorn", "run:app", "--host", "0.0.0.0", "--port", "8000"]
