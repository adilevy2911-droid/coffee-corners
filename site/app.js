// Coffee Corners map. Reads the three JSON files that export.py writes into data/.
"use strict";

const KIND_LABEL = { spring: "מעיין", viewpoint: "תצפית", picnic_site: "חניון פיקניק" };
const WEEKDAY = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"];
const LIST_SIZE = 10;
const NEAR_KM = 25;

const state = {
  spots: new Map(),   // osm_id -> spot properties plus lat, lon
  ranking: null,      // { columns, days: { day: [[osm_id, best_hour, best_score, rank, rank_in_region], ...] } }
  hourly: null,       // { columns, cells: { cell: [[time, temp, wind, rain, cloud, score], ...] } }
  day: null,
  region: "all",
  kinds: new Set(["spring", "viewpoint", "picnic_site"]),
  here: null,         // [lat, lon] once the user shares their location
};

// ---------- helpers ----------

function esc(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function scoreColor(score) {
  const css = getComputedStyle(document.documentElement);
  const pick = score >= 10 ? "--s10" : score >= 9 ? "--s9" : score >= 8 ? "--s8" : score >= 6 ? "--s6" : "--s0";
  return css.getPropertyValue(pick).trim();
}

function scoreBadge(score) {
  return `<span class="score" style="background:${scoreColor(score)}">${score.toFixed(1).replace(".0", "")}</span>`;
}

function todayInIsrael() {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Jerusalem" }); // YYYY-MM-DD
}

function dayLabel(day) {
  const today = todayInIsrael();
  const tomorrow = new Date(Date.parse(today + "T12:00:00Z") + 864e5).toISOString().slice(0, 10);
  if (day === today) return "היום";
  if (day === tomorrow) return "מחר";
  const date = new Date(day + "T12:00:00Z");
  return `${WEEKDAY[date.getUTCDay()]} ${date.getUTCDate()}.${date.getUTCMonth() + 1}`;
}

// "היום", "מחר", or "ברביעי 23.12" for use inside a sentence.
function whenLabel(day) {
  const label = dayLabel(day);
  return label === "היום" || label === "מחר" ? label : "ב" + label;
}

function distanceKm([lat1, lon1], [lat2, lon2]) {
  const rad = Math.PI / 180;
  const a = Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(a));
}

// The ranking rows of the chosen day, as objects.
function dayRows() {
  return state.ranking.days[state.day].map(([id, hour, score, rank, rankInRegion]) => ({
    spot: state.spots.get(id), hour, score, rank, rankInRegion,
  })).filter((row) => row.spot);
}

// ---------- map ----------

const map = L.map("map", { preferCanvas: true, zoomControl: true }).setView([31.6, 35.0], 8);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 18,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(map);
const markerLayer = L.layerGroup().addTo(map);
const markers = new Map(); // osm_id -> circle marker

function drawMarkers() {
  markerLayer.clearLayers();
  markers.clear();
  // Draw low scores first so the best spots sit on top.
  const rows = dayRows().filter((row) => state.kinds.has(row.spot.kind)).sort((a, b) => a.score - b.score);
  for (const row of rows) {
    const marker = L.circleMarker([row.spot.lat, row.spot.lon], {
      radius: 6, weight: 1, color: "#fff", fillColor: scoreColor(row.score), fillOpacity: 0.95,
    });
    marker.bindTooltip(`${row.spot.name} · ${row.score}`, { direction: "top" });
    marker.bindPopup(() => cardHtml(row), { maxWidth: 280 });
    marker.on("popupopen", () => loadPhotoCredit(row.spot));
    marker.addTo(markerLayer);
    markers.set(row.spot.osm_id, marker);
  }
}

// ---------- spot card ----------

