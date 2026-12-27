"""Build the website's data file for Delhi NCR: `python -m air_advisor.export`.

The website is generated into site/: the files from web/ plus site/data/air.json.
Add --page-only to copy just the web files.

One file holds every station, so the browser can pick the nearest one itself and
no visitor's location is ever sent anywhere.
"""
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from air_advisor import aqi, ingest

# min longitude, min latitude, max longitude, max latitude
NCR = "76.80,28.20,77.60,28.90"
HISTORY_DAYS = 14   # one request per sensor (14 x 24 hours fits in one page)
TREND_DAYS = 7
MIN_SAMPLES = 7     # days needed before an hour of the day counts as "typical"
PAUSE_SECONDS = 1.1  # stay under 60 requests a minute
SITE = "site"
OUTPUT = "site/data/air.json"
WEB = Path(__file__).parent / "web"
IST = ZoneInfo("Asia/Kolkata")
KINDS = {"CPCB": "Government monitor", "AirGradient": "Low-cost sensor"}


def find_stations(session, now):
    locations, page = [], 1
    while True:
        results = ingest.api_get(session, "/locations", {
            "bbox": NCR, "limit": ingest.PAGE_SIZE, "page": page})
        locations += results
        if len(results) < ingest.PAGE_SIZE:
            break
        page += 1
    return ingest.nearest_stations(locations, now, count=None,
                                   max_age_hours=ingest.OLDEST_HOURS)


def typical_by_hour(rows):
    """Average PM2.5 for each hour of the day (IST); None where data is thin."""
    hours = [[] for _ in range(24)]
    for _, stamp, value in rows:
        hours[ingest.parse(stamp).astimezone(IST).hour].append(value)
    return [round(sum(v) / len(v), 1) if len(v) >= MIN_SAMPLES else None
            for v in hours]


def indicative(latest, rows):
    """A rough category for a station with too few hours for a real one. Uses the
    higher of the latest hour and the average of the hours we have, so that one
    clean hour cannot make a bad day look safe."""
    pm25 = next((r for r in rows if r["pollutant"] == "pm25"), None)
    if pm25 and pm25["category"]:
        return None
    value = max(latest, pm25["average"] if pm25 else latest)
    return {"category": aqi.classify(value)[1], "pm25": round(value, 1)}


def station_record(session, station, now, pause):
    """Everything the page shows for one station, or None if it has no PM2.5."""
    start = now - timedelta(days=HISTORY_DAYS)
    conn = sqlite3.connect(":memory:")
    ingest.init_db(conn)

    def fetch(sensor_id):
        time.sleep(pause)
        return ingest.to_rows(sensor_id, ingest.fetch_hours(session, sensor_id, start, now))

    pm25 = sorted(fetch(station["sensor_id"]), key=lambda r: r[1])
    if not pm25:
        return None
    ingest.save(conn, pm25)
    for sensor_id, parameter in station["others"]:
        conn.executemany("INSERT OR REPLACE INTO pollutants VALUES (?, ?, ?, ?)",
                         [(station["sensor_id"], parameter, hour, value)
                          for _, hour, value in fetch(sensor_id)])

    latest_hour, latest_value = pm25[-1][1], pm25[-1][2]
    rows = aqi.pollutant_rows(conn, station["sensor_id"], ingest.parse(latest_hour))
    for row in rows:
        row.pop("statement")
        row["average"] = round(row["average"], 2)
    result = aqi.overall(rows)
    since = (now - timedelta(days=TREND_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "id": station["sensor_id"],
        "name": station["name"],
        "lat": station["coordinates"].get("latitude"),
        "lon": station["coordinates"].get("longitude"),
        "source": station["source"],
        "licence": ", ".join(station["licences"]) or None,
        "kind": KINDS.get(station["source"], "Other monitor"),
        "latest": {"time": latest_hour, "pm25": latest_value},
        "pollutants": rows,
        "overall": result and {k: result[k] for k in ("sub_index", "category", "main")},
        "indicative": None if result else indicative(latest_value, rows),
        "trend": [[hour, value] for _, hour, value in pm25 if hour >= since],
        "typical_by_hour": typical_by_hour(pm25),
    }


def build(session, now, log=print, pause=PAUSE_SECONDS):
    found = find_stations(session, now)
    log(f"{len(found)} stations reported PM2.5 in the last {ingest.OLDEST_HOURS} hours")
    stations, failed = [], 0
    for number, station in enumerate(found, 1):
        try:
            record = station_record(session, station, now, pause)
        except Exception as error:  # one bad station must not stop the rest
            failed += 1
            log(f"{number}/{len(found)} {station['name']}: failed ({type(error).__name__})")
            continue
        if record and record["lat"] is not None:
            stations.append(record)
        log(f"{number}/{len(found)} {station['name']}")
    if not stations or failed > len(found) / 4:
        raise SystemExit(f"Not publishing: {len(stations)} stations read, {failed} failed.")
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "region": "Delhi NCR",
        "failed_stations": failed,
        "sources": {"data": "https://openaq.org", "advice": aqi.ADVICE_URL,
                    "limits": aqi.BREAKPOINTS_URL, "statements": aqi.STATEMENTS_URL},
        "advice": {name: dict(zip(("consequence", "general", "vulnerable"), text))
                   for name, text in aqi.ADVICE.items()},
        "stations": stations,
    }


def write(data, path=OUTPUT):
    """Write in one step, so a half-written file is never published."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    os.replace(partial, path)


def copy_page(folder=SITE):
    shutil.copytree(WEB, folder, dirs_exist_ok=True)


def main():
    copy_page()
    if "--page-only" in sys.argv[1:]:
        print(f"Copied the web page to {SITE}/")
        return
    session = ingest.settings()[0]
    data = build(session, datetime.now(timezone.utc))
    write(data)
    print(f"Wrote {OUTPUT}: {len(data['stations'])} stations")


if __name__ == "__main__":
    main()
