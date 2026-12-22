async function page(main) {
  const events = await RR.api("/api/events");
  const key = RR.evKey(events);
  if (!key) { main.innerHTML = `<div class="rr-note">No open heat events.</div>`; return; }
  const v = await RR.api("/api/reassess/" + key), ev = v.event, w = v.work, f = RR.facts(v);
  const rq = RR.lastLog(v.logs, "RR-REASSESS"), ap = RR.lastLog(v.logs, "RR-APPROVAL");
  const complete = w && ["COMP", "CLOSE"].includes(w.wo.status);
  const byName = {};
  (w?.measurements || []).forEach(m => { (byName[m.name] ||= {})[m.phase] = m; });
  const rows = Object.entries(byName);
  const defects = (w?.logs || []).filter(l => l.tag === "RR-DEFECT");
  const lastLat = f.latPts.slice(-6), drift = lastLat.length > 1 ? lastLat[lastLat.length - 1][1] - lastLat[0][1] : null;
  const peak = f.peak, margin = peak && f.limit != null ? peak[1] - f.limit : null;
  const followups = w?.followups || [];
  const allOk = rows.every(([, m]) => m.after && RR.inLimit(m.after.value, m.after.limit || m.before?.limit) !== false);

  main.innerHTML = `
  <div class="rr-title"><div><h1>${RR.esc(ev.ticketid)} · Reassess residual risk · ${RR.esc(ev.assetnum)}</h1>
    <div class="sub">${w ? `${RR.esc(w.wo.wonum)} ${RR.st(w.wo.status)} ${w.wo.actfinish ? "finished " + RR.fd(w.wo.actfinish) : ""}` : RR.tag("no work order yet", "magenta")} ${rq ? RR.tag("REASSESSED: " + rq.value, "green") : ""}</div></div>
    <div class="actions">${RR.eventSelect(events, key)}${w ? `<a class="bx--btn bx--btn--secondary bx--btn--sm" href="deliver.html?wo=${RR.esc(w.wo.wonum)}">Open work order</a>` : ""}${RR.btn("ri-go", "Request re-inspection", "tertiary")}</div></div>
  <div class="rr-grid">
   ${RR.card("Before vs after: field evidence (from the work order)", rows.length ? `<table class="bx--data-table"><thead><tr><th>Measure</th><th>Before</th><th>After</th><th>Limit</th><th></th></tr></thead><tbody>${rows.map(([n, m]) => {
      const lim = m.after?.limit || m.before?.limit, ok = m.after ? RR.inLimit(m.after.value, lim) : null;
      return `<tr><td>${RR.esc(n)}</td><td>${m.before ? m.before.value + " " + RR.esc(m.before.unit || "") : "–"}</td><td><b style="color:${ok === false ? "#da1e28" : ok ? "#198038" : "inherit"}">${m.after ? m.after.value + " " + RR.esc(m.after.unit || "") : "–"}</b></td><td>${RR.esc(lim || "–")}</td><td>${ok === true ? RR.tag("within", "green") : ok === false ? RR.tag("outside", "red") : ""}</td></tr>`; }).join("")}
      <tr><td>Open defects</td><td colspan="2">${defects.length}${defects.length ? ": " + defects.map(d => RR.esc(d.value)).join("; ") : ""}</td><td></td><td></td></tr></tbody></table>
      <div style="margin-top:.75rem">${RR.photos(w.wo.wonum, w.files)}</div>` : `<div class="rr-empty">No before/after measurements are recorded against ${w ? RR.esc(w.wo.wonum) : "a work order"} yet.</div>`, "c7")}
   ${RR.card("Live telemetry (sensor " + RR.esc(v.sensor?.assetnum || "–") + ")", RR.chart({ series: [{ name: "Lateral movement mm", points: f.latPts, color: "#8a3ffc" }], w: 460, h: 170, xfmt: x => new Date(x).toLocaleDateString("en-GB", { day: "2-digit", month: "short" }) }) +
      `<div class="small" style="margin-top:.5rem">${drift != null ? `Last ${lastLat.length} readings: ${drift > 0.05 ? "rising " : drift < -0.05 ? "falling " : "stable "}(${drift >= 0 ? "+" : ""}${drift.toFixed(2)} mm). ` : ""}Latest ${RR.num(f.lat?.last)} mm, rail ${RR.num(f.rt?.last)} °C.</div>`, "c5")}
   ${RR.card("Reassessment checklist", [
      RR.check(!!complete, "Work order complete", w ? `${w.wo.wonum} ${w.wo.status}` : "none"),
      RR.check(!!w && w.tasks.length > 0 && w.tasks.every(t => ["COMP", "CLOSE"].includes(t.status)), "All job steps done", w ? `${w.tasks.filter(t => ["COMP", "CLOSE"].includes(t.status)).length}/${w.tasks.length}` : ""),
      RR.check(!!w && (w.wo.labtrans || []).length > 0 && (w.wo.matusetrans || []).length > 0, "Labour and materials recorded", w ? `${(w.wo.labtrans || []).length} labour, ${(w.wo.matusetrans || []).length} material` : ""),
      RR.check(rows.length ? allOk : null, "After evidence within tolerance", rows.length ? "" : "no measurements"),
      RR.check(margin != null ? (margin <= 0 ? true : null) : null, margin > 0 ? "Peak heat not yet passed in the forecast pack" : "Forecast within limit", peak ? `peak ${peak[1]} °C vs ${f.limit} °C` : ""),
      RR.check(followups.length ? true : (defects.length ? false : true), "Defect follow-up raised", followups.map(x => x.wonum).join(", ") || (defects.length ? "defect without follow-up" : "no defects"))].join(""), "c6")}
   ${RR.card("Operating-control decision", !complete ? `<div class="rr-note warn">The work order must be complete (COMP) before residual risk can be reassessed. ${w ? "It is " + RR.esc(w.wo.status) + "." : ""}</div>` : `<div class="rr-form">
      <div class="rr-seg">${["Confirm controlled", "Extend TSR", "Change control"].map((d, i) => `<label><input type="radio" name="rd" value="${d}" ${i === 1 ? "checked" : ""}><span>${d}</span></label>`).join("")}</div>
      ${RR.field("Recommendation to the Route Controller (required)", `<textarea class="bx--text-area" id="rd-txt" rows="3">${margin > 0 ? "Work effective, but forecast peak " + peak[1] + " °C is still above the " + f.limit + " °C limit. Retain the TSR through the peak, then lift if lateral movement stays under 0.8 mm." : "Work effective; evidence within tolerance."}</textarea>`, "rd-txt")}
      <div>${RR.btn("rd-go", rq ? "Send an updated recommendation" : "Send recommendation to Morgan")}</div></div>
      ${rq ? `<div class="rr-note ok"><b>${RR.esc(rq.value)}</b> by ${RR.esc(rq.by)} ${RR.fd(rq.at)}<br>${RR.esc(rq.body)}</div>` : ""}
      ${ap ? `<div class="rr-note ${ap.value.startsWith("Approve") ? "ok" : "warn"}">Route Controller: <b>${RR.esc(ap.value)}</b> ${RR.esc(ap.body)}</div>` : ""}`, "c6")}
  </div>`;
  RR.pickEvent();
  RR.$("ri-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/event/${key}/reinspect`, {}), r => `Re-inspection request ${r.ticketid} raised`));
  RR.$("rd-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/event/${key}/reassess`, { decision: main.querySelector("input[name=rd]:checked").value, recommendation: RR.$("rd-txt").value }), "Recommendation sent: recorded on the event in Maximo"));
}
