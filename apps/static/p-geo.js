/* Geo: where a track section is and its geometry. Position, mileage, ownership, limit, sensor and events are read from Maximo;
   the shape (length, bearing, curvature, waymarks) is computed from the NWR centre line (apps/geo.py). Map is inline SVG over optional OSM tiles. */
const LV = { BREACH: "#da1e28", FORECAST: "#d12771", WATCH: "#f1c21b", EVENT: "#0f62fe", OK: "#198038" };
const LVTAG = { BREACH: "red", FORECAST: "magenta", WATCH: "warm-gray", EVENT: "blue", OK: "green" };
const STAGE_PAGE = { Judge: "judge", Plan: "plan", Deliver: "deliver", Reassess: "reassess", Authorise: "authorise", Close: "closure", Done: "improve" };
const TILE = 256, rad = d => d * Math.PI / 180;
let network = null;

// web-mercator view fitted to a lon/lat box; returns projector P and the OSM tiles that cover it
function view(bbox, w, h, pad, zMax) {
  const wx = (lon, z) => (lon + 180) / 360 * TILE * 2 ** z;
  const wy = (lat, z) => (1 - Math.log(Math.tan(rad(lat)) + 1 / Math.cos(rad(lat))) / Math.PI) / 2 * TILE * 2 ** z;
  let z = zMax;
  while (z > 3 && (wx(bbox[2], z) - wx(bbox[0], z) > w - 2 * pad || wy(bbox[1], z) - wy(bbox[3], z) > h - 2 * pad)) z--;
  const cx = (wx(bbox[0], z) + wx(bbox[2], z)) / 2 - w / 2, cy = (wy(bbox[1], z) + wy(bbox[3], z)) / 2 - h / 2;
  const P = (lon, lat) => [wx(lon, z) - cx, wy(lat, z) - cy];
  const tiles = [], n = 2 ** z;
  for (let tx = Math.floor(cx / TILE); tx <= Math.floor((cx + w) / TILE); tx++)
    for (let ty = Math.floor(cy / TILE); ty <= Math.floor((cy + h) / TILE); ty++)
      if (ty >= 0 && ty < n) tiles.push(`<image href="https://tile.openstreetmap.org/${z}/${((tx % n) + n) % n}/${ty}.png" x="${tx * TILE - cx}" y="${ty * TILE - cy}" width="${TILE}" height="${TILE}"/>`);
  const mpp = 156543.03392 * Math.cos(rad((bbox[1] + bbox[3]) / 2)) / 2 ** z;      // metres per pixel
  return { z, P, tiles: tiles.join(""), mpp };
}

function scaleBar(v, h, label) {
  const target = v.mpp * 110, nice = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000].filter(m => m <= target).pop() || 10;
  return `<g transform="translate(14,${h - 22})"><rect x="-6" y="-18" width="${nice / v.mpp + 52}" height="32" fill="#fff" opacity=".8"/>
    <line x1="0" x2="${nice / v.mpp}" y1="0" y2="0" stroke="#161616" stroke-width="2"/><text x="0" y="-5" font-size="10" fill="#161616">${nice >= 1000 ? nice / 1000 + " km" : nice + " m"}</text></g>`;
}
const north = w => `<g transform="translate(${w - 24},30)"><circle r="14" fill="#fff" opacity=".85"/><path d="M0,-11 L5,5 L0,2 L-5,5 Z" fill="#161616"/><text x="0" y="14" font-size="9" text-anchor="middle" fill="#161616">N</text></g>`;
const attrib = `<div class="small muted">Map tiles © OpenStreetMap contributors (shown when online). Track lines: NWR Geospatial Track Centre Line 20261123.</div>`;

function metres(xy) {            // cumulative metres along a lon/lat line
  const out = [0];
  for (let i = 1; i < xy.length; i++) {
    const dx = (xy[i][0] - xy[i - 1][0]) * Math.cos(rad(xy[i][1])) * 111320, dy = (xy[i][1] - xy[i - 1][1]) * 110574;
    out.push(out[i - 1] + Math.hypot(dx, dy));
  }
  return out;
}
const ll = (x, y) => `${Math.abs(y).toFixed(5)}°${y >= 0 ? "N" : "S"} ${Math.abs(x).toFixed(5)}°${x >= 0 ? "E" : "W"}`;
const fm = m => m == null ? "–" : m >= 1000 ? (m / 1000).toFixed(2) + " km" : Math.round(m) + " m";

