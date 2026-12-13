FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt requirements-ml.txt ./

# CPU-only torch keeps the image ~2 GB smaller than the CUDA default.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir -r requirements.txt -r requirements-ml.txt

COPY app ./app

# Bake the embedding model into the image: deterministic, offline startup.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

# SQLite metadata store lives on a mounted volume for persistence.
ENV SEARCHLAB_VESPA_QUERY_URL=http://vespa:8080 \
    SEARCHLAB_VESPA_CONFIG_URL=http://vespa:19071 \
    SEARCHLAB_SQLITE_PATH=/data/searchlab.db

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
