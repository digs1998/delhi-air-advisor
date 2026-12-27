"""CPCB air quality sub-indices and overall AQI. No LLM is involved: numbers are
calculated here and the health statements are copied word for word.

Statements: MoEF&CC, National Clean Air Programme, section 4.3, Table 3.
Breakpoints: Arthapedia (Ministry of Finance). Averaging, the 16-hour minimum
and the three-pollutant rule: CPCB, "How is AQI calculated?".
"""
from datetime import timedelta

STATEMENTS_URL = "https://prana.cpcb.gov.in/ncapDashboard/download_public_portal_file/NCAP_Report.pdf"
BREAKPOINTS_URL = "https://ies.gov.in/arthapedia/concept/national-air-quality-index"
RULES_URL = "https://airquality.cpcb.gov.in/ccr_docs/How_AQI_Calculated.pdf"
MIN_HOURS = 16
MIN_HOURS_OF_8 = 6  # our choice: CPCB's note does not state one
EIGHT_HOUR = {"co", "o3"}

NAMES = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO₂", "so2": "SO₂",
         "co": "CO", "o3": "O₃", "nh3": "NH₃"}

# Highest concentration in each of the first five categories. CO is in mg/m³,
# the others in µg/m³. Above the last value the category is Severe.
LIMITS = {
    "pm25": [30, 60, 90, 120, 250],
    "pm10": [50, 100, 250, 350, 430],
    "no2": [40, 80, 180, 280, 400],
    "so2": [40, 80, 380, 800, 1600],
    "co": [1.0, 2.0, 10, 17, 34],
    "o3": [50, 100, 168, 208, 748],
    "nh3": [200, 400, 800, 1200, 1800],
}

# lowest and highest index, category, statement
BANDS = [
    (0, 50, "Good", "Minimal Impact"),
    (51, 100, "Satisfactory",
     "May cause minor breathing discomfort to sensitive people"),
    (101, 200, "Moderate",
     "May cause breathing discomfort to the people with lung disease such as asthma "
     "and discomfort to people with heart disease, children and older adults"),
    (201, 300, "Poor",
     "May cause breathing discomfort to people on prolonged exposure and discomfort "
     "to people with heart disease with short exposure"),
    (301, 400, "Very Poor",
     "May cause respiratory illness to the people on prolonged exposure. Effect may "
     "be more pronounced in people with lung and heart diseases."),
]
# We have no confirmed upper concentration for Severe, so it gets no number.
SEVERE = ("Severe",
          "May cause respiratory effects even on healthy people and serious health "
          "impacts on people with lung/heart diseases. The health impacts may be "
          "experienced even during light physical activity")


ADVICE_URL = "https://ncdc.mohfw.gov.in/uploads/pdf/air4.pdf"
# (possible consequence, general population, vulnerable population), quoted from
# NCDC, "Health Advisory on Air Pollution", table of AQI levels.
ADVICE = {
    "Good": ("Low risk", "No special precautions", "No special precautions"),
    "Satisfactory": (
        "Minor breathing discomfort in vulnerable population",
        "No special precautions",
        "Do less prolonged or strenuous outdoor physical exertion"),
    "Moderate": (
        "Breathing or other health related discomfort in vulnerable population",
        "Do less prolonged or strenuous outdoor physical exertion",
        "Avoid prolonged or strenuous outdoor physical exertion"),
    "Poor": (
        "Breathing discomfort in healthy people on prolonged exposure",
        "Avoid outdoor physical exertion",
        "Avoid outdoor physical activities"),
    "Very Poor": (
        "Respiratory illness in healthy people on prolonged exposure",
        "Avoid outdoor physical activities, especially during morning and late evening hours",
        "Remain indoors and keep activity levels low"),
    "Severe": (
        "Respiratory illness in healthy people on prolonged exposure",
        "Avoid outdoor physical activities",
        "Remain indoors and keep activity levels low"),
}


def classify(average, pollutant="pm25"):
    """Return (sub_index, category, statement). sub_index is None for Severe."""
    step = 0.1 if pollutant == "co" else 1
    value = int(average / step + 0.5) * step
    low = 0
    for high, (index_low, index_high, category, statement) in zip(LIMITS[pollutant], BANDS):
        if value <= high + 1e-9:
            index = index_low + (value - low) * (index_high - index_low) / (high - low)
            return int(index + 0.5), category, statement
        low = high + step
    return (None, *SEVERE)


def _severity(row):
    return (row["category"] == SEVERE[0], row["sub_index"] or 0)


def pollutant_rows(conn, station_id, latest):
    """One row per pollutant for the period ending at `latest`, worst first.
    Rows with too little data keep their average but get no sub-index."""
    def stamp(hours_back):
        return (latest - timedelta(hours=hours_back)).strftime("%Y-%m-%dT%H:%M:%SZ")

    data = conn.execute(
        """SELECT 'pm25', hour_utc, value FROM pm25 WHERE sensor_id = ?
           UNION ALL
           SELECT parameter, hour_utc, value FROM pollutants WHERE station_id = ?""",
        (station_id, station_id)).fetchall()
    rows = []
    for name in NAMES:
        day = [(t, v) for p, t, v in data if p == name and stamp(23) <= t <= stamp(0)]
        eight = name in EIGHT_HOUR
        used = [v for t, v in day if not eight or t >= stamp(7)]
        if not used:
            continue
        average = sum(used) / len(used)
        if name == "co":
            average /= 1000  # stored in µg/m³
        enough = len(day) >= MIN_HOURS and (not eight or len(used) >= MIN_HOURS_OF_8)
        index, category, statement = (classify(average, name) if enough
                                      else (None, None, None))
        rows.append({"pollutant": name, "average": average,
                     "unit": "mg/m³" if name == "co" else "µg/m³",
                     "period": 8 if eight else 24, "hours": len(day),
                     "sub_index": index, "category": category, "statement": statement})
    return sorted(rows, key=_severity, reverse=True)


def overall(rows):
    """The worst sub-index, or None unless at least three pollutants have enough
    data, one of them PM2.5 or PM10. `main` lists the pollutant(s) driving it."""
    valid = [r for r in rows if r["category"]]
    if len(valid) < 3 or not {"pm25", "pm10"} & {r["pollutant"] for r in valid}:
        return None
    worst = max(valid, key=_severity)
    return {**worst, "main": [r["pollutant"] for r in valid
                              if _severity(r) == _severity(worst)]}
