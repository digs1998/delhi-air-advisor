"""The web page in a real browser. Every request is answered locally: the data
file is fake and Open-Meteo is faked, so nothing goes over the network."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from air_advisor import aqi, export  # noqa: E402

SITE = export.WEB
ORIGIN = "https://site.test/"  # location needs a secure origin
HERE = {"latitude": 28.6100, "longitude": 77.2100}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}


def stamp(hours_ago):
    hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    return (hour - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def station(name="Near", km=1.0, age=1, category="Moderate", overall=True,
            kind="Government monitor", pm25=80.0, indicative=None):
    row = {"pollutant": "pm25", "average": 80.0, "unit": "µg/m³", "period": 24,
           "hours": 24 if category else 4, "sub_index": 167 if category else None,
           "category": category}
    return {"id": name, "name": name, "lat": HERE["latitude"] + km / 111.2, "lon": HERE["longitude"],
            "indicative": indicative, "source": "CPCB", "licence": None, "kind": kind, "latest": {"time": stamp(age), "pm25": pm25},
            "pollutants": [row],
            "overall": {"sub_index": 167, "category": category, "main": ["pm25"]}
            if category and overall else None,
            "trend": [[stamp(age + i), pm25] for i in range(30)],
            "typical_by_hour": [50.0 if 13 <= h < 16 else 90.0 for h in range(24)]}


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except playwright.Error:
            pytest.skip("run `playwright install chromium`")
        yield chromium
        chromium.close()


@pytest.fixture
def open_page(browser):
    contexts, errors = [], []

    def open_(stations, locate=True):
        full = {"generated_at": stamp(0), "stations": stations,
                "sources": {"advice": "https://example.test/advice"},
                "advice": {n: dict(zip(("consequence", "general", "vulnerable"), t))
                           for n, t in aqi.ADVICE.items()}}
        data, tiles = export.split(full)
        context = browser.new_context(geolocation=HERE, permissions=["geolocation"])
        contexts.append(context)
        page = context.new_page()
        page.sent = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def serve(route):
            url = route.request.url
            page.sent.append(url)
            if url.startswith(ORIGIN):
                path = url[len(ORIGIN):] or "index.html"
                if path == "data/air.json":
                    return route.fulfill(json=data)
                if path.startswith("data/tiles/"):
                    return route.fulfill(json={"stations": tiles[Path(path).stem]})
                return route.fulfill(body=(SITE / path).read_bytes(),
                                     content_type=TYPES[Path(path).suffix])
            headers = {"Access-Control-Allow-Origin": "*"}
            if "geocoding-api" in url:
                return route.fulfill(headers=headers, json={"results": [
                    {"name": "Testville", "latitude": 28.61, "longitude": 77.21}]})
            return route.fulfill(headers=headers, json={"current": {"pm2_5": 117.4}})

        context.route(re.compile(".*"), serve)
        page.goto(ORIGIN)
        if locate:
            page.click("#loc")
            page.wait_for_selector("#hero *")
        return page

    yield open_
    for context in contexts:
        context.close()
    assert errors == []


def text(page, selector):
    return page.inner_text(selector)


def test_current_reading_shows_category_official_advice_and_best_hours(open_page):
    page = open_page([station()])
    assert "167" in text(page, "#hero") and "Moderate" in text(page, "#hero")
    assert aqi.ADVICE["Moderate"][1] in text(page, "#advice")
    assert "13:00 to 16:00" in text(page, "#hours")


def test_location_never_leaves_the_browser_when_a_station_is_near(open_page):
    page = open_page([station()])
    assert all(url.startswith(ORIGIN) for url in page.sent)
    assert not any("28.6" in url or "77.2" in url for url in page.sent)


def test_old_reading_gets_no_category(open_page):
    page = open_page([station(age=30)])
    assert "No station within 3 km has reported" in text(page, "#hero")
    assert "Moderate" not in text(page, "#hero")


def test_delayed_reading_is_marked(open_page):
    assert "Delayed" in text(open_page([station(age=10)]), "#hero")


def test_too_few_hours_gives_a_reading_but_no_category_or_advice(open_page):
    page = open_page([station(category=None)])
    assert "Too few" in text(page, "#hero")
    assert aqi.ADVICE["Moderate"][1] not in text(page, "#advice")


def test_indicative_reading_gets_colour_and_cited_official_advice(open_page):
    page = open_page([station(category=None, pm25=239.0,
                              indicative={"category": "Very Poor", "pm25": 239.0})])
    assert "Indicative: Very Poor range" in text(page, "#hero")
    assert aqi.ADVICE["Very Poor"][1] in text(page, "#advice")
    assert "Indicative only" in text(page, "#advice") and "NCDC" in text(page, "#advice")
    tint = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--tint')")
    assert tint == "#f0453a"


def test_pm25_alone_is_not_called_an_aqi(open_page):
    assert "not an overall AQI" in text(open_page([station(overall=False)]), "#hero")


def test_no_nearby_station_gives_an_estimate_without_advice(open_page):
    page = open_page([station(km=14)])
    page.wait_for_selector("#hero .aqi")
    assert "Model estimate" in text(page, "#hero")
    assert "no health advice" in text(page, "#hero")
    assert not page.locator("#advice").is_visible()
    assert not page.locator("#pol").is_visible()
    [sent] = [url for url in page.sent if "air-quality-api" in url]
    assert "latitude=28.61&longitude=77.21" in sent


def test_search_for_a_place(open_page):
    page = open_page([station()], locate=False)
    page.fill("#place", "testville")
    page.press("#place", "Enter")
    page.click("text=Testville")
    assert "Testville" in text(page, "#where")
    page.wait_for_selector("#advice *")
    assert text(page, "#title") == "Air Advisor · Testville" == page.title()


def test_heading_names_the_nearest_station_after_sharing_location(open_page):
    page = open_page([station("Colaba, Mumbai - MPCB")])
    assert text(page, "#title") == "Air Advisor · Colaba, Mumbai"


def test_cards_come_back_after_an_uncovered_place(open_page):
    page = open_page([station(km=14)])
    page.wait_for_selector("#hero .aqi")
    assert not page.locator("#stations").is_visible()
    page.context.set_geolocation({"latitude": HERE["latitude"] + 14 / 111.2,
                                  "longitude": HERE["longitude"]})
    page.click("#loc")
    page.wait_for_selector("#advice *")
    assert page.locator("#pol").is_visible()


def test_flags_disagreeing_monitor_and_sensor(open_page):
    page = open_page([station(), station("Sensor", km=2, kind="Low-cost sensor", pm25=200.0)])
    assert "differ widely" in text(page, "#stations")


def test_credits_openaq_the_provider_and_its_licence(open_page):
    page = open_page([station() | {"source": "AirGradient", "licence": "CC BY 4.0"}])
    sources = text(page, "#sources")
    assert "OpenAQ" in sources and "AirGradient (CC BY 4.0)" in sources


def test_station_names_are_not_treated_as_html(open_page):
    page = open_page([station(name='<img src=x id="injected">')])
    assert page.locator("#injected").count() == 0
    assert "<img" in text(page, "#stations")
