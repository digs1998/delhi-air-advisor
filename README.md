# Delhi air advisor: step 1 (ingestion)

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"
    cp .env.example .env     # add your OpenAQ key, set your LAT and LON
    python -m pytest
    python -m air_advisor.ingest

## Run with Docker

    docker build -t delhi-air-advisor .
    docker run --rm -p 127.0.0.1:8501:8501 --env-file .env -v "$PWD/data:/app/data" delhi-air-advisor

Then open http://localhost:8501. Keep the `127.0.0.1:` part, or other devices on
your network could reach the dashboard. To only fetch data, add
`python -m air_advisor.ingest` to the end of the run command.

## Dashboard

    streamlit run src/air_advisor/dashboard.py

Share your location in the browser, or type coordinates. They are rounded to
about 1 km before being sent to OpenAQ, and are not written to disk.

Only stations within about 3 km count as local. An air quality category is shown
only for local readings from the last 24 hours, marked as delayed after 3.

## Data export for the website (Delhi NCR)

    python -m air_advisor.export          # writes site/data/air.json

With Docker:

    docker run --rm --env-file .env -v "$PWD/site/data:/app/site/data" delhi-air-advisor python -m air_advisor.export

A full run takes several minutes, to stay within OpenAQ's request limits.
