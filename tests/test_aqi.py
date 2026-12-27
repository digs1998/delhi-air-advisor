import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from air_advisor import aqi, ingest


@pytest.mark.parametrize("pm25, index", [(31, 51), (45, 75), (60, 100)])
def test_matches_worked_examples_from_the_official_report(pm25, index):
    assert aqi.classify(pm25)[0] == index


@pytest.mark.parametrize("pm25, category", [
    (0, "Good"), (30, "Good"), (30.5, "Satisfactory"), (61, "Moderate"),
    (91, "Poor"), (121, "Very Poor"), (250, "Very Poor"), (251, "Severe")])
def test_category_boundaries(pm25, category):
    assert aqi.classify(pm25)[1] == category


def test_severe_has_no_made_up_number():
    assert aqi.classify(400)[0] is None


@pytest.mark.parametrize("pollutant, value, category", [
    ("pm10", 100, "Satisfactory"), ("pm10", 101, "Moderate"), ("pm10", 431, "Severe"),
    ("no2", 40, "Good"), ("so2", 381, "Poor"), ("o3", 169, "Poor"), ("nh3", 201, "Satisfactory"),
    ("co", 1.0, "Good"), ("co", 1.1, "Satisfactory"), ("co", 10.1, "Poor")])
def test_limits_for_each_pollutant(pollutant, value, category):
    assert aqi.classify(value, pollutant)[1] == category


LATEST = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)


def database(**pollutants):
    """database(pm25=(value, hours), ...) with hourly readings ending at LATEST."""
    conn = sqlite3.connect(":memory:")
    ingest.init_db(conn)
    for name, (value, hours) in pollutants.items():
        for i in range(hours):
            hour = (LATEST - timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            if name == "pm25":
                ingest.save(conn, [(1, hour, value)])
            else:
                conn.execute("INSERT INTO pollutants VALUES (1, ?, ?, ?)", (name, hour, value))
    return conn


def rows_for(**pollutants):
    return aqi.pollutant_rows(database(**pollutants), 1, LATEST)


def test_worst_sub_index_is_the_aqi_and_names_the_main_pollutant():
    rows = rows_for(pm25=(45, 24), pm10=(300, 24), no2=(20, 24))
    result = aqi.overall(rows)
    assert (result["category"], result["main"]) == ("Poor", ["pm10"])
    assert [r["pollutant"] for r in rows] == ["pm10", "pm25", "no2"]


@pytest.mark.parametrize("pollutants", [
    {"pm25": (45, 24), "pm10": (90, 24)},                        # only two
    {"no2": (20, 24), "so2": (20, 24), "o3": (20, 24)},          # no particulates
    {"pm25": (45, 24), "pm10": (90, 24), "no2": (20, 15)},       # third too thin
])
def test_no_overall_aqi_without_enough_data(pollutants):
    assert aqi.overall(rows_for(**pollutants)) is None


def test_thin_data_shows_the_average_without_a_sub_index():
    [row] = rows_for(pm25=(45, 15))
    assert (row["average"], row["sub_index"], row["category"]) == (45, None, None)


def test_co_is_converted_to_mg_and_averaged_over_8_hours():
    conn = database(co=(1500, 24))
    conn.execute("UPDATE pollutants SET value = 9000 WHERE hour_utc < '2026-12-26T23'")
    [row] = aqi.pollutant_rows(conn, 1, LATEST)
    assert (row["average"], row["unit"], row["category"]) == (1.5, "mg/m³", "Satisfactory")
