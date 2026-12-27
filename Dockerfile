FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only what the app needs. Secrets are passed in when the container runs.
COPY ingest.py .

RUN useradd --create-home app && mkdir data && chown app data
USER app
CMD ["python", "ingest.py"]
