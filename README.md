# Delhi air advisor

Air quality for Delhi NCR from measured stations, with official health advice.

**Live dashboard: https://digs1998.github.io/delhi-air-advisor/**

## Set up

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"
    playwright install chromium   # for the web page tests
    cp .env.example .env          # add your OpenAQ key
    python -m pytest

## Build the data

    docker build -t delhi-air-advisor .
    docker run --rm --env-file .env -v "$PWD/site/data:/app/site/data" delhi-air-advisor python -m air_advisor.export

This takes about 15 minutes and writes to `site/data/`.

## Publishing

`.github/workflows/deploy.yml` runs every 3 hours, on changes to the app, or by
hand. It needs the `OPENAQ_API_KEY` repository secret and Pages set to "GitHub
Actions". GitHub may start scheduled runs late, and disables them after 60 days
without repository activity.

Data is accessed through OpenAQ (https://openaq.org); the page credits each
provider with the licence OpenAQ records. None is recorded for CPCB.
