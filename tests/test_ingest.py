import sqlite3
from datetime import datetime, timezone

from air_advisor import ingest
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


def test_only_rounded_location_is_sent_and_none_is_saved(monkeypatch):
    sent = []

    def fake(session, path, params):
        sent.append(params)
        if path == "/locations":
            return [station("near", 100, "2026-12-27T05:00:00Z")]
        return [{"value": 80.0, "period": {"datetimeFrom": {"utc": "2026-12-27T05:00:00Z"}}}]

    monkeypatch.setattr(ingest, "api_get", fake)
    conn = sqlite3.connect(":memory:")
    ingest.ingest(conn, None, 12.345678, 45.678912, 2, NOW, log=lambda line: None)

    assert sent[0]["coordinates"] == "12.35,45.68"
    saved = "\n".join(conn.iterdump())
    assert "12.3" not in saved and "45.6" not in saved


def test_stations_beyond_3_km_are_chosen_only_on_request():
    stations = [station("near", 100, "2026-12-27T05:00:00Z"),
                station("far", 9000, "2026-12-27T05:00:00Z")]
    assert [s["name"] for s in ingest.select_stations(stations, NOW)] == ["near"]
    assert len(ingest.select_stations(stations, NOW, include_far=True)) == 2


def test_rate_limit_reply_waits_for_the_reset(monkeypatch):
    class Reply:
        def __init__(self, status):
            self.status_code, self.headers = status, {"x-ratelimit-reset": "45"}

        def raise_for_status(self):
            pass

        def json(self):
            return {"results": []}

    class Session:
        replies = [Reply(429), Reply(200)]

        def get(self, *args, **kwargs):
            return self.replies.pop(0)

    waits = []
    monkeypatch.setattr(ingest.time, "sleep", waits.append)
    assert ingest.api_get(Session(), "/x", {}) == []
    assert waits == [45]