function overviewMap(secs, sel, tiles, w = 560, h = 470) {
  const all = network.lines.flatMap(l => l.xy), b = [Math.min(...all.map(c => c[0])), Math.min(...all.map(c => c[1])), Math.max(...all.map(c => c[0])), Math.max(...all.map(c => c[1]))];
  const v = view(b, w, h, 14, 10);
  const d = network.lines.map(l => "M" + l.xy.map(c => v.P(c[0], c[1]).map(n => n.toFixed(1)).join(",")).join("L")).join("");
  const focus = network.lines.filter(l => l.a === sel).map(l => `<polyline fill="none" stroke="#0f62fe" stroke-width="4" points="${l.xy.map(c => v.P(c[0], c[1]).join(",")).join(" ")}"/>`).join("");
  const dots = secs.slice().reverse().map(s => {
    const [x, y] = v.P(s.centre[0], s.centre[1]), on = s.assetnum === sel;
    return `<g data-pick="${RR.esc(s.assetnum)}" style="cursor:pointer"><title>${RR.esc(s.assetnum)} · ${RR.esc(s.location || "")} · ${s.level}</title>
      ${on ? `<circle cx="${x}" cy="${y}" r="13" fill="none" stroke="#0f62fe" stroke-width="3"/>` : ""}<circle cx="${x}" cy="${y}" r="${on ? 8 : 6}" fill="${LV[s.level]}" stroke="#fff" stroke-width="1.5"/></g>`;
  }).join("");
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Network map of Wales" style="background:#e8eef2;border:1px solid #e0e0e0">
    <g style="filter:grayscale(.7) opacity(.75)">${tiles ? v.tiles : ""}</g>
    <path d="${d}" fill="none" stroke="#525252" stroke-width="3" stroke-linecap="round"/>${focus}${dots}${scaleBar(v, h)}${north(w)}</svg>`;
}

function detailMap(g, a, sensor, tiles, w = 760, h = 470) {
  const xs = g.xy.map(c => c[0]), ys = g.xy.map(c => c[1]);
  const ex = 0.0035, ey = 0.0022, b = [Math.min(...xs) - ex, Math.min(...ys) - ey, Math.max(...xs) + ex, Math.max(...ys) + ey];
  const v = view(b, w, h, 24, 18), PT = c => v.P(c[0], c[1]);
  const cum = metres(g.xy), rAt = d => { const i = Math.min(g.profile.length - 1, Math.max(0, Math.round(d / g.step) - 1)); return (g.profile[i] || [0, 20000])[1]; };
  const near = network.lines.filter(l => l.a !== g.asset && l.xy.some(c => c[0] > b[0] && c[0] < b[2] && c[1] > b[1] && c[1] < b[3]))
    .map(l => `<polyline fill="none" stroke="#8d8d8d" stroke-width="2" points="${l.xy.map(c => PT(c).map(n => n.toFixed(1)).join(",")).join(" ")}"/>`).join("");
  const colour = r => r < 500 ? "#da1e28" : r < 1000 ? "#ff832b" : "#0f62fe";
  let segs = "";
  for (let i = 1; i < g.xy.length; i++) {
    const [x0, y0] = PT(g.xy[i - 1]), [x1, y1] = PT(g.xy[i]);
    segs += `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}" stroke="${colour(rAt(cum[i]))}" stroke-width="5" stroke-linecap="round"/>`;
  }
  const casing = `<polyline fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" stroke-linejoin="round" points="${g.xy.map(c => PT(c).map(n => n.toFixed(1)).join(",")).join(" ")}"/>`;
  const way = g.waymarks.map(m => { const [x, y] = PT(m.xy); return `<circle cx="${x}" cy="${y}" r="4" fill="#161616" stroke="#fff" stroke-width="1.5"/><text x="${x + 7}" y="${y - 7}" font-size="10.5" fill="#161616" stroke="#fff" stroke-width="3" paint-order="stroke">${RR.esc(g.elr)} ${RR.esc(m.label)}</text>`; }).join("");
  const [sx, sy] = PT(g.start), [ex2, ey2] = PT(g.end), end = (x, y, t) => `<circle cx="${x}" cy="${y}" r="9" fill="#161616" stroke="#fff" stroke-width="2"/><text x="${x}" y="${y + 3.5}" font-size="10" font-weight="700" text-anchor="middle" fill="#fff">${t}</text>`;
  const sn = sensor ? (([x, y]) => `<circle cx="${x}" cy="${y}" r="10" fill="#da1e28" stroke="#fff" stroke-width="2.5"/><text x="${x + 14}" y="${y + 4}" font-size="11" font-weight="600" fill="#da1e28" stroke="#fff" stroke-width="3" paint-order="stroke">Track sensor</text>`)(PT(sensor)) : "";
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Map of ${RR.esc(g.asset)}" style="background:#f4f4f4;border:1px solid #e0e0e0">
    <g style="filter:grayscale(.6) opacity(.8)">${tiles ? v.tiles : ""}</g>${near}${casing}${segs}${way}${end(sx, sy, "A")}${end(ex2, ey2, "B")}${sn}${scaleBar(v, h)}${north(w)}</svg>
    <div class="small muted"><span style="color:#0f62fe">━</span> ${RR.esc(g.asset)} (ELR ${RR.esc(g.elr)}, track ${RR.esc(g.track)}) &nbsp; <span style="color:#ff832b">━</span> curve radius under 1,000 m &nbsp; <span style="color:#da1e28">━</span> under 500 m &nbsp; <span style="color:#8d8d8d">━</span> neighbouring lines &nbsp; ● waymarks &nbsp; A to B = direction of the centre line${sensor ? " &nbsp; <span style='color:#da1e28'>●</span> sensor (indicative position)" : ""}</div>`;
}

async function page(main) {
  const [ov, evs] = await Promise.all([RR.api("/api/geo"), RR.api("/api/events")]);
  if (!network) network = await RR.api("/api/network");
  let sel = RR.q.get("a");
  const ev = RR.q.get("e") && evs.find(e => e.ticketid === RR.q.get("e"));
  if (!sel && ev) sel = ev.assetnum;
  if (!sel || !ov.sections.some(s => s.assetnum === sel)) sel = sel && /^9\d+$/.test(sel) ? sel : (ov.sections[0] || {}).assetnum;
  if (!sel) { main.innerHTML = `<div class="rr-empty">No track sections are in scope in Maximo.</div>`; return; }
  const tiles = localStorage.getItem("rr-tiles") !== "off";
  let d;
  try { d = await RR.api("/api/geo/" + encodeURIComponent(sel)); }
  catch (e) { main.innerHTML = `<div class="rr-note warn">${RR.esc(e.message)}</div>`; return; }
  const g = d.geometry, a = d.asset, ad = d.address, al = d.alert, lvl = al ? al.level : "OK";
  const kv = rows => `<dl class="rr-kv">${rows.filter(r => r[1] != null && r[1] !== "").map(r => `<dt>${r[0]}</dt><dd>${r[1]}</dd>`).join("")}</dl>`;
  const prof = g.profile.map(p => [p[0], Math.min(1000 / p[1], 3)]);
  const evCell = e => `<div><a href="${STAGE_PAGE[e.stage] || "improve"}.html?e=${encodeURIComponent(e.ticketid)}"><b>${RR.esc(e.ticketid)}</b></a> ${RR.urg(e.urgency)} <span class="small muted">at ${RR.esc(e.stage)}</span></div>`;
  const rows = ov.sections.map(s => `<tr class="${s.assetnum === sel ? "sel" : ""}"><td>${RR.tag(s.level, LVTAG[s.level])}</td>
    <td><a href="geo.html?a=${encodeURIComponent(s.assetnum)}" data-pick="${RR.esc(s.assetnum)}"><b>${RR.esc(s.assetnum)}</b></a></td><td>${RR.esc(s.location || "")}</td>
    <td>${s.limit != null ? RR.num(s.limit, 0) + " °C" : "–"}</td><td>${s.events}</td><td>${s.breaches}</td><td>${s.tsr_days}</td><td>${s.open || ""}</td></tr>`).join("");

  main.innerHTML = `
  <div class="rr-title"><div><h1>Where is it, and what shape is it?</h1>
    <div class="sub">${RR.esc(sel)} · ${RR.esc(a.location || "")}${a.category ? " · " + RR.esc(a.category) : ""} · ${ov.sections.length} section(s) in the demo · position and attributes from Maximo, shape from the NWR centre line</div></div>
    <div class="actions"><label class="small"><input type="checkbox" id="g-tiles" ${tiles ? "checked" : ""}> Street map (needs internet)</label>
      <select class="bx--select-input" id="g-pick">${ov.sections.map(s => `<option value="${RR.esc(s.assetnum)}" ${s.assetnum === sel ? "selected" : ""}>${RR.esc(s.assetnum)} · ${RR.esc(s.location || "")} · ${s.level}</option>`).join("")}</select></div></div>
  <div class="rr-grid">
   <div class="c12 rr-kpis">
    ${RR.kpi(fm(g.length_m), "Length of centre line (Maximo span " + fm(a.span_m) + ")")}
    ${RR.kpi(g.bearing + "° " + RR.esc(g.compass), "Bearing, A to B")}
    ${RR.kpi(RR.num(g.sinuosity, 3), "Sinuosity (1.000 is dead straight)")}
    ${RR.kpi(g.min_radius_m != null ? g.min_radius_m + " m" : "–", "Tightest curve radius", g.min_radius_m && g.min_radius_m < 1000 ? "warn" : "ok")}
    ${RR.kpi(g.straight_pct + "%", "Straight (radius over 10 km)")}
    ${RR.kpi(lvl, "Alert level now", lvl === "OK" ? "ok" : lvl === "WATCH" ? "warn" : "risk")}
   </div>
   ${RR.card("Network: Wales track assets in the demo", overviewMap(ov.sections, sel, tiles) + `<div class="small muted">Grey = every NWR track line in Wales. Markers = the ${ov.sections.length} sections in the demo, coloured by alert level: ${Object.keys(LV).map(k => `<span style="color:${LV[k]}">●</span> ${k}`).join(" · ")}. Click a marker to open it.</div>`, "c5")}
   ${RR.card("Track section: position and geometry", detailMap(g, a, d.sensor, tiles) + attrib, "c7")}
   ${RR.card("Where it is", kv([["Asset", RR.esc(a.assetnum) + " " + RR.tag(a.status || "–", a.status === "OPERATING" ? "green" : "gray")],
      ["Engineer's line (ELR)", RR.esc(a.elr || g.elr)], ["Track ID / category", RR.esc((a.trackid || g.track) + (a.category ? " · " + a.category : ""))], ["Use", RR.esc(a.use)],
      ["Mileage", a.miles ? RR.esc(a.miles) + " (miles.yards)" : ""], ["Linear reference", a.lrm ? RR.esc(a.lrm) + (a.span_m ? ", span " + fm(a.span_m) : "") : ""],
      ["Nearest address", RR.esc([ad.streetaddress, ad.city, ad.postalcode].filter(Boolean).join(", "))], ["Region", RR.esc([ad.county, ad.regiondistrict].filter(Boolean).join(", "))],
      ["Centre point", ad.latitudey != null ? RR.esc(ll(ad.longitudex, ad.latitudey)) : ""], ["Start (A)", RR.esc(ll(g.start[0], g.start[1]))], ["End (B)", RR.esc(ll(g.end[0], g.end[1]))],
      ["Ownership", RR.esc(a.owner)], ["Line speed", a.speed != null ? RR.num(a.speed, 0) + " mph" : ""], ["Gauge", RR.esc(a.gauge)]]), "c4")}
   ${RR.card("Heat position", kv([["Heat limit (RRMAXTEMP)", a.limit != null ? RR.num(a.limit, 0) + " °C" : "none in Maximo"],
      ["Rail temperature", al && al.temp ? `<b style="color:${al.temp.v > a.limit ? "#da1e28" : "inherit"}">${RR.num(al.temp.v, 1)} °C</b> <span class="small muted">${RR.esc(al.temp.sensor)} · ${RR.fd(al.temp.at)}${al.temp.fresh ? "" : " (stale)"}</span>` : "no sensor reading"],
      ["Prediction", al && al.prediction ? `<b>${(al.prediction.prob * 100).toFixed(0)}%</b> peak ${RR.num(al.prediction.peak, 1)} °C by ${RR.esc(al.prediction.date)} <span class="small muted">${RR.esc(al.prediction.model)}</span>` : "none"],
      ["Why", al && al.why.length ? al.why.map(RR.esc).join("<br>") : "within limits"],
      ["Asset health", a.health != null ? RR.num(a.health, 0) : ""]]) +
      `<div class="rr-h" style="margin-top:1rem">Open events on this section</div>${d.events.length ? d.events.map(evCell).join("") : `<div class="rr-empty">No open events.</div>`}`, "c4")}
   ${RR.card("Waymarks on this section", g.waymarks.length ? `<table class="bx--data-table"><thead><tr><th>Waymark (ELR ${RR.esc(g.elr)})</th><th>Along A to B</th><th>Off the line</th></tr></thead><tbody>
      ${g.waymarks.map(m => `<tr><td><b>${RR.esc(m.label)}</b></td><td>${fm(m.at_m)}</td><td>${m.off_m} m</td></tr>`).join("")}</tbody></table>
      <div class="small muted" style="margin-top:.5rem">Miles and yards are the railway's own chainage. The along-track distance is measured on the centre line from point A.</div>` : `<div class="rr-empty">No waymarks fall on this section.</div>`, "c4")}
   ${RR.card("Curvature along the section", RR.chart({ series: [{ name: "curvature, 1000 ÷ radius (per km)", points: prof, color: "#8a3ffc" }], limit: 1, limitLabel: "1,000 m radius", w: 720, h: 230, xfmt: x => Math.round(x) + " m" }) +
      `<div class="small muted">Higher means a tighter curve. Above the dashed line the radius is under 1,000 m (${g.tight_m} m of this section). Curve radius is calculated from the centre line points; it is a screening figure, not a surveyed alignment.</div>`, "c8")}
   ${RR.card("Geometry summary", kv([["Vertices in source", g.vertices], ["Centre line length", fm(g.length_m)], ["Straight-line A to B", fm(g.chord_m)], ["Sinuosity", RR.num(g.sinuosity, 3)],
      ["Bearing A to B", g.bearing + "° " + g.compass], ["Tightest radius", g.min_radius_m != null ? g.min_radius_m + " m" : "–"], ["Under 1,000 m radius", g.tight_m + " m"], ["Straight", g.straight_pct + "%"]]), "c4")}
   ${RR.card("All sections in the demo", `<table class="bx--data-table"><thead><tr><th>Level</th><th>Section</th><th>Location</th><th>Limit</th><th>Heat events</th><th>Breaches</th><th>TSR days</th><th>Open</th></tr></thead><tbody>${rows}</tbody></table>`, "c12")}
  </div>
  <div class="small muted" style="margin-top:1rem">${RR.esc(ov.copyright)}. NWR Geospatial Track Centre Line and Waymarks 20261123: information only, not for safety-critical decisions.</div>`;

  const go = id => { RR.q.set("a", id); RR.q.delete("e"); history.replaceState(null, "", "?" + RR.q); RR.refresh(); };
  main.querySelectorAll("[data-pick]").forEach(el => el.onclick = e => { e.preventDefault(); go(el.dataset.pick); });
  document.getElementById("g-pick").onchange = e => go(e.target.value);
  document.getElementById("g-tiles").onchange = e => { localStorage.setItem("rr-tiles", e.target.checked ? "on" : "off"); RR.refresh(); };
}
