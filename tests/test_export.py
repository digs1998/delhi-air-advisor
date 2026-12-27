"""Export tests. OpenAQ is replaced by fakes, so nothing goes over the network."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from air_advisor import aqi, export, ingest

NOW = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def location(number, sensors=("pm25", "pm10", "no2"), last=NOW):
    return {"name": f"Station {number}", "provider": {"name": "CPCB"},
            "coordinates": {"latitude": 28.6, "longitude": 77.2},
            "datetimeLast": {"utc": stamp(last)},
            "sensors": [{"id": number * 10 + i, "parameter": {"name": n, "units": "µg/m³"}}
                        for i, n in enumerate(sensors)]}


def fake_api(locations, hours=14 * 24, broken=()):
    def get(session, path, params):
        if path == "/locations":
            return locations
        sensor = int(path.split("/")[2])
        if sensor // 10 in broken:
            raise RuntimeError("server error")
        return [{"value": 80.0, "period": {"datetimeFrom": {
            "utc": stamp(NOW - timedelta(hours=i))}}} for i in range(hours)]
    return get


def build(monkeypatch, locations, **kwargs):
    monkeypatch.setattr(ingest, "api_get", fake_api(locations, **kwargs))
    return export.build(None, NOW, log=lambda line: None, pause=0)


def test_file_has_readings_advice_and_history(monkeypatch, tmp_path):
    data = build(monkeypatch, [location(1)])
    export.write(data, tmp_path / "out")
    [entry] = json.loads((tmp_path / "out" / "air.json").read_text())["stations"]
    tile = tmp_path / "out" / "tiles" / f"{entry['tile']}.json"
    [station] = json.loads(tile.read_text())["stations"]
    assert entry["id"] == station["id"] and "pollutants" not in entry

    assert station["kind"] == "Government monitor"
    assert station["licence"] is None
    assert station["overall"]["category"] == "Moderate"
    assert station["latest"] == {"time": stamp(NOW), "pm25": 80.0}
    assert len(station["trend"]) == 7 * 24 + 1
    assert station["typical_by_hour"] == [80.0] * 24
    assert data["advice"]["Moderate"]["general"] == aqi.ADVICE["Moderate"][1]


def test_thin_data_gets_no_aqi_and_no_typical_hours(monkeypatch):
    [station] = build(monkeypatch, [location(1)], hours=5)["stations"]
    assert station["overall"] is None
    assert station["typical_by_hour"] == [None] * 24


def test_stations_silent_for_over_three_days_are_left_out(monkeypatch):
    data = build(monkeypatch, [location(1), location(2, last=NOW - timedelta(days=4))])
    assert [s["name"] for s in data["stations"]] == ["Station 1"]


def test_one_failing_station_does_not_stop_the_export(monkeypatch):
    data = build(monkeypatch, [location(i) for i in range(1, 6)], broken={3})
    assert (len(data["stations"]), data["failed_stations"]) == (4, 1)


def test_refuses_to_publish_when_many_stations_fail(monkeypatch):
    with pytest.raises(SystemExit):
        build(monkeypatch, [location(1), location(2)], broken={2})


def test_far_apart_stations_go_in_different_files(tmp_path):
    mumbai = location(2) | {"coordinates": {"latitude": 18.91, "longitude": 72.81}}
    with pytest.MonkeyPatch.context() as patch:
        data = build(patch, [location(1), mumbai])
    export.write(data, tmp_path)
    assert sorted(p.name for p in (tmp_path / "tiles").iterdir()) == ["18_72.json", "28_76.json"]


def test_only_listed_cities_are_read_and_tier_1_comes_last(monkeypatch):
    def at(number, lat, lon):
        return location(number) | {"coordinates": {"latitude": lat, "longitude": lon}}

    delhi, jaipur, nowhere = at(1, 28.65, 77.23), at(2, 26.92, 75.79), at(3, 24.0, 81.0)
    monkeypatch.setattr(ingest, "api_get", fake_api([delhi, jaipur, nowhere]))
    found = export.find_stations(None, NOW)
    assert [s["name"] for s in found] == ["Station 2", "Station 1"]


def test_requests_stay_under_the_hourly_limit():
    assert 3600 / export.PAUSE_SECONDS < 2000


def test_advice_covers_every_category():
    assert set(aqi.ADVICE) == {band[2] for band in aqi.BANDS} | {aqi.SEVERE[0]}


def test_page_is_copied_next_to_the_data(tmp_path):
    export.copy_page(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {"index.html", "app.js", "style.css"}


@pytest.mark.parametrize("latest, average, category", [
    (239, 150, "Very Poor"),
    (20, 150, "Very Poor"),   # one clean hour must not hide a bad day
    (239, 20, "Very Poor"),
    (20, 25, "Good")])
def test_indicative_category_takes_the_worse_of_latest_and_average(latest, average, category):
    rows = [{"pollutant": "pm25", "category": None, "average": average}]
    assert export.indicative(latest, rows)["category"] == category


def test_no_indicative_category_when_there_is_a_real_one():
    rows = [{"pollutant": "pm25", "category": "Poor", "average": 100}]
    assert export.indicative(100, rows) is None
