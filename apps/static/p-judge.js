async function page(main) {
  const events = await RR.api("/api/events");
  const key = RR.evKey(events);
  if (!key) { main.innerHTML = `<div class="rr-note">No open heat events. Raise one in <a href="detect.html">Detect</a>.</div>`; return; }
  const b = await RR.api("/api/event/" + key), f = RR.facts(b), ev = b.event, a = b.asset || {};
  const dec = RR.lastLog(b.logs, "RR-DECISION");
  const notes = b.logs.filter(w => w.tag === "RR-NOTE");
  const closed = ["RESOLVED", "CLOSED", "CAN"].includes(ev.status);
  const defects = RR.csvRows(b.files, "geometry-02");
  const insp = RR.fileText(b.files, "inspection-01"), cut = RR.fileText(b.files, "forecast-pack-03"), health = RR.fileText(b.files, "telemetry-03");
  const peak = f.peak, margin = peak && f.limit != null ? peak[1] - f.limit : null;
  const reqSR = k => b.requests.find(s => s.description.startsWith({ inspection: "Inspect", intervention: "Intervene", tsr: "Temporary Speed" }[k]) && s.status !== "CLOSED");
  const gaps = [];
  if (defects.length) gaps.push(...defects.map(d => `${d.defect} at ${d.chainage}`));
  if (!b.files.some(x => x.name.startsWith("inspection"))) gaps.push("no inspection record attached");

  const mapCard = await RR.mapCard(ev.assetnum);
  main.innerHTML = `
  <div class="rr-title"><div><h1>${RR.esc(ev.ticketid)} · ${RR.esc(ev.description)}</h1>
    <div class="sub">${RR.esc(ev.assetnum)} · reported ${RR.fd(ev.reportdate)} by ${RR.esc(ev.reportedby || "–")} · ${RR.st(ev.status)} ${RR.urg(ev.urgency)} ${dec ? RR.tag("DECIDED: " + dec.value.split(" (")[0], "green") : RR.tag("AWAITING ENGINEERING DECISION", "magenta")}</div></div>
    <div class="actions">${RR.eventSelect(events, key)}<a class="bx--btn bx--btn--secondary bx--btn--sm" href="plan.html?e=${RR.esc(key)}">Plan delivery →</a></div></div>
  <div class="rr-grid">
   <div class="c12 rr-kpis">
    ${RR.kpi(f.pred ? (f.pred.prob * 100).toFixed(0) + "%" : "–", "Model probability of breach", f.pred && f.pred.prob > .7 ? "risk" : "")}
    ${RR.kpi(f.over ? "+" + f.over[0] + " h" : "–", "Time until forecast exceeds limit", "warn")}
    ${RR.kpi(margin != null ? (margin > 0 ? "+" : "") + margin.toFixed(1) + " °C" : "–", `Forecast peak vs ${f.limit ?? "–"} °C limit`, margin > 0 ? "risk" : "ok")}
    ${RR.kpi(gaps.length, "Gaps / defects in the evidence", gaps.length ? "warn" : "ok")}
    ${RR.kpi(b.requests.filter(s => s.status !== "CLOSED").length, "Open requests raised from this event")}
   </div>
   <div class="c12"><div class="rr-tabs"><button class="on" data-tab="ev">Evidence</button><button data-tab="hist">Asset history</button><button data-tab="loc">Local knowledge (${notes.length})</button><button data-tab="audit">Audit trail (${b.logs.filter(w => w.tag).length})</button></div></div>
   <div class="c12 rr-pane on" data-pane="ev"><div class="rr-grid" style="margin:0">
     ${mapCard}
     ${RR.card("Rail temperature forecast and sensor readings", RR.chart({ series: [{ name: "Forecast °C (attached pack)", points: f.rows }], limit: f.limit, limitLabel: `Stress-free limit ${f.limit} °C`, xfmt: x => "+" + Math.round(x) + "h", marker: peak && margin > 0 ? { x: peak[0], y: peak[1], label: peak[1] + " °C" } : null }), "c7")}
     ${RR.card("Data validation", `${RR.check(f.lat?.lastdate ? (Date.now() - new Date(f.lat.lastdate) < 3 * 864e5 ? true : null) : null, "Sensor " + RR.esc(b.sensor?.assetnum || "–") + (f.lat?.lastdate && Date.now() - new Date(f.lat.lastdate) >= 3 * 864e5 ? " last reading is stale" : " reporting"), f.lat?.lastdate ? "Last lateral reading " + RR.fd(f.lat.lastdate) : "no reading")}
       ${health ? RR.check(true, "Sensor health file", health.trim()) : RR.check(null, "No sensor health file attached")}
       ${RR.check(f.pred ? true : null, "Prediction on the asset (RRPREDICTION)", f.pred ? `${f.pred.peak} °C peak, ${(f.pred.prob * 100).toFixed(0)}%, ${f.pred.model}, ${f.pred.date}` : "none published")}
       ${gaps.length ? gaps.map(g => RR.check(null, "Open item: " + RR.esc(g), "Check or request an inspection")).join("") : RR.check(true, "No defects on file")}
       ${insp ? `<div class="rr-note"><b>Last inspection:</b> ${RR.esc(insp.trim())}</div>` : ""}`, "c5")}
   </div></div>
   <div class="c12 rr-pane" data-pane="hist"><div class="rr-grid" style="margin:0">
     ${RR.card("Earlier events on " + RR.esc(ev.assetnum), b.history_inc.length ? `<table class="bx--data-table"><thead><tr><th>Event</th><th>Description</th><th>Urgency</th><th>Status</th><th>Reported</th></tr></thead><tbody>${b.history_inc.map(i => `<tr><td>${RR.esc(i.ticketid)}</td><td>${RR.esc(i.description)}</td><td>${RR.urg(i.urgency)}</td><td>${RR.st(i.status)}</td><td>${RR.fdate(i.reportdate)}</td></tr>`).join("")}</tbody></table>` : `<div class="rr-empty">No earlier events.</div>`, "c7")}
     ${RR.card("Work on " + RR.esc(ev.assetnum), `<table class="bx--data-table"><thead><tr><th>WO</th><th>Description</th><th>Status</th></tr></thead><tbody>${[...b.open_work, ...b.history_wo].map(w => `<tr><td>${RR.esc(w.wonum)}</td><td>${RR.esc(w.description)}</td><td>${RR.st(w.status)}</td></tr>`).join("")}</tbody></table>`, "c5")}
   </div></div>
   <div class="c12 rr-pane" data-pane="loc"><div class="rr-grid" style="margin:0">
     ${RR.card("Local knowledge", (cut ? `<div class="rr-note"><b>From the forecast pack:</b> ${RR.esc(cut.trim())}</div>` : "") + (notes.length ? notes.map(n => `<div class="rr-chk"><i>•</i><div>${RR.esc(n.body || n.value)}<span class="d">${RR.esc(n.by)} · ${RR.fd(n.at)}</span></div></div>`).join("") : `<div class="rr-empty">No local knowledge recorded yet.</div>`) + `<div class="rr-form" style="margin-top:1rem"><textarea class="bx--text-area" id="k-text" rows="3" placeholder="e.g. cutting faces south and holds heat longer than the forecast grid"></textarea><div>${RR.btn("k-go", "Add to the event", "tertiary")}</div></div>`, "c12")}
   </div></div>
   <div class="c12 rr-pane" data-pane="audit"><div class="rr-grid" style="margin:0">
     ${RR.card("Audit trail (worklogs on " + RR.esc(key) + ")", b.logs.length ? RR.timeline(b.logs.slice().reverse().map(w => ({ title: w.text, text: w.body, meta: `${w.by} · ${RR.fd(w.at)}`, state: w.tag ? "done" : "" }))) : `<div class="rr-empty">No worklogs yet.</div>`, "c12")}
   </div></div>
   ${RR.card("Engineering decision", closed ? `<div class="rr-note">This event is ${RR.esc(ev.status)}; no further decision can be recorded.</div>` : `<div class="rr-form">
     <div class="rr-seg" id="d-seg">${["Escalate", "Hold", "Downgrade", "Monitor"].map((d, i) => `<label><input type="radio" name="d" value="${d}" ${i === 0 ? "checked" : ""}><span>${d}</span></label>`).join("")}</div>
     ${RR.field("Rationale (required: it is recorded in the audit trail)", `<textarea class="bx--text-area" id="d-why" rows="3">${margin > 0 ? `Forecast peaks ${peak[1]} °C against the ${f.limit} °C limit` + (gaps.length ? `; ${gaps.join(", ")}.` : ".") : ""}</textarea>`, "d-why")}
     <div id="d-req"><label class="bx--label">Requests to raise in Maximo (service requests linked to this event)</label>
      ${[["inspection", `Inspection of ${ev.assetnum} (within 12 h)`], ["intervention", "Intervention: ballast top-up and de-stress check"], ["tsr", "Temporary Speed Restriction 20 mph"]].map(([k, l]) => { const s = reqSR(k); return `<label class="rr-opt"><input type="checkbox" value="${k}" ${s ? "disabled" : "checked"}>${l}${s ? ` ${RR.tag("raised " + s.ticketid, "green")}` : ""}</label>`; }).join("")}</div>
     <div>${RR.btn("d-go", "Submit decision and raise requests")}</div></div>
     <div class="rr-note">On submit: the rationale is written to Maximo as a worklog on ${RR.esc(key)}; Escalate creates service requests, sets urgency to High and moves the event to QUEUED.</div>`, "c7")}
   ${RR.card("Requests raised from this event", b.requests.length ? `<table class="bx--data-table"><thead><tr><th>SR</th><th>Description</th><th>Status</th></tr></thead><tbody>${b.requests.map(s => `<tr><td>${RR.esc(s.ticketid)}</td><td>${RR.esc(s.description)}</td><td>${RR.st(s.status)}</td></tr>`).join("")}</tbody></table>` : `<div class="rr-empty">None yet.</div>`, "c5")}
  </div>`;
  RR.tabs(main); RR.pickEvent();
  RR.$("k-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/event/${key}/note`, { text: RR.$("k-text").value }), "Local knowledge saved to Maximo"));
  RR.$("d-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/event/${key}/decide`, {
    decision: main.querySelector("input[name=d]:checked").value, rationale: RR.$("d-why").value,
    requests: [...main.querySelectorAll("#d-req input:checked:not(:disabled)")].map(i => i.value)
  }), r => `Decision recorded${r.requests.length ? "; raised " + r.requests.join(", ") : ""}`));
}
