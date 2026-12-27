"""Step 1: pull hourly PM2.5 for the stations nearest you into SQLite."""
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

API = "https://api.openaq.org/v3"
PAGE_SIZE = 1000


def api_get(session, path, params):
    """GET with retries for rate limits and temporary server errors."""
    for attempt in range(5):
        response = session.get(f"{API}{path}", params=params, timeout=60)
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(2 ** attempt * 2)
            continue
        response.raise_for_status()
        return response.json()["results"]
    raise RuntimeError(f"Gave up on {path} after 5 attempts")


def nearest_stations(locations, now, count=3, max_age_hours=48):
    """Keep stations that have a PM2.5 sensor AND reported recently."""
    cutoff = now - timedelta(hours=max_age_hours)
    usable = []
    for loc in locations:
        last = (loc.get("datetimeLast") or {}).get("utc")
        if not last or datetime.fromisoformat(last.replace("Z", "+00:00")) < cutoff:
            continue
        for sensor in loc.get("sensors", []):
            if sensor["parameter"]["name"] == "pm25":
                usable.append({"sensor_id": sensor["id"], "name": loc["name"],
                               "distance_m": loc.get("distance") or 0})
                break
    return sorted(usable, key=lambda s: s["distance_m"])[:count]


def to_rows(sensor_id, results):
    """Turn API records into rows, dropping missing and negative values."""
    return [(sensor_id, r["period"]["datetimeFrom"]["utc"], r["value"])
            for r in results
            if r.get("value") is not None and r["value"] >= 0]


def init_db(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS pm25 (
        sensor_id INTEGER, hour_utc TEXT, value REAL,
        PRIMARY KEY (sensor_id, hour_utc))""")


def save(conn, rows):
    """Upsert, so running the script twice never creates duplicates."""
    conn.executemany("INSERT OR REPLACE INTO pm25 VALUES (?, ?, ?)", rows)
    conn.commit()


def fetch_hours(session, sensor_id, start, end):
    page = 1
    while True:
        results = api_get(session, f"/sensors/{sensor_id}/hours", {
            "datetime_from": start.isoformat(), "datetime_to": end.isoformat(),
            "limit": PAGE_SIZE, "page": page})
        yield from results
        if len(results) < PAGE_SIZE:
            return
        page += 1
        time.sleep(1)  # stay under 60 requests a minute


def main():
    load_dotenv()
    session = requests.Session()
    session.headers["X-API-Key"] = os.environ["OPENAQ_API_KEY"]
    lat = float(os.getenv("LAT", "28.6139"))
    lon = float(os.getenv("LON", "77.2090"))
    days = int(os.getenv("BACKFILL_DAYS", "365"))
    now = datetime.now(timezone.utc)

    locations = api_get(session, "/locations", {
        "coordinates": f"{lat},{lon}", "radius": 25000, "limit": PAGE_SIZE})
    stations = nearest_stations(locations, now)
    if not stations:
        raise SystemExit("No recently active PM2.5 station within 25 km.")

    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect("data/air.db")
    init_db(conn)
    start = now - timedelta(days=days)
    for s in stations:
        rows = to_rows(s["sensor_id"], fetch_hours(session, s["sensor_id"], start, now))
        save(conn, rows)
        coverage = len(rows) / (days * 24)
        print(f"{s['name']} ({s['distance_m'] / 1000:.1f} km): "
              f"{len(rows)} hours, {coverage:.0%} coverage")


if __name__ == "__main__":
    main()
