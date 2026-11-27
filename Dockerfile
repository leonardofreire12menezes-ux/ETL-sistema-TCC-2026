# Imagem para rodar a aplicação (o PostgreSQL fica em outro contêiner ou serviço).
FROM python:3.13-slim

# Tesseract com português e inglês para o OCR das regiões em imagem.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-por tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
# As variáveis (DATABASE_URL, SESSION_SECRET_KEY etc.) vêm do ambiente, não da imagem.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
