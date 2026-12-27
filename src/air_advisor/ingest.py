"""Step 1: pull hourly PM2.5 for the stations nearest you into SQLite."""
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

API = "https://api.openaq.org/v3"
PAGE_SIZE = 1000
LOCAL_KM = 3
FRESH_HOURS = 3   # older than this is "delayed"
USABLE_HOURS = 24  # delayed readings up to this age still get a category
OLDEST_HOURS = 72
OTHER_POLLUTANTS = {"pm10", "no2", "so2", "co", "o3", "nh3"}
OTHER_DAYS = 3  # covers a 24-hour average for a reading up to 24 hours old


def rounded(lat, lon):
    """About 1 km, so a precise location is never sent to OpenAQ."""
    return round(lat, 2), round(lon, 2)


def parse(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def api_get(session, path, params):
    """GET with retries for rate limits and temporary server errors."""
    for attempt in range(5):
        response = session.get(f"{API}{path}", params=params, timeout=60)
        if response.status_code == 429 or response.status_code >= 500:
            wait = 2 ** attempt * 2
            if response.status_code == 429:  # wait for the limit to reset
                wait = max(wait, int(response.headers.get("x-ratelimit-reset", 60)))
            time.sleep(wait)
            continue
        response.raise_for_status()
        return response.json()["results"]
    raise RuntimeError(f"Gave up on {path} after 5 attempts")


def nearest_stations(locations, now, count=3, max_age_hours=3):
    """Keep stations that have a PM2.5 sensor AND reported recently."""
    cutoff = now - timedelta(hours=max_age_hours)
    usable = []
    for loc in locations:
        last = (loc.get("datetimeLast") or {}).get("utc")
        if not last or datetime.fromisoformat(last.replace("Z", "+00:00")) < cutoff:
            continue
        others = [(x["id"], x["parameter"]["name"]) for x in loc.get("sensors", [])
                  if x["parameter"]["name"] in OTHER_POLLUTANTS
                  and x["parameter"].get("units") == "µg/m³"]
        for sensor in loc.get("sensors", []):
            if sensor["parameter"]["name"] == "pm25":
                usable.append({"sensor_id": sensor["id"], "name": loc["name"],
                               "source": (loc.get("provider") or {}).get("name") or "unknown",
                               "distance_m": loc.get("distance") or 0,
                               "coordinates": loc.get("coordinates") or {},
                               "licences": [x["name"] for x in loc.get("licenses") or []],
                               "others": others})
                break
    return sorted(usable, key=lambda s: s["distance_m"])[:count]


def select_stations(locations, now, include_far=False):
    """Stations within LOCAL_KM, recent or not. Farther ones only on request,
    and only if recent."""
    def local(s):
        return s["distance_m"] <= LOCAL_KM * 1000

    fresh = nearest_stations(locations, now, count=None, max_age_hours=FRESH_HOURS)
    recent = nearest_stations(locations, now, count=None, max_age_hours=OLDEST_HOURS)
    chosen = [s for s in fresh if local(s)][:3]
    chosen += [s for s in recent if local(s) and s not in fresh][:3]
    if include_far:
        chosen += [s for s in fresh if not local(s)][:3]
    return chosen


def to_rows(sensor_id, results):
    """Turn API records into rows, dropping missing and negative values."""
    return [(sensor_id, r["period"]["datetimeFrom"]["utc"], r["value"])
            for r in results
            if r.get("value") is not None and r["value"] >= 0]


def init_db(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS pm25 (
        sensor_id INTEGER, hour_utc TEXT, value REAL,
        PRIMARY KEY (sensor_id, hour_utc))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS stations (
        sensor_id INTEGER PRIMARY KEY, name TEXT, source TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS pollutants (
        station_id INTEGER, parameter TEXT, hour_utc TEXT, value REAL,
        PRIMARY KEY (station_id, parameter, hour_utc))""")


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


def ingest(conn, session, lat, lon, days, now, log=print, include_far=False):
    """Find nearby stations and save their hourly readings."""
    lat, lon = rounded(lat, lon)  # never send a precise location
    log(f"GET /locations within 25 km of {lat}, {lon}")
    locations = api_get(session, "/locations", {
        "coordinates": f"{lat},{lon}", "radius": 25000, "limit": PAGE_SIZE})
    stations = select_stations(locations, now, include_far)
    log(f"{len(locations)} locations returned, using {len(stations)}")
    init_db(conn)
    start = now - timedelta(days=days)
    for s in stations:
        log(f"GET /sensors/{s['sensor_id']}/hours for {s['name']}, last {days} days")
        rows = to_rows(s["sensor_id"], fetch_hours(session, s["sensor_id"], start, now))
        conn.execute("INSERT OR REPLACE INTO stations VALUES (?, ?, ?)",
                     (s["sensor_id"], s["name"], s["source"]))
        save(conn, rows)
        if s["distance_m"] <= LOCAL_KM * 1000:  # only local stations get an AQI
            save_others(conn, session, s, now, log)
        log(f"{s['name']} ({s['distance_m'] / 1000:.1f} km): "
            f"{len(rows)} hours, {len(rows) / (days * 24):.0%} coverage")
    return stations


def save_others(conn, session, station, now, log):
    """Recent readings of the other AQI pollutants at one station."""
    for sensor_id, parameter in station["others"]:
        log(f"GET /sensors/{sensor_id}/hours for {parameter}")
        time.sleep(1)  # stay under 60 requests a minute
        rows = to_rows(sensor_id, fetch_hours(
            session, sensor_id, now - timedelta(days=OTHER_DAYS), now))
        conn.executemany("INSERT OR REPLACE INTO pollutants VALUES (?, ?, ?, ?)",
                         [(station["sensor_id"], parameter, hour, value)
                          for _, hour, value in rows])
    conn.commit()


def settings():
    """Read the API key and location from the environment or .env."""
    load_dotenv()
    session = requests.Session()
    session.headers["X-API-Key"] = os.environ["OPENAQ_API_KEY"]
    return (session, float(os.getenv("LAT", "28.6139")),
            float(os.getenv("LON", "77.2090")))


def main():
    session, lat, lon = settings()
    days = int(os.getenv("BACKFILL_DAYS", "365"))
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect("data/air.db")
    if not ingest(conn, session, lat, lon, days, datetime.now(timezone.utc)):
        raise SystemExit(f"No PM2.5 station within {LOCAL_KM} km has reported recently.")


if __name__ == "__main__":
    main()
