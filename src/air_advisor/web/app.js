"use strict";
// Numbers and advice come from data/air.json, built by the Python export.
// This file only picks the nearest station and draws it.
const LOCAL_KM = 3, FRESH_HOURS = 3, USABLE_HOURS = 24, UPDATE_HOURS = 3;
const LOOK = {
  "Good": [0, "#30b566", "#0f7a3d"], "Satisfactory": [1, "#9ccc3c", "#4c7413"],
  "Moderate": [2, "#ffcc00", "#8a6500"], "Poor": [3, "#ff8a1f", "#b35300"],
  "Very Poor": [4, "#f0453a", "#b4232a"], "Severe": [5, "#a51d45", "#8c1537"],
};
const NEUTRAL = [null, "#8e97a8", "#4a5366"];
const NAMES = { pm25: "PM2.5", pm10: "PM10", no2: "NO₂", so2: "SO₂", co: "CO", o3: "O₃", nh3: "NH₃" };

const PROVIDERS = { CPCB: "Central Pollution Control Board, India", AirNow: "US EPA AirNow" };

const $ = (id) => document.getElementById(id);
// Station and place names come from other services, so never treat them as HTML.
const esc = (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const ageHours = (stamp) => (Date.now() - Date.parse(stamp)) / 36e5;
const ist = (stamp) => new Date(stamp).toLocaleString("en-IN",
  { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) + " IST";
const hh = (h) => String(h % 24).padStart(2, "0") + ":00";

let data = null;

function km(a, b) {
  const rad = (d) => d * Math.PI / 180;
  const h = Math.sin(rad(b.lat - a.lat) / 2) ** 2 +
    Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(rad(b.lon - a.lon) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}

// The category a station can support: overall AQI first, else PM2.5 alone.
function verdict(station) {
  if (station.overall) return { ...station.overall, overall: true };
  const pm = station.pollutants.find((r) => r.pollutant === "pm25");
  return pm && pm.category ? { sub_index: pm.sub_index, category: pm.category, main: ["pm25"], overall: false } : null;
}

// Prefer a current station that can give a category, then an overall AQI, then distance.
function headline(local) {
  const score = (s) => { const v = verdict(s); return v ? (v.overall ? 2 : 1) : 0; };
  return local.filter((s) => ageHours(s.latest.time) <= USABLE_HOURS)
    .sort((a, b) => score(b) - score(a) || a.km - b.km)[0];
}

function paint([, tint, deep]) {
  document.documentElement.style.setProperty("--tint", tint);
  document.documentElement.style.setProperty("--deep", deep);
}

const say = (id, text) => { $(id).innerHTML = `<p class="sub">${text}</p>`; };
const tags = (list) => list.map((t) => `<span class="tag">${esc(t)}</span>`).join("");

function showHero(station) {
  const v = verdict(station), age = ageHours(station.latest.time);
  const rough = v ? null : station.indicative;
  const category = v?.category ?? rough?.category;
  const look = category ? LOOK[category] : NEUTRAL;
  paint(look);
  const pm = station.pollutants.find((r) => r.pollutant === "pm25");
  const delayed = age > FRESH_HOURS
    ? `<div class="warn">Delayed: as of ${ist(station.latest.time)}. Not the air right now.</div>` : "";
  let body;
  if (v) {
    const number = v.sub_index ?? "401+";
    body = `<div class="aqi">${number}</div><div class="pill"><span class="dot"></span>${esc(v.category)}</div>
      <div class="sub">${v.overall ? "AQI. Main pollutant: " + v.main.map((p) => NAMES[p]).join(" and ")
        : "PM2.5 sub-index only, not an overall AQI"}</div>
      <div class="scale">${Object.entries(LOOK).map(([name, l]) => `<i class="${l[0] === look[0] ? "on" : ""}" style="background:${l[1]}" title="${name}"></i>`).join("")}</div>`;
  } else {
    body = `<div class="aqi">${Math.round(station.latest.pm25)}</div>
      <div class="pill"><span class="dot"></span>µg/m³ PM2.5, latest hour</div>
      ${rough ? `<p class="quote"><b>Indicative: ${esc(rough.category)} range.</b> Not an official category: too few of the last 24 hours.</p>`
        : '<p class="quote">Too few of the last 24 hours to give an air quality category.</p>'}`;
  }
  $("hero").innerHTML = body + tags([`${station.name} · ${station.km.toFixed(1)} km`, station.kind,
    `${Math.round(age)} h old`, `${pm ? pm.hours : 0} of 24 hours`]) + delayed;

  const advice = category && data.advice[category];
  if (!advice) return say("advice", "Advice needs an air quality category. CPCB's Sameer app may have more complete data.");
  const basis = rough
    ? `<div class="warn">Indicative only. CPCB categories need a 24-hour average; this uses ${rough.pm25} µg/m³ from the hours available.</div>` : "";
  $("advice").innerHTML = `<div class="advice">
    <div><span class="sub">Everyone</span><b>${esc(advice.general)}</b></div>
    <div><span class="sub">Vulnerable people</span><b>${esc(advice.vulnerable)}</b></div></div>
    <p class="quote">Possible health consequence: ${esc(advice.consequence)}.</p>${basis}
    <p class="note">Quoted from <a href="${esc(data.sources.advice)}">Health Advisory on Air Pollution, NCDC, Ministry of Health</a>, table of AQI levels (page 6), for the ${esc(category)} category.</p>`;
}

function showHours(station) {
  const v = station.typical_by_hour, known = v.filter((x) => x !== null);
  let best = null, low = Infinity;
  for (let i = 0; i < 24; i++) {
    const window = [v[i], v[(i + 1) % 24], v[(i + 2) % 24]];
    const sum = window.reduce((a, b) => a + b, 0);
    if (!window.includes(null) && sum < low) { low = sum; best = i; }
  }
  if (best === null) return say("hours", "Not enough history at this station to show a daily pattern.");
  const max = Math.max(...known), W = 1100, H = 150, bw = W / 24;
  const inBest = (i) => (i - best + 24) % 24 < 3;
  const category = verdict(station)?.category ?? station.indicative?.category;
  const caution = category && LOOK[category][0] >= 3
    ? "Lowest is not the same as safe. Follow the advice above even in these hours."
    : "A past pattern, not a forecast. Check the current reading before going out.";
  $("hours").innerHTML = `<p style="margin-bottom:16px"><b style="font-size:18px">Usually lowest: ${hh(best)} to ${hh(best + 3)}</b><br><span class="sub">${caution}</span></p>
    <svg viewBox="0 0 ${W} ${H + 20}" role="img" aria-label="Typical PM2.5 for each hour of the day">${v.map((x, i) => {
      const h = x === null ? 0 : x / max * H;
      return `<g data-t="${hh(i)}: ${x === null ? "not enough data" : "typically " + x + " µg/m³"}">
        <rect x="${i * bw}" y="0" width="${bw}" height="${H}" fill="transparent"/>
        <rect x="${i * bw + 2}" y="${H - h}" width="${bw - 4}" height="${h}" rx="4" fill="var(--mark)" opacity="${inBest(i) ? 1 : 0.25}"/>
        ${i % 3 === 0 ? `<text x="${i * bw + bw / 2}" y="${H + 16}" text-anchor="middle">${hh(i)}</text>` : ""}</g>`;
    }).join("")}</svg>`;
}

function showPollutants(station) {
  if (!station.pollutants.length) return say("pol", "No pollutant averages for this station.");
  $("pol").innerHTML = `<table><tr><th>Pollutant</th><th>Average</th><th>Hours</th><th>Sub-index</th></tr>${station.pollutants.map((r) =>
    `<tr><td>${NAMES[r.pollutant]}</td><td>${r.average.toFixed(1)} ${esc(r.unit)}</td><td>${r.hours}</td>
     <td>${r.category ? (r.sub_index ?? "Severe") : "too little data"}</td></tr>`).join("")}</table>
    <p class="note">Hours are out of the last 24; at least 16 are needed. The highest sub-index is the AQI. CO and O₃ use 8-hour averages.</p>`;
}

function showTrend(station) {
  const points = station.trend.map(([t, value]) => [Date.parse(t), value]).sort((a, b) => a[0] - b[0]);
  if (!points.length) return say("trend", "No readings in the past seven days.");
  const end = Date.parse(data.generated_at), start = end - 7 * 864e5;
  const top = Math.ceil(Math.max(...points.map((p) => p[1]), 20) / 20) * 20;
  const x = (t) => 34 + (t - start) / (end - start) * 516, y = (v) => 170 - v / top * 160;
  // Break the line wherever hours are missing, so gaps stay visible.
  const path = points.map(([t, v], i) => `${i && t - points[i - 1][0] <= 36e5 ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}h0`).join("");
  $("trend").innerHTML = `<svg viewBox="0 0 560 192" role="img" aria-label="PM2.5 over the past seven days">${[0, 0.5, 1].map((f) =>
    `<line x1="34" x2="550" y1="${y(top * f)}" y2="${y(top * f)}" stroke="var(--line)"/><text x="28" y="${y(top * f) + 4}" text-anchor="end">${top * f}</text>`).join("")}
    <path d="${path}" fill="none" stroke="var(--mark)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
    ${points.map(([t, v]) => `<circle cx="${x(t)}" cy="${y(v)}" r="5" fill="transparent" data-t="${ist(new Date(t).toISOString())}: ${v} µg/m³"/>`).join("")}
    <text x="34" y="188">7 days ago</text><text x="550" y="188" text-anchor="end">latest update</text></svg>`;
}

// A government monitor and a low-cost sensor that disagree for the same hour.
// The 30% and 30 µg/m³ thresholds are our own choice.
function disagreement(local) {
  return local.some((g) => g.kind === "Government monitor" && local.some((s) =>
    s.kind === "Low-cost sensor" && s.latest.time === g.latest.time &&
    Math.abs(s.latest.pm25 - g.latest.pm25) > Math.max(30, 0.3 * Math.min(s.latest.pm25, g.latest.pm25))));
}

function showStations(local) {
  $("stations").innerHTML = `<table><tr><th>Station</th><th>Type</th><th>Distance</th><th>Latest PM2.5</th><th>Reading age</th></tr>${local.map((s) =>
    `<tr><td>${esc(s.name)}</td><td>${esc(s.kind)}</td><td>${s.km.toFixed(1)} km</td><td>${Math.round(s.latest.pm25)} µg/m³</td><td>${Math.round(ageHours(s.latest.time))} h</td></tr>`).join("")}</table>
    ${disagreement(local) ? '<div class="warn">A government monitor and a low-cost sensor differ widely for the same hour. They are shown separately, not averaged.</div>' : ""}`;
}

async function showEstimate(here, nearestKm) {
  paint(NEUTRAL);
  say("advice", "No health advice from an estimate, because it can be well below what a nearby monitor would read.");
  for (const id of ["hours", "pol", "trend"]) say(id, "Needs measured readings nearby.");
  say("stations", `No monitoring station in this data within ${LOCAL_KM} km. The nearest is ${Math.round(nearestKm)} km away.`);
  say("hero", "Asking Open-Meteo for an estimate…");
  try {
    const url = "https://air-quality-api.open-meteo.com/v1/air-quality?current=pm2_5" +
      `&latitude=${here.lat.toFixed(2)}&longitude=${here.lon.toFixed(2)}`;
    const value = (await (await fetch(url)).json()).current.pm2_5;
    if (typeof value !== "number") throw new Error("no value");
    $("hero").innerHTML = `<div class="aqi">${Math.round(value)}</div><div class="pill"><span class="dot"></span>Model estimate, µg/m³ PM2.5</div>
      <p class="quote">A computer model covering a wide area, not a measurement of your street.</p>${tags(["Open-Meteo, CC BY 4.0", "Not local"])}`;
  } catch {
    say("hero", "No estimate available right now.");
  }
}

function show(here) {
  const all = data.stations.map((s) => ({ ...s, km: km(here, s) })).sort((a, b) => a.km - b.km);
  const local = all.filter((s) => s.km <= LOCAL_KM);
  const next = new Date(Date.parse(data.generated_at) + UPDATE_HOURS * 36e5).toISOString();
  $("where").textContent = `${here.label} · data updated ${ist(data.generated_at)}` +
    (ageHours(data.generated_at) > 2 * UPDATE_HOURS ? " · updates are running late" : ` · next about ${ist(next)}`);
  if (!local.length) return showEstimate(here, all[0]?.km ?? Infinity);

  showStations(local);
  const station = headline(local);
  if (!station) {
    paint(NEUTRAL);
    say("hero", `No station within ${LOCAL_KM} km has reported in the last ${USABLE_HOURS} hours, so no category is shown.`);
    for (const id of ["advice", "hours", "pol", "trend"]) say(id, "Needs a current reading.");
    return;
  }
  showHero(station);
  showHours(station);
  showPollutants(station);
  showTrend(station);
}

async function search(name) {
  $("matches").textContent = "Searching…";
  try {
    const url = "https://geocoding-api.open-meteo.com/v1/search?count=5&language=en&name=" + encodeURIComponent(name);
    const results = (await (await fetch(url)).json()).results || [];
    $("matches").textContent = results.length ? "" : "No place found.";
    for (const r of results) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = [r.name, r.admin1, r.country].filter(Boolean).join(", ");
      button.onclick = () => { $("matches").textContent = ""; show({ lat: r.latitude, lon: r.longitude, label: button.textContent }); };
      $("matches").append(button);
    }
  } catch {
    $("matches").textContent = "Place search is unavailable.";
  }
}

function tooltips() {
  const tip = $("tip");
  document.addEventListener("mousemove", (e) => {
    const mark = e.target.closest("[data-t]");
    tip.style.display = mark ? "block" : "none";
    if (mark) { tip.textContent = mark.dataset.t; tip.style.left = e.clientX + 12 + "px"; tip.style.top = e.clientY - 30 + "px"; }
  });
}

async function load() {
  const response = await fetch("data/air.json", { cache: "no-cache" });
  if (!response.ok) throw new Error(response.status);
  data = await response.json();
  // Every provider is credited with the licence OpenAQ records for it.
  const credits = [...new Set(data.stations.map((s) => `${PROVIDERS[s.source] || s.source} (${s.licence || "no licence recorded by OpenAQ"})`))];
  $("sources").innerHTML = `Measured data: accessed through <a href="https://openaq.org">OpenAQ</a>, from ${esc(credits.join("; "))}.
    Readings are preliminary and have been averaged and classified by this project.
    Advice: <a href="${esc(data.sources.advice)}">NCDC health advisory</a>. Health statements and limits: CPCB National Air Quality Index.
    Estimates and place search: <a href="https://open-meteo.com">Open-Meteo</a>. Calculated here, not CPCB's published AQI. Information, not medical advice.`;
}

tooltips();
const ready = load().catch(() => { $("where").textContent = "Air data could not be loaded. Try again later."; throw new Error("no data"); });
$("search").onsubmit = (e) => { e.preventDefault(); const name = $("place").value.trim(); if (name) ready.then(() => search(name)); };
$("loc").onclick = () => {
  $("matches").textContent = "Waiting for your browser…";
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => { $("matches").textContent = ""; ready.then(() => show({ lat: coords.latitude, lon: coords.longitude, label: "Your location" })); },
    (error) => { $("matches").textContent = "Location unavailable: " + error.message; },
    { enableHighAccuracy: false, timeout: 20000 });
};