function cardHtml(row) {
  const { spot } = row;
  // Shaded spots have their own hourly series ("<cell>s"): shade changes the score.
  const series = spot.cell + (spot.shade ? "s" : "");
  const hours = (state.hourly.cells[series] || []).filter(([time]) => time.startsWith(state.day));
  const best = hours.find(([time]) => Number(time.slice(11, 13)) === row.hour);
  const weather = best
    ? `${Math.round(best[1])}° · רוח ${Math.round(best[2])} קמ"ש · גשם ${Math.round(best[3])}% · עננות ${Math.round(best[4])}%`
    : "";
  openHours = hours;
  openShade = spot.shade || null;
  const bars = hours.map(([time, , , , , score], i) =>
    `<div data-hour="${i}" tabindex="0"><span style="height:${Math.max(score, 0.5) * 10}%;background:${scoreColor(score)}"></span><small>${Number(time.slice(11, 13))}</small></div>`
  ).join("");
  const bestIndex = hours.indexOf(best);
  const photo = spot.image_url
    ? `<img src="${esc(spot.image_url)}" alt="${esc(spot.name)}" loading="lazy" onerror="this.remove()"><p class="credit" data-credit="${esc(spot.osm_id)}">תמונה: <a href="${esc(photoPage(spot.image_url))}" target="_blank" rel="noopener">מקור</a></p>`
    : "";
  return `<div class="card">
    ${photo}
    <h3>${esc(spot.name)}</h3>
    <p class="sub">${KIND_LABEL[spot.kind] || ""} · ${esc(spot.region)}${spot.shade ? ` · ${SHADE_LABEL[spot.shade]}` : ""}${state.here ? ` · ${distanceKm(state.here, [spot.lat, spot.lon]).toFixed(0)} ק"מ ממך` : ""}</p>
    <div class="best">${scoreBadge(row.score)} השעה הכי טובה ${whenLabel(state.day)}: ${String(row.hour).padStart(2, "0")}:00</div>
    <p class="weather">${weather}</p>
    ${bars ? `<div class="hours" aria-label="ציון לפי שעה">${bars}</div>
    <p class="why" aria-live="polite">${bestIndex >= 0 ? explainHour(hours[bestIndex]) : ""}</p>` : ""}
    ${spot.description ? `<p class="desc">${esc(spot.description)}</p>` : ""}
    <p class="links">
      <a href="https://waze.com/ul?ll=${spot.lat},${spot.lon}&navigate=yes" target="_blank" rel="noopener">ניווט בוויז</a>
      <a href="https://www.openstreetmap.org/${esc(spot.osm_id)}" target="_blank" rel="noopener">ב-OpenStreetMap</a>
    </p>
  </div>`;
}

// ---------- why an hour got its score ----------
// score.py sends a short code: one letter per seasonal bonus check (upper case passed,
// lower case missed), then each discomfort after a minus. For example "SCwM-G".

let openHours = []; // the hourly rows of the card that is open
let openShade = null; // and why that spot counts as shaded, if it does

// Why a spot counts as shaded (fetch_spots.py infers it from OpenStreetMap).
const SHADE_LABEL = {
  forest: "מוצל: בתוך יער",
  forest_edge: "מוצל: בשולי יער",
  tree: "מוצל: ליד עץ",
  shelter: "מוצל: יש סככה",
  description: "מוצל, לפי התיאור",
};

const BASE = 6;
const BONUS_POINTS = { T: 2, L: 2 }; // spring and autumn checks; every other check is worth 1
const PENALTY_POINTS = { X: 4, G: 2, K: 2, H: 2 };
const WIND_CHECKS = "CBL"; // missed only because of the wind: the wind penalty already says so

// Each bonus by name, with the value that decided it. Shown as "+1 <name>" when earned
// and under "בלי בונוס על" when not, so a missed bonus never reads like a reward.
function bonusName(letter, temp, wind, cloud) {
  const t = Math.round(temp), w = Math.round(wind), c = Math.round(cloud);
  return {
    // winter
    S: openShade ? "שמש (הפינה מוצלת)" : `שמש (עננות ${c}%)`,
    C: `רוח חלשה (${w} קמ"ש)`,
    W: "השעות החמות של היום (11–15)",
    M: `טמפרטורה נעימה (${t}°)`,
    // summer
    D: openShade ? `צל (${SHADE_LABEL[openShade].replace(/^מוצל[:,]\s*/, "")})` : "צל",
    B: `בריזה (${w} קמ"ש)`,
    O: "שעה מחוץ לחום הצהריים (לפני 11 או מ-16)",
    F: `לא חם מדי (${t}°)`,
    // spring and autumn
    T: `טמפרטורה נעימה (${t}°)`,
    L: `רוח חלשה (${w} קמ"ש)`,
  }[letter.toUpperCase()];
}

function explainPenalty(letter, temp, wind) {
  const t = Math.round(temp), w = Math.round(wind);
  return {
    X: `רוח סוערת (${w} קמ"ש)`,
    G: `רוח חזקה (${w} קמ"ש)`,
    K: `קר (${t}°)`,
    H: `חם מאוד (${t}°)`,
  }[letter];
}

