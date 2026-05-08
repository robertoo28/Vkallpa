FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /uvx /bin/
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev

COPY backend ./backend

EXPOSE 8000

CMD ["uv", "run", "--no-dev", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
