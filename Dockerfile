FROM python:3.12-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY eval ./eval
RUN uv sync --locked --no-dev --no-editable \
    && mkdir /app/data \
    && chown 10001:10001 /app/data

USER 10001:10001
EXPOSE 8000
CMD ["clinicalquery", "serve", "--host", "0.0.0.0"]
