"""Dashboard tests. OpenAQ is replaced by fakes, so nothing goes over the network."""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from air_advisor import aqi, ingest, location, readings

APP = str(Path(__file__).resolve().parent.parent / "src" / "air_advisor" / "dashboard.py")


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def fake_api(now):
    def get(session, path, params):
        if path == "/locations":
            return [{"name": "Test station", "distance": 1500,
                     "datetimeLast": {"utc": stamp(now)},
                     "sensors": [{"id": 1, "parameter": {"name": "pm25"}}]}]
        return [{"value": 80.0, "period": {"datetimeFrom": {
            "utc": stamp(now - timedelta(hours=1))}}}]
    return get


def test_ingest_logs_queries_and_readings_are_returned(monkeypatch):
    now = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)
    monkeypatch.setattr(ingest, "api_get", fake_api(now))
    conn, log = sqlite3.connect(":memory:"), []
    stations = ingest.ingest(conn, None, 28.6, 77.2, 2, now, log=log.append)

    assert any("/sensors/1/hours" in line for line in log)
    [reading] = readings.latest(conn, now, stations)
    assert (reading["value"], reading["age_hours"], reading["km"]) == (80.0, 1.0, 1.5)
    assert readings.history(conn, now, 7, stations)["Test station"].tolist() == [80.0]


def test_only_rounded_location_is_sent_and_none_is_saved(monkeypatch):
    now = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)
    sent, fake = [], fake_api(now)
    monkeypatch.setattr(ingest, "api_get",
                        lambda s, path, params: sent.append(params) or fake(s, path, params))
    conn = sqlite3.connect(":memory:")
    ingest.ingest(conn, None, 12.345678, 45.678912, 2, now, log=lambda line: None)

    assert sent[0]["coordinates"] == "12.35,45.68"
    saved = "\n".join(conn.iterdump())
    assert "12.3" not in saved and "45.6" not in saved and "distance" not in saved


def open_app(tmp_path, monkeypatch):
    monkeypatch.setenv("AIR_DB", str(tmp_path / "air.db"))
    monkeypatch.setattr(ingest, "settings", lambda: (None, 0.0, 0.0))
    monkeypatch.setattr(ingest, "api_get", fake_api(datetime.now(timezone.utc)))
    return AppTest.from_file(APP, default_timeout=30).run()


def test_nothing_is_fetched_until_a_location_is_given(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch)
    assert not app.exception
    assert "Share your location" in app.info[0].value
    assert not app.metric and not app.status


def test_shared_location_shows_nearby_readings(tmp_path, monkeypatch):
    monkeypatch.setattr(location, "share_location", lambda: (28.61, 77.21))
    app = open_app(tmp_path, monkeypatch)
    assert not app.exception
    assert [(m.label, m.value) for m in app.metric] == [("Test station", "80")]


def test_typed_coordinates_are_rounded(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch)
    app.number_input[0].set_value(28.61394)
    app.number_input[1].set_value(77.20902)
    next(b for b in app.button if b.label == "Use these coordinates").click().run()
    assert not app.exception
    assert app.session_state["place"] == (28.61, 77.21)
    assert app.metric[0].value == "80"


def test_dashboard_shows_category_and_official_statement(tmp_path, monkeypatch):
    monkeypatch.setattr(location, "share_location", lambda: (28.61, 77.21))
    now = datetime.now(timezone.utc)
    hours = [{"value": 80.0, "period": {"datetimeFrom": {
        "utc": stamp(now - timedelta(hours=i))}}} for i in range(1, 25)]
    fake = fake_api(now)
    monkeypatch.setenv("AIR_DB", str(tmp_path / "air.db"))
    monkeypatch.setattr(ingest, "settings", lambda: (None, 0.0, 0.0))
    monkeypatch.setattr(ingest, "api_get", lambda s, path, params:
                        fake(s, path, params) if path == "/locations" else hours)
    app = AppTest.from_file(APP, default_timeout=30).run()

    assert not app.exception
    assert any(m.value == "### Moderate" for m in app.markdown)
    assert any(m.value == aqi.BANDS[2][3] for m in app.markdown)


