FROM python:3.12-slim

WORKDIR /workspace/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY ml/__init__.py ./ml/__init__.py
COPY ml/analysis ./ml/analysis
COPY ml/chat ./ml/chat
COPY datasets/process.schema.json datasets/to_be.schema.json /workspace/datasets/
COPY backend/alembic.ini .
COPY backend/migrations ./migrations

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
