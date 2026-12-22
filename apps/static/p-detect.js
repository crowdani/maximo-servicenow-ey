async function page(main) {
  const events = await RR.api("/api/events");
  const key = RR.evKey(events);
  if (!key) { main.innerHTML = `<div class="rr-note">No open heat events in Maximo.${RR.isAdmin() ? " Make one happen below." : ""}</div><div class="rr-grid">` + scenarioCard() + `</div>`; return wire(main, events); }
  const b = await RR.api("/api/event/" + key), f = RR.facts(b), ev = b.event, a = b.asset || {};
  const att = n => b.files.filter(x => x.name.startsWith(n)).length;
  const limit = f.limit, peak = f.peak;
  const margin = peak && limit != null ? peak[1] - limit : null;
  const lat = f.lat?.last, latPts = f.latPts;
  const planned = b.open_work.filter(w => w.wonum !== b.wo);
  const permit = b.permits.find(p => p.status === "ISSUED" || p.status === "APPROVED") || b.permits[0];
  const weight = (v, kind = "") => `<div class="rr-bar ${kind}"><i style="width:${v}%"></i></div>`;
  const defects = RR.csvRows(b.files, "geometry-02");
  const sensorFile = RR.fileText(b.files, "telemetry-03");
  const rule = [
    [f.pred ? f.pred.prob >= 0.7 : null, `Model probability ≥ 70%`, f.pred ? `${(f.pred.prob * 100).toFixed(0)}% (${f.pred.model}, peak ${f.pred.peak} °C)` : "no RRPREDICTION on the asset"],
    [margin != null ? margin > 0 : null, "Forecast peak above the asset's stress-free limit", margin != null ? `${peak[1]} °C vs ${limit} °C (${margin > 0 ? "+" : ""}${margin.toFixed(1)})` : "no forecast pack"],
    [events.filter(e => e.assetnum === ev.assetnum).length === 1, "One open event for this asset", `${events.filter(e => e.assetnum === ev.assetnum).length} open on ${ev.assetnum}`],
    [!planned.some(w => w.schedstart && new Date(w.schedstart) > new Date() && new Date(w.schedstart) < new Date(Date.now() + 2 * 864e5)), "No planned work already mitigates it", planned.length ? planned.map(w => w.wonum + " " + w.status).join(", ") : "none open"],
    [!!permit, "Access available (possession / permit)", permit ? `${permit.permitworknum} ${permit.status}` : "no permit on the asset"]];
  const mapCard = await RR.mapCard(ev.assetnum);
  main.innerHTML = `
  <div class="rr-title"><div><h1>Heat-stress risk: ${RR.esc(ev.assetnum)} ${a.location ? "· " + RR.esc(a.location) : ""}</h1>
    <div class="sub">${RR.esc(ev.description)} · <b>${RR.esc(ev.ticketid)}</b> raised ${RR.fd(ev.reportdate)} by ${RR.esc(ev.reportedby || "–")} · ${RR.st(ev.status)} ${RR.urg(ev.urgency)}</div></div>
    <div class="actions">${RR.eventSelect(events, key)}<a class="bx--btn bx--btn--primary bx--btn--sm" href="judge.html?e=${RR.esc(key)}">Hand to ${RR.esc(RR.first("AMORENO"))} (Judge) →</a></div></div>
  <div class="rr-grid">
   <div class="c12 rr-kpis">
    ${RR.kpi(f.pred ? (f.pred.prob * 100).toFixed(0) + "%" : "–", "Model probability of breach (RRPREDICTION)", f.pred && f.pred.prob >= .7 ? "risk" : "")}
    ${RR.kpi(f.over ? "+" + f.over[0] + " h" : "–", "First forecast hour above limit", f.over ? "warn" : "")}
    ${RR.kpi(peak ? peak[1] + " °C" : "–", `Forecast peak (limit ${limit ?? "–"} °C)`, margin > 0 ? "risk" : "")}
    ${RR.kpi(lat != null ? "+" + RR.num(lat, 1) + " mm" : "–", "Sensor lateral movement (latest)", lat > 1 ? "warn" : "")}
    ${RR.kpi(`${f.sources.length} / 5`, `Evidence sources attached (${b.files.length} files)`, f.sources.length === 5 ? "ok" : "warn")}
   </div>
   ${RR.card("Evidence assembled from the record", `<table class="bx--data-table"><thead><tr><th>Source</th><th>Signal</th><th>Finding</th><th>Weight</th></tr></thead><tbody>
    <tr><td><b>Forecast pack</b></td><td>Rail temp forecast (°C)</td><td>${peak ? `Peaks ${peak[1]} °C at +${peak[0]} h` + (margin > 0 ? `, ${margin.toFixed(1)} °C above the ${limit} °C limit` : "") : "No forecast attached"}</td><td>${weight(margin > 0 ? Math.min(100, 50 + margin * 10) : 20)}</td></tr>
    <tr><td><b>Telemetry</b></td><td>Sensor ${RR.esc(b.sensor?.assetnum || "–")}</td><td>${lat != null ? `Lateral movement +${RR.num(lat, 1)} mm` : "No lateral reading"}${latPts.length > 1 ? ` (from ${RR.num(latPts[0][1], 1)} over ${latPts.length} readings)` : ""}${f.rt?.last != null ? `; rail temp last ${RR.num(f.rt.last)} °C` : ""}${sensorFile ? `<div class="small muted">${RR.esc(sensorFile.trim())}</div>` : ""}</td><td>${weight(lat > 1 ? 78 : 35)}</td></tr>
    <tr><td><b>Asset condition</b></td><td>Geometry / defects</td><td>${defects.length ? defects.map(d => RR.esc(d.defect) + " @ " + RR.esc(d.chainage)).join("; ") : "No defects attached"}<div class="small muted">Health ${RR.num(a.health, 1)} · ${b.history_inc.length} earlier events on this asset</div></td><td>${weight(defects.length ? 85 : 30)}</td></tr>
    <tr><td><b>Planned work</b></td><td>Maximo schedule</td><td>${planned.length ? planned.map(w => `${RR.esc(w.wonum)} ${RR.st(w.status)} ${RR.esc(w.description || "")}`).join("<br>") : "Nothing open"}</td><td>${weight(planned.length ? 55 : 20, "info")}</td></tr>
    <tr><td><b>Access</b></td><td>Permit / possession</td><td>${permit ? `${RR.esc(permit.permitworknum)} ${RR.st(permit.status)} ${RR.esc(permit.description || "")}` : "No permit linked"}</td><td>${weight(permit ? 40 : 10, "ok")}</td></tr>
   </tbody></table><div class="small muted" style="margin-top:.5rem">Weights are an indicative visual of how strongly each source supports the alert; the figures beside them are read from Maximo.</div>`, "c8")}
   ${RR.card("Forecast vs limit", RR.chart({ series: [{ name: "Forecast rail temp °C", points: f.rows.map(r => [r[0], r[1]]) }], limit, limitLabel: `${limit} °C limit`, w: 360, h: 220, xfmt: x => "+" + Math.round(x) + "h", marker: peak && margin > 0 ? { x: peak[0], y: peak[1], label: peak[1] + " °C peak" } : null }), "c4")}
   ${RR.card("Live sensor: lateral movement (mm)", RR.chart({ series: [{ name: "LATMOVE", points: latPts, color: "#8a3ffc" }], w: 560, h: 200, xfmt: x => new Date(x).toLocaleDateString("en-GB", { day: "2-digit", month: "short" }) }), "c6")}
   ${RR.card("Live sensor: rail temperature (°C)", RR.chart({ series: [{ name: "RAILTEMP", points: f.rtPts }], limit, w: 560, h: 200, xfmt: x => new Date(x).toLocaleDateString("en-GB", { day: "2-digit", month: "short" }) }), "c6")}
   ${RR.card("Escalation rule check", rule.map(r => RR.check(r[0], r[1], r[2])).join("") + `<div class="rr-note">Rules are evaluated in this app from the Maximo record. Nothing is auto-escalated: ${RR.esc(RR.first("AMORENO"))} decides in step 2.</div>`, "c6", RR.tag(rule.every(r => r[0]) ? "ALL PASSED" : "REVIEW", rule.every(r => r[0]) ? "green" : "magenta"))}
   ${RR.card("Evidence pack in Maximo", `<dl class="rr-kv"><dt>Asset</dt><dd>${RR.esc(ev.assetnum)} ${RR.esc(a.details ? a.details.split("\n")[0] : "")}</dd><dt>Event</dt><dd>${RR.esc(ev.ticketid)} (${RR.esc(ev.status)})</dd><dt>Attachments</dt><dd>${b.files.length}: forecast ${att("forecast-pack")}, telemetry ${att("telemetry")}, geometry ${att("geometry")}, inspection ${att("inspection")}, possession ${att("possession")}</dd><dt>Hazards on file</dt><dd>${b.hazards.map(h => RR.esc(h.hazardid)).join(", ") || "–"}</dd><dt>Reported by</dt><dd>${RR.esc(ev.reportedby || "–")}</dd></dl>
     <div style="margin-top:.75rem">${RR.fileLinks("event", key, b.files.filter(x => !/\.png$/i.test(x.name)))}</div>`, "c6")}
   ${mapCard}
   ${scenarioCard(ev)}
   ${raiseCard()}
  </div>`;
  wire(main, events);
}