function explainHour([time, temp, wind, rain, cloud, score, why]) {
  const [checks, ...minus] = why.split("-");
  const windy = minus.some((letter) => letter === "G" || letter === "X");
  const parts = [`${BASE} בסיס`];
  const missed = [];
  for (const letter of checks) {
    const upper = letter.toUpperCase();
    if (letter === upper) {
      parts.push(`+${BONUS_POINTS[upper] || 1} ${bonusName(letter, temp, wind, cloud)}`);
      continue;
    }
    // A missed bonus that a discomfort below already explains is left out.
    if (windy && WIND_CHECKS.includes(upper)) continue;
    if (upper === "M" && minus.includes("K")) continue;
    if (upper === "F" && minus.includes("H")) continue;
    missed.push(bonusName(letter, temp, wind, cloud));
  }
  for (const letter of minus) parts.push(`−${PENALTY_POINTS[letter]} ${explainPenalty(letter, temp, wind)}`);
  let text = `<b>${time.slice(11, 16)} · ציון ${score}</b>: ${parts.join(" · ")}`;
  if (rain > 20) {
    const kept = Math.round(100 - ((rain - 20) / 80) * 100);
    text += ` · סיכוי לגשם ${Math.round(rain)}%, ולכן נשאר ${kept}% מהציון`;
  }
  if (missed.length) text += `<br><span class="missed">בלי בונוס על: ${missed.join(" · ")}</span>`;
  return text;
}

function showHour(event) {
  const bar = event.target.closest?.(".hours [data-hour]");
  if (!bar) return;
  const why = bar.closest(".card").querySelector(".why");
  why.innerHTML = explainHour(openHours[Number(bar.dataset.hour)]);
  bar.parentElement.querySelectorAll("[data-hour]").forEach((b) => b.classList.toggle("on", b === bar));
}

// Hover with a mouse, tap on a phone, or Tab with the keyboard.
for (const type of ["mouseover", "click", "focusin"]) document.addEventListener(type, showHour);

// Wikimedia Commons photos need their author and licence shown.
function commonsFile(url) {
  const match = /Special:FilePath\/([^?]+)/.exec(url);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1]; // a name with a bare "%" is not encoded
  }
}

function photoPage(url) {
  const file = commonsFile(url);
  return file ? `https://commons.wikimedia.org/wiki/File:${encodeURIComponent(file)}` : url;
}

const creditCache = new Map();

async function loadPhotoCredit(spot) {
  const file = spot.image_url && commonsFile(spot.image_url);
  if (!file) return;
  if (!creditCache.has(file)) {
    const api = "https://commons.wikimedia.org/w/api.php?action=query&prop=imageinfo&iiprop=extmetadata" +
      `&format=json&origin=*&titles=${encodeURIComponent("File:" + file)}`;
    creditCache.set(file, fetch(api).then((r) => r.json()).then((data) => {
      const page = Object.values(data.query.pages)[0];
      const meta = page.imageinfo?.[0]?.extmetadata || {};
      // The author field is HTML; keep its text only.
      const author = new DOMParser().parseFromString(meta.Artist?.value || "", "text/html").body.textContent.trim();
      return { author, licence: meta.LicenseShortName?.value || "" };
    }).catch(() => null));
  }
  const credit = await creditCache.get(file);
  const element = document.querySelector(`[data-credit="${CSS.escape(spot.osm_id)}"]`);
  if (!credit || !element) return;
  const parts = [credit.author, credit.licence].filter(Boolean).map(esc).join(" · ");
  element.innerHTML = `תמונה: ${parts ? parts + " · " : ""}<a href="${esc(photoPage(spot.image_url))}" target="_blank" rel="noopener">ויקישיתוף</a>`;
}

// ---------- side list ----------

