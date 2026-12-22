let timer = null;
const LEVEL = { BREACH: ["BREACH", "red"], FORECAST: ["FORECAST", "magenta"], WATCH: ["WATCH", "warm-gray"], EVENT: ["OPEN EVENT", "blue"], OK: ["OK", "green"] };
const STAGE_PAGE = { Judge: "judge", Plan: "plan", Deliver: "deliver", Reassess: "reassess", Authorise: "authorise", Close: "closure", Done: "improve" };

async function page(main) {
  const d = await RR.api("/api/alerts"), k = d.kpis;
  clearInterval(timer);
  timer = setInterval(() => { if (!document.hidden && document.activeElement?.tagName !== "SELECT") RR.refresh(); }, 15000);
  const age = s => { if (!s) return ""; const m = Math.round((Date.now() - new Date(s)) / 60000); return m < 90 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`; };
  const rows = d.rows.map(r => {
    const [lv, kind] = LEVEL[r.level], t = r.temp, p = r.prediction;
    const hot = t && t.fresh && r.limit != null && t.v > r.limit;
    return `<tr>
      <td>${RR.tag(lv, kind)}</td>
      <td><b>${RR.esc(r.assetnum)}</b><div class="small muted">${RR.esc(r.location || "")} · <a href="geo.html?a=${encodeURIComponent(r.assetnum)}">map</a></div></td>
      <td>${t ? `<b style="color:${hot ? "#da1e28" : "inherit"}">${RR.num(t.v, 1)} °C</b><div class="small muted">${RR.esc(t.sensor)} · ${age(t.at)}${t.fresh ? "" : " (stale)"}</div>` : `<span class="muted">no sensor</span>`}</td>
      <td>${r.limit != null ? RR.num(r.limit, 1) + " °C" : "–"}</td>
      <td>${p ? `<b>${(p.prob * 100).toFixed(0)}%</b> peak ${RR.num(p.peak, 1)} °C<div class="small muted">${RR.esc(p.model)} · ${RR.esc(p.date)}</div>` : `<span class="muted">none</span>`}</td>
      <td>${r.events.length ? r.events.map(e => `<div><a href="${STAGE_PAGE[e.stage]}.html?e=${encodeURIComponent(e.ticketid)}${e.stage === "Deliver" && e.wonum ? "&wo=" + encodeURIComponent(e.wonum) : ""}"><b>${RR.esc(e.ticketid)}</b></a> ${RR.urg(e.urgency)} <span class="small muted">at ${RR.esc(e.stage)}</span></div>`).join("") : `<span class="muted">none</span>`}</td>
      <td class="small">${r.why.map(RR.esc).join("<br>") || "<span class='muted'>within limits</span>"}</td>
      <td>${!r.events.length && ["BREACH", "FORECAST", "WATCH"].includes(r.level) ? `<button class="bx--btn bx--btn--primary bx--btn--sm" data-raise="${RR.esc(r.assetnum)}">Raise event</button>` : ""}</td></tr>`;
  }).join("");
  main.innerHTML = `
  <div class="rr-title"><div><h1>Live heat alerts</h1>
    <div class="sub"><span class="rr-live"></span> Live from Maximo · updated ${new Date(d.asof).toLocaleTimeString("en-GB")} · refreshes every 15 s · ${k.monitored} section(s) hold a heat limit</div></div>
    <div class="actions">${RR.isAdmin() ? `<a class="bx--btn bx--btn--secondary bx--btn--sm" href="detect.html">Make or reset a heat event</a>` : ""}<a class="bx--btn bx--btn--primary bx--btn--sm" href="inbasket.html">Open in-baskets →</a></div></div>
  <div class="rr-grid">
   <div class="c12 rr-kpis">
    ${RR.kpi(k.breach, "Sensor above limit now", k.breach ? "risk" : "ok")}
    ${RR.kpi(k.forecast, "Forecast over limit (model ≥ 70%)", k.forecast ? "risk" : "ok")}
    ${RR.kpi(k.watch, "On watch", k.watch ? "warn" : "ok")}
    ${RR.kpi(k.open_events, "Open heat events")}
    ${RR.kpi(k.monitored, "Sections with a limit in Maximo")}
   </div>
   ${RR.card("Alert board: ranked by urgency", d.rows.length ? `<table class="bx--data-table"><thead><tr><th>Level</th><th>Section</th><th>Rail temperature (sensor)</th><th>Limit</th><th>Prediction</th><th>Events</th><th>Why</th><th></th></tr></thead><tbody>${rows}</tbody></table>
     <div class="small muted" style="margin-top:.5rem">Level is worked out here from Maximo: BREACH = a sensor reading under 24 h old is above <code>RRMAXTEMP</code>; FORECAST = <code>RRPREDICTION</code> in the future, peak above the limit, probability ≥ 70%; WATCH = lower probability or sensor within 3 °C. Stale sensor readings and past predictions are shown but not used. Only sections that hold a limit or have an open event are listed.</div>`
     : `<div class="rr-empty">No section holds a heat limit and nothing is open. ${RR.isAdmin() ? "Use “Make a heat event happen” on the Detect page." : "Nothing needs attention."}</div>`, "c12")}
  </div>`;
  main.querySelectorAll("[data-raise]").forEach(b => b.onclick = () => RR.act(b, async () => {
    const r = await RR.api("/api/event", { assetnum: b.dataset.raise, urgency: 2, text: `Heat alert ${b.dataset.raise}: raised from the live alert board` });
    return r;
  }, r => `Event ${r.ticketid} raised in Maximo. It is now in ${RR.first('AMORENO')}'s in-basket.`));
}
