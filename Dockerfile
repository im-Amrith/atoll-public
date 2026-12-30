# Builds the web page, then a small server that serves it. Render builds this from the repository.
FROM node:22-slim AS page
WORKDIR /page
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 ATOLL_HOSTED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/atoll/ backend/atoll/
COPY scripts/new_owner_key.py scripts/new_owner_key.py
COPY --from=page /page/dist/ frontend/dist/
# Compiled now, so that a slow server does not have to do it on every start.
RUN python -m compileall -q backend/atoll && useradd --no-create-home atoll
USER atoll
EXPOSE 10000
CMD ["sh", "-c", "exec python -m uvicorn atoll.api:app --app-dir backend --host 0.0.0.0 --port ${PORT:-10000} --timeout-graceful-shutdown 3 --no-access-log"]
