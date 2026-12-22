async function page(main) {
  const events = await RR.api("/api/events");
  // closure also needs to see events whose WO is complete; list is open events only (resolved ones are done)
  const key = RR.evKey(events);
  if (!key) { main.innerHTML = `<div class="rr-note">No open heat events.</div>`; return; }
  const v = await RR.api("/api/closure/" + key), ev = v.event, w = v.work;
  const done = v.closed;
  const L = v.logs.slice().reverse();
  const at = t => (L.find(l => l.tag === t) || {}).at;
  const lineage = [
    ["Forecast", ev.reportdate, "Event raised", true], ["Decision", at("RR-DECISION"), "Engineering judgement", !!at("RR-DECISION")],
    ["Work", w?.wo.actfinish, w ? w.wo.wonum + " " + w.wo.status : "no WO", !!w && ["COMP", "CLOSE"].includes(w.wo.status)],
    ["Evidence", w?.measurements?.[0]?.at, `${(w?.files || []).length} files`, v.gates[2].ok], ["Approval", at("RR-APPROVAL"), "Route Controller", v.gates[4].ok],
    ["Closure", at("RR-CLOSURE"), "Close and resolve", done]];
  main.innerHTML = `
  <div class="rr-title"><div><h1>Closure verification · ${RR.esc(ev.ticketid)}${w ? " / " + RR.esc(w.wo.wonum) : ""} · ${RR.esc(ev.assetnum)}</h1>
    <div class="sub">${done ? RR.tag("CLOSED", "green") : v.ready ? RR.tag("ALL GATES PASSED: READY TO CLOSE", "green") : RR.tag("CLOSURE BLOCKED", "red")} · event ${RR.st(ev.status)}${w ? " · work order " + RR.st(w.wo.status) : ""}</div></div>
    <div class="actions">${RR.eventSelect(events, key)}${!done ? RR.btn("cl-go", "Close work order and resolve event", v.ready ? "primary" : "danger--tertiary", v.ready ? "" : "") : ""}</div></div>
  <div class="rr-grid">
   ${RR.card("Closure gate (computed live from the records)", v.gates.map(g => RR.check(g.ok, `<b>${RR.esc(g.label)}</b>`, g.detail)).join("") +
     (!v.ready ? `<div class="rr-note bad"><b>Closure is blocked.</b> Missing: ${v.gates.filter(g => !g.ok).map(g => RR.esc(g.label)).join(", ")}. Maximo will refuse the close request until these pass, so a false closure is not possible.</div>`
       : done ? `<div class="rr-note ok">Closed. ${w ? RR.esc(w.wo.wonum) + " is " + RR.esc(w.wo.status) + "; " : ""}event is ${RR.esc(ev.status)}.</div>` : `<div class="rr-note ok">Every gate has passed. Closing sets the work order to CLOSE and walks the event to RESOLVED in Maximo.</div>`), "c6")}
   ${RR.card("Lineage: one navigable timeline", RR.timeline(lineage.map(([t, d, m, ok]) => ({ title: t, text: m, meta: d ? RR.fd(d) : "not yet", state: ok ? "done" : "pending" }))), "c6")}
   ${RR.card("Records in the chain", `<table class="bx--data-table"><thead><tr><th>Record</th><th>Type</th><th>Status</th></tr></thead><tbody>
      <tr><td>${RR.esc(ev.ticketid)}</td><td>Event (incident)</td><td>${RR.st(ev.status)}</td></tr>
      ${w ? `<tr><td>${RR.esc(w.wo.wonum)}</td><td>Work order (${RR.esc(w.wo.jpnum || "")})</td><td>${RR.st(w.wo.status)}</td></tr>` : ""}
      ${v.requests.map(s => `<tr><td>${RR.esc(s.ticketid)}</td><td>Service request</td><td>${RR.st(s.status)}</td></tr>`).join("")}
      ${(w?.followups || []).map(f => `<tr><td>${RR.esc(f.wonum)}</td><td>Follow-up work order</td><td>${RR.st(f.status)}</td></tr>`).join("")}
      ${v.permits.map(p => `<tr><td>${RR.esc(p.permitworknum)}</td><td>Permit</td><td>${RR.st(p.status)}</td></tr>`).join("")}</tbody></table>`, "c6")}
   ${RR.card("Asset TS record (live)", `<dl class="rr-kv"><dt>Asset</dt><dd>${RR.esc(ev.assetnum)}</dd><dt>Health</dt><dd>${RR.num(v.asset?.health, 1)}</dd><dt>Status</dt><dd>${RR.esc(v.asset?.status || "–")}</dd><dt>Work history</dt><dd>${v.history_wo.length} closed WOs shown · ${v.open_work.length} open</dd></dl><div class="small muted" style="margin-top:.5rem">Maximo recalculates asset health in its own scheduled jobs. This app does not write a health value.</div>`, "c6")}
  </div>`;
  RR.pickEvent();
  RR.$("cl-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/event/${key}/close`, {}), r => r.already ? "Already closed" : `${r.wonum} closed; event resolved in Maximo`));
}
