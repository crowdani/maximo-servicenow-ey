async function page(main) {
  const s = await RR.api("/api/stats");
  const rows = s.sections.filter(r => r.events > 0).slice(0, 12);
  const max = k => Math.max(1, ...rows.map(r => r[k]));
  const repeat = s.sections.filter(r => r.breaches >= 3);
  const top = s.sections[0];
  const bar = (v, m, kind = "") => `<div class="rr-bar ${kind}" title="${v}"><i style="width:${Math.round(v / m * 100)}%"></i></div>`;
  const levers = [
    ["Alert threshold", `Raise the alert earlier on sections with ${repeat.length} or more breach events (${repeat.length} sections today)`],
    ["Inspection interval", `Shorten the ballast inspection interval before summer on the ${repeat.length} repeat sections`],
    ["Preventive maintenance", `Add a pre-season ballast top-up: ${s.sections.reduce((a, r) => a + r.pm, 0)} PM work orders exist across all sections, no PM schedules (PM records) in Maximo`],
    ["Job plan JP-CWR-04", "Add a ballast-depth measurement step and a sensor check, so every heat work order records both"]];

  main.innerHTML = `
  <div class="rr-title"><div><h1>Heat resilience pattern analysis · Wales track</h1>
    <div class="sub">${s.events} heat events in Maximo · ${s.sections.length} track sections · ${repeat.length} repeat-exposure sections (3+ breach events)</div></div>
    <div class="actions">${RR.btn("pr-open", "Draft regime change proposal")}</div></div>
  <div class="rr-grid">
   <div class="c12 rr-kpis">
    ${RR.kpi(repeat.length, "Repeat-exposure sections", "risk")}
    ${RR.kpi(s.median_response_h != null ? RR.num(s.median_response_h, 0) + " h" : "–", `Median response: event raised to work complete (${s.response_n} linked event${s.response_n === 1 ? "" : "s"})`, "warn")}
    ${RR.kpi(s.breaches, "Breach events (urgency High)")}
    ${RR.kpi(s.tsr_days, "Days under TSR (event start to finish)", "warn")}
    ${RR.kpi(s.proposals.length, "Regime proposals raised", "ok")}
   </div>
   ${RR.card("Pattern chain: exposure → restrictions → response", `<table class="bx--data-table"><thead><tr><th>Section</th><th>Location</th><th>Events</th><th>Breaches</th><th>TSR days</th><th>Work orders</th><th>EM / CM / PM</th></tr></thead><tbody>
     ${rows.map(r => `<tr><td><b>${RR.esc(r.assetnum)}</b></td><td>${RR.esc(r.location || "")}</td><td>${bar(r.events, max("events"), "info")}<span class="small">${r.events}</span></td><td>${bar(r.breaches, max("breaches"))}<span class="small">${r.breaches}</span></td><td>${bar(r.tsr_days, max("tsr_days"))}<span class="small">${r.tsr_days}</span></td><td>${r.wos}</td><td>${r.em} / ${r.cm} / ${r.pm}</td></tr>`).join("")}</tbody></table>
     ${top ? `<div class="rr-note"><b>${RR.esc(top.assetnum)}</b> leads on breach events (${top.breaches}) and TSR days (${top.tsr_days}): a strategic issue, not a one-off.</div>` : ""}`, "c8")}
   ${RR.card("Proposed governed changes", `<div class="small muted" style="margin-bottom:.5rem">Levers are suggestions drafted by this app from the pattern; their impact is not modelled. Tick the ones to include.</div>${levers.map(([l, t], i) => `<label class="rr-opt"><input type="checkbox" class="lv" value="${RR.esc(l + ": " + t)}" ${i < 2 ? "checked" : ""}><b>${RR.esc(l)}</b><div class="small muted">${RR.esc(t)}</div></label>`).join("")}
     ${RR.field("Note for the approver", `<textarea class="bx--text-area" id="pr-note" rows="2"></textarea>`, "pr-note")}
     <div style="margin-top:.5rem">${RR.btn("pr-go", "Raise proposal in Maximo")}</div>`, "c4")}
   ${RR.card("Proposals already raised", s.proposals.length ? `<table class="bx--data-table"><thead><tr><th>SR</th><th>Proposal</th><th>By</th><th>Status</th><th>Raised</th></tr></thead><tbody>${s.proposals.map(p => `<tr><td>${RR.esc(p.ticketid)}</td><td>${RR.esc(p.description)}<div class="small muted" style="white-space:pre-line">${RR.esc(String(p.description_longdescription || "").replace(/<[^>]+>/g, " ").slice(0, 300))}</div></td><td>${RR.esc(p.reportedby)}</td><td>${RR.st(p.status)}</td><td>${RR.fd(p.reportdate)}</td></tr>`).join("")}</tbody></table>` : `<div class="rr-empty">No proposals yet. They are stored as service requests starting “RR-PROPOSAL”.</div>`, "c12")}
  </div>`;
  RR.$("pr-open")?.addEventListener("click", () => RR.$("pr-note").scrollIntoView({ behavior: "smooth", block: "center" }));
  RR.$("pr-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api("/api/proposal", { levers: [...main.querySelectorAll(".lv:checked")].map(i => i.value), note: RR.$("pr-note").value, event: RR.q.get("e") || undefined }), r => `Proposal ${r.ticketid} raised in Maximo` + (RR.q.get("e") ? `. ${RR.first("TBROOKS")} now has it in the in-basket.` : "")));
}
