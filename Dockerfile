FROM python:3.14-slim AS deps
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt -r requirements-manuals.txt && pip check

FROM deps AS app
RUN useradd --uid 10001 --no-create-home agent && mkdir -p .local && chown agent .local
COPY src src
COPY models models
COPY web web
COPY data data
COPY scripts scripts
COPY eval eval
USER agent
ENV HOME=/app/.local
CMD ["python", "-m", "src.api"]
