const local = d => { const p = n => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; };
const toIso = v => new Date(v).toISOString().replace(/\.\d+Z$/, "+00:00");

async function page(main) {
  const events = await RR.api("/api/events");
  const key = RR.evKey(events);
  if (!key) { main.innerHTML = `<div class="rr-note">No open heat events. Raise one in <a href="detect.html">Detect</a>.</div>`; return; }
  const b = await RR.api("/api/plan/" + key), ev = b.event, f = RR.facts(b);
  const dec = RR.lastLog(b.logs, "RR-DECISION"), plan = RR.lastLog(b.logs, "RR-PLAN");
  const hasWo = b.wo && b.wostatus !== "CAN";
  const permit = b.permits.find(p => ["ISSUED", "APPROVED"].includes(p.status)) || b.permits[0];
  const sched = b.open_work.filter(w => w.wonum !== b.wo && w.schedstart);
  const inv = b.inventory, jp = b.jobplan;
  const stock = i => (inv[i] || []).reduce((a, x) => a + (x.avail || 0), 0);
  const tomorrow = new Date(); tomorrow.setDate(tomorrow.getDate() + 1); tomorrow.setHours(1, 0, 0, 0);
  const end = new Date(tomorrow); end.setHours(5);
  const breach = f.over ? `forecast exceeds ${f.limit} °C ${f.over[0]} h into the pack` : "no forecast breach in the attached pack";

  const mapCard = await RR.mapCard(ev.assetnum);
  main.innerHTML = `
  <div class="rr-title"><div><h1>Plan delivery for ${RR.esc(ev.ticketid)} · ${RR.esc(ev.assetnum)}</h1>
    <div class="sub">${dec ? `Engineering requirement from ${RR.esc(dec.by)}: <b>${RR.esc(dec.value)}</b>` : RR.tag("No engineering decision recorded yet", "magenta") + " you can still plan, but Alex should decide first"} · ${RR.esc(breach)}</div></div>
    <div class="actions">${RR.eventSelect(events, key)}${hasWo ? `<a class="bx--btn bx--btn--primary bx--btn--sm" href="deliver.html?wo=${RR.esc(b.wo)}">Open ${RR.esc(b.wo)} in Deliver →</a>` : ""}</div></div>
  <div class="rr-grid">
   ${RR.card("Delivery options compared (from Maximo)", `<table class="bx--data-table"><thead><tr><th>Option</th><th>Access</th><th>Materials in stock</th><th>Crew</th><th>Meets the breach window?</th></tr></thead><tbody>
     <tr class="sel"><td><b>★ A · Use the existing permit</b><div class="small muted">Recommended when a permit is already issued</div></td><td>${permit ? `${RR.esc(permit.permitworknum)} ${RR.st(permit.status)}<div class="small muted">${RR.esc(permit.description || "")}</div>` : RR.tag("none on asset", "red")}</td>
       <td>Ballast ${RR.num(stock("BALLAST-T"))} t · clamps ${RR.num(stock("CLAMP-RAIL"), 0)}</td><td>${b.crew_trk.length} TRK-qualified labour records</td><td>${permit ? RR.tag("YES", "green") : RR.tag("NO ACCESS", "red")}</td></tr>
     <tr><td><b>B · New emergency possession</b></td><td>${RR.tag("not in Maximo: must be requested", "magenta")}</td><td>same stock</td><td>overtime</td><td>Possible; disruption not modelled here</td></tr>
     <tr><td><b>C · Wait for scheduled work</b></td><td>${sched.length ? sched.map(w => `${RR.esc(w.wonum)} ${RR.st(w.status)} ${RR.fd(w.schedstart)}`).join("<br>") : "none scheduled"}</td><td>–</td><td>–</td><td>${sched.length && f.over && sched[0].schedstart > new Date(Date.now() + f.over[0] * 36e5).toISOString() ? RR.tag("NO: after breach", "red") : sched.length ? RR.tag("check dates", "magenta") : RR.tag("NO", "red")}</td></tr></tbody></table>
     <div class="small muted" style="margin-top:.5rem">Option B's service impact and possession cost are not held in Maximo, so none are invented.</div>`, "c12")}
   ${hasWo ? RR.card(`Work order ${RR.esc(b.wo)}`, `<dl class="rr-kv"><dt>Status</dt><dd>${RR.st(b.wostatus)}</dd><dt>Job plan</dt><dd>${RR.esc(jp?.jpnum || "–")}</dd><dt>Recorded plan</dt><dd>${plan ? RR.esc(plan.text) + " by " + RR.esc(plan.by) : "created outside this app"}</dd></dl>
      <div class="rr-note ok">A work order already exists for this event, so a second one cannot be created. Continue in <a href="deliver.html?wo=${RR.esc(b.wo)}">Deliver</a>.</div>`, "c6")
   : RR.card("Create the work order in Maximo", `<div class="rr-form">
     <div class="rr-row">${RR.field("Option", `<select class="bx--select-input" id="p-opt"><option>A · existing permit</option><option>B · new emergency possession</option></select>`, "p-opt")}
       ${RR.field("Permit", `<select class="bx--select-input" id="p-permit"><option value="">none</option>${b.permits.map(p => `<option ${permit && p.permitworknum === permit.permitworknum ? "selected" : ""} value="${RR.esc(p.permitworknum)}">${RR.esc(p.permitworknum)} (${RR.esc(p.status)})</option>`).join("")}</select>`, "p-permit")}</div>
     <div class="rr-row">${RR.field("Start", `<input class="bx--text-input" type="datetime-local" id="p-start" value="${local(tomorrow)}">`, "p-start")}${RR.field("Finish", `<input class="bx--text-input" type="datetime-local" id="p-fin" value="${local(end)}">`, "p-fin")}</div>
     <div class="rr-row">${RR.field("Owner (planner)", `<select class="bx--select-input" id="p-owner">${Object.entries(b.persons).map(([k, v]) => `<option value="${k}" ${k === "SPATEL" ? "selected" : ""}>${RR.esc(v)}</option>`).join("")}</select>`, "p-owner")}
       ${RR.field("Supervisor (crew leader)", `<select class="bx--select-input" id="p-sup">${Object.entries(b.persons).map(([k, v]) => `<option value="${k}" ${k === "JREYES" ? "selected" : ""}>${RR.esc(v)}</option>`).join("")}</select>`, "p-sup")}</div>
     <div class="rr-row">${RR.field("Planned labour: TRK operatives", `<input class="bx--text-input" type="number" min="1" id="p-qty" value="6">`, "p-qty")}${RR.field("Hours each", `<input class="bx--text-input" type="number" min="0.5" step="0.5" id="p-hrs" value="4">`, "p-hrs")}</div>
     <div class="rr-row">${RR.field(`Ballast (t) · ${RR.num(stock("BALLAST-T"))} in stock`, `<input class="bx--text-input" type="number" min="0" step="0.1" id="p-bal" value="14">`, "p-bal")}${RR.field(`Rail clamps · ${RR.num(stock("CLAMP-RAIL"), 0)} in stock`, `<input class="bx--text-input" type="number" min="0" id="p-clamp" value="2">`, "p-clamp")}</div>
     ${RR.field("Planner note", `<textarea class="bx--text-area" id="p-note" rows="2">Meets the deadline using the booked block with least avoidable disruption.</textarea>`, "p-note")}
     <label class="rr-opt"><input type="checkbox" id="p-appr" checked>Approve the work order after planning (status APPR, ready for the crew)</label>
     <div>${RR.btn("p-go", "Create work order from " + RR.esc(jp?.jpnum || "job plan"))}</div></div>`, "c7")}
   ${RR.card(`Job plan ${RR.esc(jp?.jpnum || "")}: the steps Jordan will see`, jp ? `<ol style="padding-left:1.25rem;font-size:.875rem;line-height:1.7">${jp.tasks.map(t => `<li>${RR.esc(t.description)}</li>`).join("")}</ol><div class="small muted">Creating the work order generates these ${jp.tasks.length} task rows in Maximo.</div>` : `<div class="rr-empty">Job plan not found.</div>`, hasWo ? "c6" : "c5")}
   ${RR.card("Safety controls carried onto the work order", b.hazards.length ? b.hazards.map(h => `<div class="rr-chk ok"><i>✓</i><div><b>${RR.esc(h.hazardid)}</b> ${RR.esc(h.description)}<span class="d">${(h.precautions || []).length} precautions</span></div></div>`).join("") + `<div class="small muted">Linked as WO safety hazards on creation.</div>` : `<div class="rr-empty">No hazards on the asset.</div>`, "c6")}
   ${mapCard}
   ${RR.card("Other work on the asset", `<table class="bx--data-table"><thead><tr><th>WO</th><th>Description</th><th>Type</th><th>Status</th><th>Scheduled</th></tr></thead><tbody>${b.open_work.map(w => `<tr><td>${RR.esc(w.wonum)}</td><td>${RR.esc(w.description)}</td><td>${RR.esc(w.worktype || "")}</td><td>${RR.st(w.status)}</td><td>${RR.fd(w.schedstart)}</td></tr>`).join("") || `<tr><td colspan=5>None</td></tr>`}</tbody></table>`, "c6")}
  </div>`;
  RR.pickEvent();
  RR.$("p-go")?.addEventListener("click", e => RR.act(e.target, () => {
    const g = id => RR.$(id).value, labor = +g("p-qty") > 0 ? [{ craft: "TRK", hours: +g("p-hrs"), qty: +g("p-qty") }] : [];
    const loc = (inv["BALLAST-T"][0] || {}).location || "STR-CWMBACH", materials = [];
    if (+g("p-bal") > 0) materials.push({ itemnum: "BALLAST-T", qty: +g("p-bal"), location: loc });
    if (+g("p-clamp") > 0) materials.push({ itemnum: "CLAMP-RAIL", qty: +g("p-clamp"), location: loc });
    return RR.api(`/api/event/${key}/plan`, { option: g("p-opt"), permit: g("p-permit") || null, schedstart: toIso(g("p-start")), schedfinish: toIso(g("p-fin")),
      owner: g("p-owner"), supervisor: g("p-sup"), labor, materials, note: g("p-note"), approve: RR.$("p-appr").checked });
  }, r => `Work order ${r.wonum} created in Maximo`));
}
