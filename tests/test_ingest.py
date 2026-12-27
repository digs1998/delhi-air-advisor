import sqlite3
from datetime import datetime, timezone

from air_advisor.ingest import init_db, nearest_stations, save, to_rows

NOW = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)


def station(name, distance, last, parameter="pm25"):
    return {"name": name, "distance": distance, "datetimeLast": {"utc": last},
            "sensors": [{"id": distance, "parameter": {"name": parameter}}]}


def test_skips_stale_and_wrong_parameter_and_sorts_by_distance():
    found = nearest_stations([
        station("far", 900, "2026-12-27T05:00:00Z"),
        station("stale", 1, "2020-01-01T00:00:00Z"),
        station("no_pm25", 2, "2026-12-27T05:00:00Z", "o3"),
        station("near", 100, "2026-12-27T05:00:00Z"),
    ], NOW)
    assert [s["name"] for s in found] == ["near", "far"]


def test_drops_bad_values():
    record = lambda v: {"value": v, "period": {"datetimeFrom": {"utc": "t"}}}
    assert to_rows(1, [record(None), record(-999), record(80.5)]) == [(1, "t", 80.5)]


def test_rerun_does_not_duplicate():
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    save(conn, [(1, "t", 10.0)])
    save(conn, [(1, "t", 12.0)])
    assert conn.execute("SELECT value FROM pm25").fetchall() == [(12.0,)]
