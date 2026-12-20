FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && \
    pip install -r ./backend/requirements.txt pyjwt bcrypt

COPY backend ./backend

EXPOSE 8000

CMD ["sh", "-c", "python -m backend.migrate_week2 && python -m backend.migrate_week3 && python -m backend.migrate_week4 && uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