function scenarioCard(ev) {
  if (!RR.isAdmin()) return "";
  const isScen = ev && /\(scenario\)/.test(ev.description || "");
  const reset = `<div style="margin-top:.75rem;display:flex;gap:.5rem;flex-wrap:wrap">${isScen ? RR.btn("s-reset", `Reset ${RR.esc(ev.ticketid)}`, "danger--tertiary") : ""}${RR.btn("s-reset-all", "Reset all scenario data", "danger--tertiary")}</div>
    <div class="small muted" style="margin-top:.35rem">Reset finishes and closes the event's work order, closes its requests and the event, then deletes what the scenario wrote on the section: the limit and prediction, the sensor asset and the permit. Real events and records are never touched.</div>`;
  return RR.card("Make a heat event happen", `<div class="rr-form"><div class="rr-row">
    ${RR.field("Track section", `<select class="bx--select-input" id="s-asset"><option>Loading…</option></select>`, "s-asset")}
    ${RR.field("Stress-free limit °C", `<input class="bx--text-input" id="s-limit" type="number" value="48" min="30" max="60">`, "s-limit")}
    ${RR.field("Forecast peak °C", `<input class="bx--text-input" id="s-peak" type="number" value="53" min="30" max="70">`, "s-peak")}
    ${RR.field("Urgency", `<select class="bx--select-input" id="s-urg"><option value="1">1 · High</option><option value="2" selected>2 · Medium</option><option value="3">3 · Low</option></select>`, "s-urg")}</div>
    <div>${RR.btn("s-go", "Make it happen in Maximo")}</div></div>${reset}
    <div class="small muted" style="margin-top:.5rem">Writes to Maximo: the section's limit and prediction, a sensor asset with 7 hourly readings, an issued line-block permit (if none), the incident and a six-file evidence pack. All values are <b>simulated</b> and labelled so. Then follow the event through Judge → Plan → Deliver → Reassess → Authorise → Close.</div>`, "c12");
}

