# 1. Build the web page
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build

# 2. The website: Python plus the finished page, without Node.js or the data tools
FROM python:3.14-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt
COPY agent/ agent/
COPY api/ api/
COPY etl/__init__.py etl/normalize.py etl/
COPY eval/__init__.py eval/run_golden.py eval/
COPY data/employer_aliases.csv data/
COPY --from=web /web/dist/ web/dist/
RUN python -m compileall -q agent api etl eval && useradd --create-home app
USER app
# Cloud Run sets PORT. "exec" lets uvicorn receive the stop signal and shut down cleanly.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
