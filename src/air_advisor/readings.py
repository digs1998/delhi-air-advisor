"""Read saved PM2.5 data for the dashboard. All numbers come from here."""
from datetime import datetime, timedelta

import pandas as pd


def latest(conn, now, stations):
    """Newest reading for each given station, nearest first, with its age."""
    found = []
    for s in stations:
        row = conn.execute("""SELECT hour_utc, value FROM pm25 WHERE sensor_id = ?
                              ORDER BY hour_utc DESC LIMIT 1""",
                           (s["sensor_id"],)).fetchone()
        if row:
            found.append({"sensor_id": s["sensor_id"], "name": s["name"], "source": s["source"],
                          "km": s["distance_m"] / 1000, "value": row[1],
                          "time": parse(row[0]),
                          "age_hours": (now - parse(row[0])).total_seconds() / 3600})
    return found


def history(conn, now, days, stations):
    """One column per station. Daily means beyond 30 days. Gaps stay empty."""
    ids = [s["sensor_id"] for s in stations]
    frame = pd.read_sql_query(
        f"""SELECT s.name, p.hour_utc, p.value
            FROM pm25 p JOIN stations s ON s.sensor_id = p.sensor_id
            WHERE p.hour_utc >= ? AND p.sensor_id IN ({",".join("?" * len(ids))})""",
        conn, params=[(now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), *ids])
    if frame.empty:
        return frame
    frame["time (IST)"] = (pd.to_datetime(frame["hour_utc"], utc=True)
                           .dt.tz_convert("Asia/Kolkata").dt.tz_localize(None))
    table = frame.pivot_table(index="time (IST)", columns="name", values="value")
    return table.resample("D" if days > 30 else "h").mean()


def parse(hour):
    return datetime.fromisoformat(hour.replace("Z", "+00:00"))