function drawList() {
  const list = document.getElementById("list");
  const note = document.getElementById("list-note");
  let rows = dayRows().filter((row) => state.kinds.has(row.spot.kind));
  let title = "הכי טובות בכל הארץ";
  note.textContent = "";

  if (state.region === "near") {
    title = "הכי טובות קרוב אליך";
    if (!state.here) {
      list.innerHTML = "";
      note.textContent = "צריך לאשר לדפדפן לראות את המיקום שלך.";
      document.getElementById("list-title").textContent = title;
      return;
    }
    rows = rows
      .map((row) => ({ ...row, km: distanceKm(state.here, [row.spot.lat, row.spot.lon]) }))
      .filter((row) => row.km <= NEAR_KM);
    note.textContent = `פינות עד ${NEAR_KM} ק"מ ממך.`;
    rows.sort((a, b) => a.rank - b.rank);
  } else if (state.region !== "all") {
    title = `הכי טובות ב${state.region}`;
    rows = rows.filter((row) => row.spot.region === state.region).sort((a, b) => a.rankInRegion - b.rankInRegion);
  } else {
    rows.sort((a, b) => a.rank - b.rank);
  }

  document.getElementById("list-title").textContent = `${title} · ${dayLabel(state.day)}`;
  // Inside one region every row has the same region, so leave it out.
  const showRegion = state.region === "all" || state.region === "near";
  if (!rows.length) note.textContent = note.textContent || "אין פינות שמתאימות לבחירה.";
  list.innerHTML = rows.slice(0, LIST_SIZE).map((row, i) => `
    <li><button type="button" data-id="${esc(row.spot.osm_id)}">
      <span class="pos">${i + 1}</span>
      <span class="name">${esc(row.spot.name)}
        <span class="meta">${KIND_LABEL[row.spot.kind]}${showRegion ? ` · ${esc(row.spot.region)}` : ""} · ${String(row.hour).padStart(2, "0")}:00${row.km !== undefined ? ` · ${row.km.toFixed(0)} ק"מ` : ""}</span>
      </span>
      ${scoreBadge(row.score)}
    </button></li>`).join("");
}

function openSpot(id) {
  const marker = markers.get(id);
  if (!marker) return;
  map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 12), { duration: 0.6 });
  map.once("moveend", () => marker.openPopup());
}

// ---------- controls ----------

function drawDays() {
  const nav = document.getElementById("days");
  nav.innerHTML = Object.keys(state.ranking.days).map((day) =>
    `<button type="button" data-day="${day}" aria-pressed="${day === state.day}">${dayLabel(day)}</button>`
  ).join("");
}

function redraw() {
  drawDays();
  drawMarkers();
  drawList();
}

document.getElementById("days").addEventListener("click", (event) => {
  const day = event.target.closest("button")?.dataset.day;
  if (!day) return;
  state.day = day;
  map.closePopup();
  redraw();
});

document.getElementById("kinds").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const kind = button.dataset.kind;
  // Keep at least one kind selected.
  if (state.kinds.has(kind) && state.kinds.size === 1) return;
  state.kinds.has(kind) ? state.kinds.delete(kind) : state.kinds.add(kind);
  button.setAttribute("aria-pressed", state.kinds.has(kind));
  drawMarkers();
  drawList();
});

document.getElementById("region").addEventListener("change", (event) => {
  state.region = event.target.value;
  if (state.region === "near" && !state.here && navigator.geolocation) {
    document.getElementById("list-note").textContent = "מאתר את המיקום שלך...";
    navigator.geolocation.getCurrentPosition(
      (position) => {
        state.here = [position.coords.latitude, position.coords.longitude];
        map.flyTo(state.here, 11);
        drawList();
      },
      () => {
        document.getElementById("list-note").textContent = "לא התקבל מיקום. אפשר לבחור אזור במקום.";
      },
      { timeout: 10000 },
    );
  } else if (state.region !== "near") {
    // Show the whole chosen region (or the whole country).
    const points = [...state.spots.values()]
      .filter((spot) => state.region === "all" || spot.region === state.region)
      .map((spot) => [spot.lat, spot.lon]);
    map.flyToBounds(points, { padding: [20, 20], duration: 0.6 });
  }
  drawList();
});

document.getElementById("list").addEventListener("click", (event) => {
  const id = event.target.closest("button")?.dataset.id;
  if (id) openSpot(id);
});

// ---------- start ----------

async function start() {
  const [geojson, ranking, hourly] = await Promise.all(
    ["data/spots.geojson", "data/ranking.json", "data/hourly.json"].map((url) => fetch(url).then((r) => r.json())),
  );
  for (const feature of geojson.features) {
    const [lon, lat] = feature.geometry.coordinates;
    state.spots.set(feature.properties.osm_id, { ...feature.properties, lat, lon });
  }
  state.ranking = ranking;
  state.hourly = hourly;
  document.getElementById("region").insertAdjacentHTML(
    "beforeend",
    geojson.regions.map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join(""),
  );
  const days = Object.keys(ranking.days);
  state.day = days.includes(todayInIsrael()) ? todayInIsrael() : days[0];
  const [date, time] = ranking.generated_at.split(" ");
  document.getElementById("updated").textContent =
    `התחזית עודכנה ב-${time}, ${dayLabel(date) === "היום" ? "היום" : date.split("-").reverse().slice(0, 2).join(".")}. מתעדכנת ארבע פעמים ביום.`;
  redraw();
}

start().catch(() => {
  document.getElementById("list-note").textContent = "לא הצלחנו לטעון את הנתונים. נסו לרענן.";
});
