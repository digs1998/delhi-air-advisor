# Delhi air advisor: step 1 (ingestion)

    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env     # add your OpenAQ key, set your LAT and LON
    python -m pytest
    python ingest.py
