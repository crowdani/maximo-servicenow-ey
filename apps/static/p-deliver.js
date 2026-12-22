const STEPS = ["Pack", "Before", "Work", "After & sign-off"];

async function page(main) {
  let wo = RR.q.get("wo");
  if (!wo) {
    const tasks = await RR.api("/api/tasks");
    if (!tasks.length) { main.innerHTML = `<div class="rr-note">No heat-risk work orders ready for a crew. Create one in <a href="plan.html">Plan</a>.</div>`; return; }
    main.innerHTML = `<div class="rr-phone"><div class="hdr"><div class="s">My tasks · crew</div><h4>Choose a work order</h4></div><div class="body">
      ${tasks.map(t => `<a class="mcard" style="text-decoration:none;color:inherit" href="?wo=${RR.esc(t.wonum)}"><b>${RR.esc(t.wonum)}</b> ${RR.st(t.status)}<br>${RR.esc(t.description)}<div class="small muted">${RR.esc(t.assetnum)} · ${RR.fd(t.schedstart)} · ${RR.esc(t.origrecordid || "")}</div></a>`).join("")}</div></div>`;
    return;
  }
  const v = await RR.api("/api/deliver/" + wo), w = v.wo, ev = w.origrecordid;
  const step = +(sessionStorage.getItem("rr-step-" + wo) || (w.status === "COMP" || w.status === "CLOSE" ? 3 : w.status === "INPRG" ? 1 : 0));
  const go = n => { sessionStorage.setItem("rr-step-" + wo, n); RR.refresh(); };
  const before = v.measurements.filter(m => m.phase === "before"), after = v.measurements.filter(m => m.phase === "after");
  const done = ["COMP", "CLOSE"].includes(w.status), running = w.status === "INPRG";
  const tasksDone = v.tasks.filter(t => ["COMP", "CLOSE"].includes(t.status)).length;
  const names = v.files.map(f => f.name);
  const nb = names.filter(n => n.includes("-before-")).length, na = names.filter(n => n.includes("-after-")).length;
  const labour = w.labtrans || [], mats = w.matusetrans || [];
  const temp = v.sensor?.meters?.RAILTEMP?.last, lat = v.sensor?.meters?.LATMOVE?.last, limit = v.asset?.limit;
  const locked = !running ? `<div class="rr-note warn">Work order is ${RR.esc(w.status)}. ${w.status === "APPR" || w.status === "DEFERRED" ? "Start the work on the first screen to record anything." : "It is read-only."}</div>` : "";
  const defaultCrew = v.crew.includes(w.supervisor) ? w.supervisor : (v.crew[0] || "");
  const meas = (m) => { const ok = RR.inLimit(m.value, m.limit); return `<div>${RR.esc(m.name)} <b style="color:${ok === false ? "#da1e28" : ok ? "#198038" : "inherit"}">${m.value > 0 && m.unit === "mm" && /align/i.test(m.name) ? "+" : ""}${m.value} ${RR.esc(m.unit || "")}</b>${m.limit ? ` <span class="small muted">(limit ${RR.esc(m.limit)})</span>` : ""}</div>`; };

  const screens = [
   `<div class="hdr"><div class="s">My tasks · ${RR.esc(w.owner || "crew")} · supervisor ${RR.esc(w.supervisor || "–")}</div><h4>${RR.esc(w.wonum)} · ${RR.esc(w.description)}</h4><div class="s">${RR.fd(w.schedstart)} – ${RR.fd(w.schedfinish)} · ${RR.st(w.status)}</div></div>
    <div class="body">
     <div class="mcard"><h5>Asset</h5><b>${RR.esc(w.assetnum)}</b> · ${RR.esc(w.location || "")}<br><span class="small muted">${ev ? "Heat event " + RR.esc(ev) : ""}</span>${mapSvg}</div>
     <div class="mcard"><h5>Access and safety controls</h5>
       ${v.permit ? RR.check(v.permit.status === "ISSUED", `Permit ${RR.esc(v.permit.permitworknum)} ${RR.esc(v.permit.status)}`, v.permit.description) : RR.check(null, "No permit linked to this work order")}
       ${v.hazards.map(h => `<div class="rr-chk ok"><i>✓</i><div>${RR.esc(h.description)}<span class="d">${(h.precautions || []).map(p => RR.esc(p.description)).slice(0, 2).join(" · ")}</span></div></div>`).join("")}</div>
     <div class="mcard"><h5>Latest conditions (sensor)</h5>Rail temp <b style="color:${temp > limit ? "#da1e28" : "inherit"}">${RR.num(temp)} °C</b> (limit ${limit ?? "–"}) · Lateral ${RR.num(lat)} mm</div>
     <div class="mcard"><h5>Job steps (${v.tasks.length})</h5>${v.tasks.map(t => `<div>${t.taskid / 10}. ${RR.esc(t.description)} ${RR.st(t.status)}</div>`).join("")}</div>
     <div class="mcard"><h5>Planned</h5>${(w.wplabor || []).map(l => `${l.quantity} × ${RR.esc(l.craft)} · ${l.laborhrs} h`).join("<br>") || "No planned labour"}<br>${(w.wpmaterial || []).map(m => `${m.itemqty} × ${RR.esc(m.itemnum)}`).join(" · ")}</div></div>
    <div class="foot">${["APPR", "DEFERRED"].includes(w.status) ? RR.btn("s-start", w.status === "DEFERRED" ? "Resume work" : "Start work") : ""}${running || done ? RR.btn("s-next", "Proceed →", "primary", `onclick=""`) : ""}</div>`,

   `<div class="hdr"><div class="s">Step 1 · Before evidence</div><h4>Capture “before” condition</h4></div>
    <div class="body">${locked}
     <div class="mcard"><h5>Photos (${nb})</h5>${RR.photos(wo, v.files, f => f.name.includes("-before-"))}${running ? `<div style="margin-top:.5rem"><input type="file" accept="image/*" capture="environment" id="ph-before"></div>` : ""}</div>
     <div class="mcard"><h5>Measurements before</h5>${before.map(meas).join("") || `<span class="muted">None recorded</span>`}
       ${running ? `<div class="rr-row" style="margin-top:.5rem"><input class="bx--text-input" id="m-b-name" value="Lateral alignment"><input class="bx--text-input" id="m-b-val" type="number" step="0.1" placeholder="value"><input class="bx--text-input" id="m-b-unit" value="mm" style="max-width:5rem"><input class="bx--text-input" id="m-b-lim" placeholder="limit e.g. ±1.0"></div><div style="margin-top:.5rem">${RR.btn("m-b-go", "Add measurement", "tertiary")}</div>` : ""}</div>
     <div class="mcard"><h5>Site check vs plan</h5>${RR.check(running ? null : true, "Conditions match plan", running ? "If not, stop and raise an exception" : "")}</div></div>
    <div class="foot">${running ? RR.btn("ex-open", "Stop / raise exception", "danger") : ""}${RR.btn("s-next", "Proceed →")}</div>`,

   `<div class="hdr"><div class="s">Steps 2–5 · ${tasksDone} of ${v.tasks.length} complete</div><h4>Intervention and records</h4></div>
    <div class="body">${locked}
     <div class="mcard"><h5>Progress</h5><div class="rr-bar info"><i style="width:${v.tasks.length ? tasksDone / v.tasks.length * 100 : 0}%"></i></div>
       ${v.tasks.map(t => `<label class="rr-chk ${["COMP", "CLOSE"].includes(t.status) ? "ok" : ""}" style="cursor:${running ? "pointer" : "default"}"><input type="checkbox" data-task="${t.taskid}" ${["COMP", "CLOSE"].includes(t.status) ? "checked disabled" : ""} ${running ? "" : "disabled"}> <div>${t.taskid / 10}. ${RR.esc(t.description)}</div></label>`).join("")}</div>
     <div class="mcard"><h5>Materials used (${mats.length})</h5>${mats.map(m => `${RR.esc(m.itemnum)} <b>${Math.abs(m.quantity)}</b>`).join(" · ") || `<span class="muted">None issued</span>`}
       ${running ? `<div class="rr-row" style="margin-top:.5rem"><select class="bx--select-input" id="mt-item"><option>BALLAST-T</option><option>CLAMP-RAIL</option></select><input class="bx--text-input" id="mt-qty" type="number" step="0.1" min="0" placeholder="qty"></div><div class="small muted">In stock: ballast ${RR.num(v.inventory["BALLAST-T"]?.[0]?.avail)} t, clamps ${RR.num(v.inventory["CLAMP-RAIL"]?.[0]?.avail, 0)}</div><div style="margin-top:.5rem">${RR.btn("mt-go", "Issue from store", "tertiary")}</div>` : ""}</div>
     <div class="mcard"><h5>Labour (${labour.length})</h5>${labour.map(l => `${RR.esc(l.laborcode)} ${l.regularhrs} h`).join(" · ") || `<span class="muted">None recorded</span>`}
       ${running ? `<div class="rr-row" style="margin-top:.5rem"><select class="bx--select-input" id="lb-code">${v.crew.map(c => `<option ${c === defaultCrew ? "selected" : ""}>${RR.esc(c)}</option>`).join("")}</select><input class="bx--text-input" id="lb-hrs" type="number" step="0.25" min="0" max="24" placeholder="hours" value="4"></div><div style="margin-top:.5rem">${RR.btn("lb-go", "Record labour", "tertiary")}</div>` : ""}</div>
     <div class="mcard"><h5>Defects found (${v.logs.filter(l => l.tag === "RR-DEFECT").length})</h5>${v.logs.filter(l => l.tag === "RR-DEFECT").map(l => `${RR.tag("DEFECT", "magenta")} ${RR.esc(l.value)}`).join("<br>")}
       ${v.followups.length ? `<div class="small muted">Follow-up WOs: ${v.followups.map(f => RR.esc(f.wonum)).join(", ")}</div>` : ""}
       ${running ? `<div class="rr-row" style="margin-top:.5rem"><input class="bx--text-input" id="df-ch" placeholder="chainage e.g. 171m 0440yd" style="max-width:9rem"><input class="bx--text-input" id="df-text" placeholder="what you found"></div><label class="small"><input type="checkbox" id="df-fu" checked> Raise follow-up work order</label><div style="margin-top:.5rem">${RR.btn("df-go", "Record defect", "tertiary")}</div>` : ""}</div>
     <div class="mcard" style="background:#fff1f1;border-color:#ffb3b8"><b style="color:#da1e28">Conditions different?</b><br><span class="small">Raise an exception to stop work. The work order moves to DEFERRED and the event is notified.</span></div></div>
    <div class="foot">${running ? RR.btn("ex-open", "Raise exception", "danger") : ""}${RR.btn("s-next", "Next step →")}</div>`,

   `<div class="hdr"><div class="s">Step 6 · After evidence</div><h4>Capture “after” and complete</h4></div>
    <div class="body">${locked}
     <div class="mcard"><h5>After photos (${na})</h5>${RR.photos(wo, v.files, f => f.name.includes("-after-"))}${running ? `<div style="margin-top:.5rem"><input type="file" accept="image/*" capture="environment" id="ph-after"></div>` : ""}</div>
     <div class="mcard"><h5>After measurements</h5>${after.map(meas).join("") || `<span class="muted">None recorded</span>`}
       ${running ? `<div class="rr-row" style="margin-top:.5rem"><input class="bx--text-input" id="m-a-name" value="Lateral alignment"><input class="bx--text-input" id="m-a-val" type="number" step="0.1" placeholder="value"><input class="bx--text-input" id="m-a-unit" value="mm" style="max-width:5rem"><input class="bx--text-input" id="m-a-lim" placeholder="limit e.g. ±1.0"></div><div style="margin-top:.5rem">${RR.btn("m-a-go", "Add measurement", "tertiary")}</div>` : ""}</div>
     <div class="mcard"><h5>Completion checklist (live)</h5>
       ${RR.check(tasksDone === v.tasks.length && v.tasks.length > 0, "All job steps complete", `${tasksDone}/${v.tasks.length}`)}
       ${RR.check(nb > 0 && na > 0, "Before and after photos", `${nb} before · ${na} after`)}
       ${RR.check(labour.length > 0, "Labour recorded", `${labour.length} transaction(s)`)}
       ${RR.check(mats.length > 0 ? true : null, "Materials recorded", `${mats.length} issue(s)`)}</div>
     ${done ? `<div class="rr-note ok"><b>Work complete.</b> ${(v.logs.find(l => l.tag === "RR-SIGNOFF") || {}).value ? "Signed off by " + RR.esc(v.logs.find(l => l.tag === "RR-SIGNOFF").value) + "." : ""} Alex can now reassess residual risk.</div>`
       : `<div class="mcard"><h5>Sign-off</h5><input class="bx--text-input" id="so-name" placeholder="type your name" value="${RR.esc(RR.state.user === "JREYES" ? RR.state.me.name : "")}"></div>`}</div>
    <div class="foot">${RR.btn("s-back", "← Back", "secondary")}${running ? RR.btn("so-go", "Complete work order") : ev ? `<a class="bx--btn bx--btn--primary bx--btn--sm" href="reassess.html?e=${RR.esc(ev)}">Reassess →</a>` : ""}</div>`];

  const mapSvg = await RR.trackMap(w.assetnum, { w: 340, h: 260, sensor: true });
  main.innerHTML = `<div class="rr-phone"><div class="rr-steps">${STEPS.map((s, i) => `<button data-s="${i}" class="${i === step ? "on" : ""}">${i + 1} ${s}</button>`).join("")}</div>${screens[step]}</div>`;
  main.querySelectorAll(".rr-steps button").forEach(b => b.onclick = () => go(+b.dataset.s));
  RR.$("s-next")?.addEventListener("click", () => go(Math.min(3, step + 1)));
  RR.$("s-back")?.addEventListener("click", () => go(step - 1));
  RR.$("s-start")?.addEventListener("click", e => RR.act(e.target, async () => { const r = await RR.api(`/api/wo/${wo}/start`, {}); sessionStorage.setItem("rr-step-" + wo, 1); return r; }, "Work started: WO is now INPRG"));

  const meas1 = (p, phase) => RR.$(`m-${p}-go`)?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/wo/${wo}/measure`, {
    name: RR.$(`m-${p}-name`).value, phase, value: RR.$(`m-${p}-val`).value, unit: RR.$(`m-${p}-unit`).value, limit: RR.$(`m-${p}-lim`).value }), "Measurement written to the work order"));
  meas1("b", "before"); meas1("a", "after");

  const photo = kind => RR.$("ph-" + kind)?.addEventListener("change", async e => {
    const f = e.target.files[0]; if (!f) return;
    await RR.act(null, () => RR.api(`/api/wo/${wo}/photo?kind=${kind}&filename=${encodeURIComponent(f.name)}`, f, { raw: true, type: f.type || "image/jpeg" }), "Photo attached to the work order");
  });
  photo("before"); photo("after");

  main.querySelectorAll("input[data-task]").forEach(c => c.onchange = () => RR.act(c, () => RR.api(`/api/wo/${wo}/task`, { taskid: +c.dataset.task }), "Step completed in Maximo"));
  RR.$("mt-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/wo/${wo}/material`, { itemnum: RR.$("mt-item").value, qty: RR.$("mt-qty").value }), "Material issued against the work order"));
  RR.$("lb-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/wo/${wo}/labour`, { laborcode: RR.$("lb-code").value, hours: RR.$("lb-hrs").value, craft: "TRK" }), "Labour transaction recorded"));
  RR.$("df-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/wo/${wo}/defect`, { chainage: RR.$("df-ch").value, text: RR.$("df-text").value, followup: RR.$("df-fu").checked }), r => r.followup ? `Defect logged; follow-up ${r.followup} raised` : "Defect logged"));
  RR.$("ex-open")?.addEventListener("click", () => {
    const t = prompt("What is different on site? Work will stop (DEFERRED) and the event is notified.");
    if (t) RR.act(null, () => RR.api(`/api/wo/${wo}/exception`, { text: t }), "Work stopped; exception recorded on the work order and event");
  });
  RR.$("so-go")?.addEventListener("click", e => RR.act(e.target, async () => { const r = await RR.api(`/api/wo/${wo}/complete`, { signoff: RR.$("so-name").value }); sessionStorage.setItem("rr-step-" + wo, 3); return r; }, "Work order COMPLETE: signed off and recorded in Maximo"));
}