def open_with_station(tmp_path, monkeypatch, distance, age_hours):
    """A dashboard whose only station is this far away with data this old."""
    last = datetime.now(timezone.utc) - timedelta(hours=age_hours)

    def api(session, path, params):
        if path == "/locations":
            return [{"name": "Only station", "distance": distance,
                     "datetimeLast": {"utc": stamp(last)},
                     "sensors": [{"id": 1, "parameter": {"name": "pm25"}}]}]
        return [{"value": 80.0, "period": {"datetimeFrom": {
            "utc": stamp(last - timedelta(hours=i))}}} for i in range(24)]

    monkeypatch.setattr(location, "share_location", lambda: (28.61, 77.21))
    monkeypatch.setenv("AIR_DB", str(tmp_path / "air.db"))
    monkeypatch.setattr(ingest, "settings", lambda: (None, 0.0, 0.0))
    monkeypatch.setattr(ingest, "api_get", api)
    return AppTest.from_file(APP, default_timeout=30).run()


def categories(app):
    return [m.value for m in app.markdown if m.value.startswith("### ")]


@pytest.mark.parametrize("age, delayed", [(1, False), (5, True), (20, True)])
def test_local_reading_up_to_24_hours_gets_a_category(tmp_path, monkeypatch, age, delayed):
    app = open_with_station(tmp_path, monkeypatch, distance=2600, age_hours=age)
    assert not app.exception
    assert categories(app) == ["### Moderate"]
    assert any(w.value.startswith("Delayed") for w in app.warning) == delayed


def test_reading_older_than_24_hours_gets_no_category(tmp_path, monkeypatch):
    app = open_with_station(tmp_path, monkeypatch, distance=2600, age_hours=30)
    assert not app.exception
    assert "No reading from the last 24 hours" in app.warning[0].value
    assert [m.label for m in app.metric] == ["Only station"]
    assert categories(app) == []


def test_far_station_is_hidden_until_asked_and_never_categorised(tmp_path, monkeypatch):
    app = open_with_station(tmp_path, monkeypatch, distance=9100, age_hours=1)
    assert not app.exception
    assert not app.metric
    app.sidebar.checkbox[0].check().run()
    assert not app.exception
    assert [m.label for m in app.metric] == ["Only station"]
    assert any("not local" in h.value for h in app.subheader)
    assert categories(app) == []


def test_overall_aqi_names_the_main_pollutant(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    values = {1: 45.0, 2: 300.0, 3: 20.0}  # sensor id: PM2.5, PM10, NO2

    def api(session, path, params):
        if path == "/locations":
            return [{"name": "Station", "distance": 1000, "datetimeLast": {"utc": stamp(now)},
                     "sensors": [{"id": i, "parameter": {"name": n, "units": "µg/m³"}}
                                 for i, n in ((1, "pm25"), (2, "pm10"), (3, "no2"))]}]
        value = values[int(path.split("/")[2])]
        return [{"value": value, "period": {"datetimeFrom": {
            "utc": stamp(now - timedelta(hours=i))}}} for i in range(24)]

    monkeypatch.setattr(location, "share_location", lambda: (28.61, 77.21))
    monkeypatch.setenv("AIR_DB", str(tmp_path / "air.db"))
    monkeypatch.setattr(ingest, "settings", lambda: (None, 0.0, 0.0))
    monkeypatch.setattr(ingest, "api_get", api)
    app = AppTest.from_file(APP, default_timeout=30).run()

    assert not app.exception
    assert categories(app) == ["### Poor"]
    assert any("Main pollutant: PM10" in c.value for c in app.caption)
    assert list(app.table[0].value["Pollutant"]) == ["PM10", "PM2.5", "NO₂"]
