# Delhi air advisor: step 1 (ingestion)

Air quality for Delhi NCR from measured stations, with official health advice.

## Set up

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"
    playwright install chromium   # for the web page tests
    cp .env.example .env          # add your OpenAQ key
    python -m pytest

## Run the website

    python -m air_advisor.export                  # builds site/ with the data (about 15 minutes)
    python -m http.server 8000 --bind 127.0.0.1 --directory site

Then open http://localhost:8000.

## With Docker

    docker build -t delhi-air-advisor .
    docker run --rm --env-file .env -v "$PWD/site/data:/app/site/data" delhi-air-advisor python -m air_advisor.export
    docker run --rm -p 127.0.0.1:8000:8000 -v "$PWD/site/data:/app/site/data" delhi-air-advisor

Keep the `127.0.0.1:` part, so other devices on your network cannot reach it.

## Publishing

`.github/workflows/deploy.yml` runs every 3 hours, on changes to the app, or by
hand. It needs the `OPENAQ_API_KEY` repository secret and Pages set to "GitHub
Actions". GitHub may start scheduled runs late, and disables them after 60 days
without repository activity.

Data is accessed through OpenAQ (https://openaq.org); the page credits each
provider with the licence OpenAQ records. None is recorded for CPCB.
