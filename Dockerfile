FROM python:3.12-slim

WORKDIR /app

# psycopg2-binary is included here so PostgreSQL deployments work out of the box.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt psycopg2-binary

COPY . .

ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
