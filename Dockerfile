FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY frontend frontend
WORKDIR /srv/backend
ENV DATABASE_URL=sqlite:///./demo.db
# Без заданного JWT_SECRET при каждом запуске создаётся случайный: подделать токен по коду из репозитория нельзя.
CMD ["sh", "-c", "export JWT_SECRET=${JWT_SECRET:-$(python -c 'import secrets;print(secrets.token_urlsafe(48))')} && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