function raiseCard() {
  return RR.card("Raise a heat event in Maximo", `<div class="rr-form"><div class="rr-row">
    ${RR.field("Track section", `<select class="bx--select-input" id="r-asset"><option>Loading…</option></select>`, "r-asset")}
    ${RR.field("Urgency", `<select class="bx--select-input" id="r-urg"><option value="1">1 · High</option><option value="2" selected>2 · Medium</option><option value="3">3 · Low</option></select>`, "r-urg")}</div>
    ${RR.field("Description", `<input class="bx--text-input" id="r-text" maxlength="100" placeholder="Heat alert for the selected section: rail temperature forecast near threshold">`, "r-text")}
    <div>${RR.btn("r-go", "Raise event in Maximo")}</div></div>
    <div class="small muted" style="margin-top:.5rem">Creates an Incident (class INCIDENT) on the asset. It then appears in every app's event picker.</div>`, "c12");
}

function wire(main, events = []) {
  RR.pickEvent();
  const ss = document.getElementById("s-asset");
  if (ss) {
    const busy = new Set(events.map(e => e.assetnum));
    RR.api("/api/assets").then(l => ss.innerHTML = l.filter(a => !busy.has(a.assetnum)).map(a => `<option>${RR.esc(a.assetnum)}</option>`).join(""));
    document.getElementById("s-go").onclick = e => RR.act(e.target, async () => {
      const g = id => document.getElementById(id).value;
      const r = await RR.api("/api/scenario", { assetnum: ss.value, limit: +g("s-limit"), peak: +g("s-peak"), urgency: +g("s-urg") });
      RR.q.set("e", r.ticketid); history.replaceState(null, "", "?" + RR.q); return r;
    }, r => `Event ${r.ticketid} made on ${r.assetnum}: sensor ${r.sensor}, permit ${r.permit}. Next: Judge.`);
    const rs = document.getElementById("s-reset");
    if (rs) rs.onclick = e => RR.act(e.target, async () => {
      const r = await RR.api(`/api/event/${encodeURIComponent(RR.q.get("e"))}/reset`, {});
      RR.q.delete("e"); history.replaceState(null, "", "?" + RR.q); return r;
    }, r => "Reset: " + r.done.join("; "));
    const ra = document.getElementById("s-reset-all");
    if (ra) ra.onclick = e => { if (!confirm("Reset every scenario event and remove everything the scenario wrote in Maximo?")) return;
      RR.act(e.target, async () => { const r = await RR.api("/api/scenario/reset-all", {}); RR.q.delete("e"); history.replaceState(null, "", "?" + RR.q); return r; },
        r => r.done.length ? "Reset: " + r.done.join("; ") + (r.errors.length ? " | not reset: " + r.errors.join("; ") : "") : "Nothing to reset: no scenario data in Maximo"); };
  }
  const sel = document.getElementById("r-asset");
  if (!sel) return;
  RR.api("/api/assets").then(l => sel.innerHTML = l.map(a => `<option>${RR.esc(a.assetnum)}</option>`).join(""));
  document.getElementById("r-go").onclick = e => RR.act(e.target, async () => {
    const r = await RR.api("/api/event", { assetnum: sel.value, urgency: +document.getElementById("r-urg").value, text: document.getElementById("r-text").value });
    RR.q.set("e", r.ticketid); history.replaceState(null, "", "?" + RR.q); return r;
  }, r => `Event ${r.ticketid} raised in Maximo`);
}
