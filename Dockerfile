FROM python:3.15-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install ".[llm]" \
 && useradd --create-home --uid 10001 app
COPY evals ./evals
USER app
EXPOSE 8010
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8010/health', timeout=2)" || exit 1
CMD ["qrc", "serve", "--host", "0.0.0.0", "--port", "8010"]
