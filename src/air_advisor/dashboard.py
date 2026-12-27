"""Local dashboard: run with `streamlit run src/air_advisor/dashboard.py`."""
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from air_advisor import aqi, ingest, location, readings

DB = os.getenv("AIR_DB", "data/air.db")
REFRESH = timedelta(hours=1)
state = st.session_state  # the location lives only here, in memory


def fetch(conn, now, days, include_far):
    with st.status("Querying OpenAQ") as status:
        try:
            session = ingest.settings()[0]
            stations = ingest.ingest(conn, session, *state.place, days, now,
                                     log=st.write, include_far=include_far)
        except KeyError:
            status.update(label="OPENAQ_API_KEY is missing from .env", state="error")
        except Exception as error:
            st.write(str(error))
            status.update(label="Fetch failed", state="error")
        else:
            state.result = {"query": (state.place, include_far),
                            "stations": stations, "at": now}
            status.update(label="Fetch complete", state="complete")


def pollutant_table(rows):
    st.table([{
        "Pollutant": aqi.NAMES[r["pollutant"]],
        "Average": f"{r['average']:.1f} {r['unit']}",
        "Over": f"{r['period']} h",
        "Hours of last 24": r["hours"],
        "Sub-index": str(r["sub_index"] or ("Severe" if r["category"] else "too little data")),
        "Category": r["category"] or "",
    } for r in rows])


def air_quality(conn, latest):
    st.subheader("Air quality and health impact (CPCB scale)")
    for s in latest:
        st.markdown(f"**{s['name']}**")
        if s["age_hours"] > ingest.FRESH_HOURS:
            when = s["time"].astimezone(ZoneInfo("Asia/Kolkata"))
            st.warning(f"Delayed: as of {when:%d %b %H:%M} IST, "
                       f"{s['age_hours']:.0f} h old. Not the air right now.")
        rows = aqi.pollutant_rows(conn, s["sensor_id"], s["time"])
        result = aqi.overall(rows)
        if result:
            main = " and ".join(aqi.NAMES[p] for p in result["main"])
            number = "" if result["sub_index"] is None else f"AQI {result['sub_index']}. "
            st.markdown(f"### {result['category']}")
            st.caption(f"{number}Main pollutant: {main}")
            st.write(result["statement"])
        else:
            st.info(f"No overall AQI: it needs three pollutants, including PM2.5 or "
                    f"PM10, each with {aqi.MIN_HOURS} of the last 24 hours.")
            pm25 = next((r for r in rows if r["pollutant"] == "pm25"), None)
            if pm25 and pm25["category"]:
                st.markdown(f"### {pm25['category']}")
                st.caption("PM2.5 only, not an overall AQI")
                st.write(pm25["statement"])
        pollutant_table(rows)
    st.caption("Calculated here from one station's readings, not CPCB's published AQI. "
               f"Health statements quoted from the [MoEF&CC report]({aqi.STATEMENTS_URL}); "
               f"limits from [Arthapedia]({aqi.BREAKPOINTS_URL}); rules from "
               f"[CPCB]({aqi.RULES_URL}). Requiring {aqi.MIN_HOURS_OF_8} of 8 hours "
               "for CO and O₃ is our own choice.")


def show_readings(stations, now):
    for column, s in zip(st.columns(max(len(stations), 3)), stations):
        column.metric(s["name"], f"{s['value']:.0f}")
        when = s["time"].astimezone(ZoneInfo("Asia/Kolkata"))
        column.caption(f"{s['source']}, about {s['km']:.1f} km away. "
                       f"Hour from {when:%d %b %H:%M} IST, "
                       f"{s['age_hours']:.0f} h old")


@st.fragment(run_every="5m")
def live(days, include_far):
    """Fetch when the query changes, on request, and then every hour."""
    conn = sqlite3.connect(DB)
    ingest.init_db(conn)
    now = datetime.now(timezone.utc)
    result = state.get("result")
    if result and result["query"] != (state.place, include_far):
        result = state.result = None
    forced = state.pop("force", False)
    if forced or not result or now - result["at"] >= REFRESH:
        # Hourly refreshes need only enough to cover the oldest reading we show.
        fetch(conn, now, 4 if result and not forced else days, include_far)
    result = state.get("result")
    if not result:
        return

    latest = readings.latest(conn, now, result["stations"])
    local = [s for s in latest if s["km"] <= ingest.LOCAL_KM]
    current = [s for s in local if s["age_hours"] <= ingest.USABLE_HOURS]
    older = [s for s in local if s not in current]
    far = [s for s in latest
           if s not in local and s["age_hours"] <= ingest.FRESH_HOURS]

    st.subheader(f"Local PM2.5 (µg/m³), within about {ingest.LOCAL_KM} km")
    if current:
        show_readings(current, now)
        air_quality(conn, current)
    else:
        st.warning(f"No reading from the last {ingest.USABLE_HOURS} hours within "
                   f"about {ingest.LOCAL_KM} km, so no air quality category.")
    if older:
        st.subheader(f"Older than {ingest.USABLE_HOURS} hours (not current)")
        show_readings(older, now)
    if far:
        st.subheader("Farther stations (not local)")
        show_readings(far, now)

    if not latest:
        return
    st.subheader("History")
    span = st.radio("Show", [7, 30, 365], horizontal=True,
                    format_func=lambda d: f"{d} days")
    table = readings.history(conn, now, span, result["stations"])
    if table.empty:
        st.info("No readings in this period.")
    else:
        st.line_chart(table, y_label="PM2.5 (µg/m³)")
        st.caption("Daily averages" if span > 30 else "Hourly readings")


st.set_page_config(page_title="Delhi air advisor", layout="wide")
st.title("Delhi air advisor")
os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)

shared = location.share_location()
if shared:
    state.place = shared
st.caption("Your location is rounded to about 1 km, sent to OpenAQ to find stations, "
           "and not saved.")
with st.expander("Or type coordinates"):
    lat = st.number_input("Latitude", -90.0, 90.0, value=None, format="%.2f")
    lon = st.number_input("Longitude", -180.0, 180.0, value=None, format="%.2f")
    if st.button("Use these coordinates") and lat is not None and lon is not None:
        state.place = location.rounded(lat, lon)

days = st.sidebar.selectbox("Days to fetch", [2, 7, 30, 365], index=1)
st.sidebar.button("Fetch latest data", on_click=lambda: state.update(force=True),
                  disabled="place" not in state)
include_far = st.sidebar.checkbox("Show farther stations (not local)")

if "place" in state:
    live(days, include_far)
else:
    st.info("Share your location or type coordinates to see readings near you.")
