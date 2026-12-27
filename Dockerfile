FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Copy only what the package needs. Secrets are passed in when the container runs.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf build src pyproject.toml README.md
RUN useradd --create-home app && mkdir -p data site/data && chown -R app data site
USER app
RUN python -m air_advisor.export --page-only
EXPOSE 8000
# Publish the port on 127.0.0.1 (see README) so only this computer can reach it.
CMD ["python", "-m", "http.server", "8000", "--directory", "site"]
