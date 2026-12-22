async function page(main) {
  const events = await RR.api("/api/events");
  const key = RR.evKey(events);
  if (!key) { main.innerHTML = `<div class="rr-note">No open heat events.</div>`; return; }
  const v = await RR.api("/api/reassess/" + key), ev = v.event, w = v.work, f = RR.facts(v);
  const rq = RR.lastLog(v.logs, "RR-REASSESS"), ap = RR.lastLog(v.logs, "RR-APPROVAL");
  const approved = ap && rq && ap.id > rq.id && ap.value.startsWith("Approve");
  const pending = rq && !(ap && ap.id > rq.id);
  const reqs = v.requests.filter(s => s.status !== "CLOSED");
  const tsr = v.requests.find(s => s.description.startsWith("Temporary Speed"));
  const peak = f.peak, lat = f.lat?.last;
  const ev1 = (w?.measurements || []).length, photos = (w?.files || []).filter(x => /\.(png|jpe?g)$/i.test(x.name)).length;

  main.innerHTML = `
  <div class="rr-title"><div><h1>Approval request · ${RR.esc(ev.ticketid)} · ${RR.esc(ev.assetnum)}</h1>
    <div class="sub">${rq ? `Requested by ${RR.esc(rq.by)} ${RR.fd(rq.at)}: <b>${RR.esc(rq.value)}</b>` : "No reassessment has been sent yet."} ${approved ? RR.tag("APPROVED", "green") : pending ? RR.tag("AWAITING YOUR APPROVAL", "magenta") : ap ? RR.tag("LAST DECISION: " + ap.value.split(" ")[0].toUpperCase(), "gray") : ""}</div></div>
    <div class="actions">${RR.eventSelect(events, key)}</div></div>
  <div class="rr-grid">
   ${RR.card("Why the restriction exists", `<dl class="rr-kv"><dt>Risk raised</dt><dd>${RR.esc(ev.description)} · ${RR.esc(ev.ticketid)} ${RR.urg(ev.urgency)}</dd>
     <dt>Restriction</dt><dd>${tsr ? `${RR.esc(tsr.ticketid)} ${RR.esc(tsr.description)} ${RR.st(tsr.status)}` : "No TSR request on this event"}</dd>
     <dt>Work completed</dt><dd>${w ? `${RR.esc(w.wo.wonum)} ${RR.st(w.wo.status)} ${w.wo.actfinish ? RR.fd(w.wo.actfinish) : ""}` : "–"}</dd>
     <dt>Forecast peak</dt><dd>${peak ? `${peak[1]} °C (limit ${f.limit} °C)` : "no forecast pack"}</dd>
     <dt>Sensor</dt><dd>${lat != null ? `lateral ${RR.num(lat)} mm, rail ${RR.num(f.rt?.last)} °C` : "–"}</dd></dl>`, "c5")}
   ${RR.card("Evidence summary", [
      RR.check(!!w && ["COMP", "CLOSE"].includes(w.wo.status), "Completed work and before/after evidence", `${photos} photo(s), ${ev1} measurement(s)`),
      RR.check(!!w && f.latPts.length > 0, "Latest sensor measurements", lat != null ? `lateral ${RR.num(lat)} mm` : ""),
      RR.check(!!rq, "Engineering recommendation and rationale", rq ? `${rq.by} · ${rq.value}` : "missing"),
      RR.check(!!(w?.followups || []).length || !(w?.logs || []).some(l => l.tag === "RR-DEFECT"), "Defects have follow-up", (w?.followups || []).map(x => x.wonum).join(", ") || "none needed"),
      w ? `<div style="margin-top:.5rem">${RR.photos(w.wo.wonum, w.files)}</div>` : ""].join(""), "c7", rq && w ? RR.tag("COMPLETE", "green") : RR.tag("INCOMPLETE", "magenta"))}
   ${RR.card("Recommendation from the engineer", rq ? `<div class="rr-pre">${RR.esc(rq.body || rq.value)}</div><div class="small muted" style="margin-top:.4rem">${RR.esc(rq.by)} · ${RR.fd(rq.at)}</div>` : `<div class="rr-empty">Nothing to approve: the engineer has not sent a recommendation (see <a href="reassess.html?e=${RR.esc(key)}">Reassess</a>).</div>`, "c6")}
   ${RR.card("Operational decision", !rq ? `<div class="rr-note warn">Waiting for a reassessment.</div>` : approved ? `<div class="rr-note ok"><b>Approved</b> by ${RR.esc(ap.by)} ${RR.fd(ap.at)}.<br>${RR.esc(ap.body)}</div><div style="margin-top:.75rem"><a class="bx--btn bx--btn--primary bx--btn--sm" href="closure.html?e=${RR.esc(key)}">Go to closure →</a></div>` : `<div class="rr-form">
     <div class="rr-seg">${["Approve", "Reject", "Return"].map((d, i) => `<label><input type="radio" name="ad" value="${d}" ${i === 0 ? "checked" : ""}><span>${d === "Return" ? "Return for evidence" : d}</span></label>`).join("")}</div>
     ${RR.field("Decision note (recorded with your authority and a timestamp)", `<textarea class="bx--text-area" id="ad-note" rows="3">${peak ? `Approved: restriction held until the forecast peak (${peak[1]} °C) has passed. Review against the sensor.` : ""}</textarea>`, "ad-note")}
     <div>${RR.btn("ad-go", "Record decision")}</div></div>
     ${ap ? `<div class="rr-note warn">Previous decision: <b>${RR.esc(ap.value)}</b> ${RR.esc(ap.body)}</div>` : ""}`, "c6")}
   ${RR.card("Open requests on this event", reqs.length ? `<table class="bx--data-table"><thead><tr><th>SR</th><th>Description</th><th>Status</th></tr></thead><tbody>${reqs.map(s => `<tr><td>${RR.esc(s.ticketid)}</td><td>${RR.esc(s.description)}</td><td>${RR.st(s.status)}</td></tr>`).join("")}</tbody></table>` : `<div class="rr-empty">None.</div>`, "c12")}
  </div>`;
  RR.pickEvent();
  RR.$("ad-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api(`/api/event/${key}/authorise`, { decision: main.querySelector("input[name=ad]:checked").value, note: RR.$("ad-note").value }), "Decision recorded on the event in Maximo"));
}
