FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Copy only what the package needs. Secrets are passed in when the container runs.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf build src pyproject.toml README.md
COPY .streamlit/config.toml .streamlit/

RUN useradd --create-home app && mkdir -p data site/data && chown -R app data site
USER app
EXPOSE 8501
# Inside the container Streamlit must listen on all interfaces. Publish the port
# on 127.0.0.1 (see README) so that only this computer can reach it.
CMD ["sh", "-c", "exec streamlit run \"$(python -c 'from importlib.util import find_spec; print(find_spec(\"air_advisor.dashboard\").origin)')\" --server.address=0.0.0.0 --server.headless=true"]
