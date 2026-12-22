let selected = null, env = 12;

async function page(main) {
  const p = await RR.api("/api/portfolio");
  const dec = p.decisions;
  const maxB = Math.max(1, ...p.sections.map(r => r.breaches)), maxE = Math.max(1, ...p.sections.map(r => r.events)), maxW = Math.max(1, ...p.sections.map(r => r.wos)), maxT = Math.max(1, ...p.sections.map(r => r.tsr_days));
  // Evidence score 0-100, transparent and derived from Maximo counts: breaches 40%, TSR days 25%, events 15%, work orders 15%, low health 5%.
  const score = r => Math.round(40 * r.breaches / maxB + 25 * r.tsr_days / maxT + 15 * r.events / maxE + 15 * r.wos / maxW + 5 * (1 - Math.min(100, r.health ?? 100) / 100));
  let ranked = p.sections.map(r => ({ ...r, score: score(r) })).sort((a, b) => b.score - a.score).slice(0, 12);
  const want = RR.q.get("a");                 // from the in-basket: open the section that has a proposal waiting
  if (want && !ranked.some(r => r.assetnum === want)) { const r = p.sections.find(x => x.assetnum === want); if (r) ranked.push({ ...r, score: score(r) }); }
  if (want) { selected = want; RR.q.delete("a"); history.replaceState(null, "", location.pathname + (RR.q.toString() ? "?" + RR.q : "")); }
  selected = ranked.find(r => r.assetnum === selected)?.assetnum || ranked[0]?.assetnum;
  const sel = ranked.find(r => r.assetnum === selected);
  const funded = Object.values(dec).filter(d => d.decision !== "Monitor");
  const allocated = funded.reduce((a, d) => a + d.cost, 0);
  const dTag = d => d ? RR.tag(d.decision.toUpperCase(), d.decision === "Adapt" ? "green" : d.decision === "Renew" ? "blue" : "gray") : RR.tag("UNDECIDED", "outline");
  const cur = dec[selected];

  main.innerHTML = `
  <div class="rr-title"><div><h1>Resilience investment prioritisation · Wales &amp; Borders</h1>
    <div class="sub">${p.sections.length} candidate sections ranked on Maximo evidence · select a row to open its evidence and record a decision</div></div>
    <div class="actions"><label class="bx--label" style="margin:0">Capital envelope £M</label><input class="bx--text-input" id="env" type="number" min="0" step="0.5" value="${env}" style="width:6rem"></div></div>
  <div class="rr-grid">
   <div class="c12 rr-kpis">
    ${RR.kpi("£" + env.toFixed(1) + "M", "Capital envelope (set above)")}
    ${RR.kpi("£" + allocated.toFixed(1) + "M", `Allocated to ${funded.length} section${funded.length === 1 ? "" : "s"} (decisions recorded in Maximo)`, allocated > env ? "risk" : "ok")}
    ${RR.kpi("£" + Math.max(0, env - allocated).toFixed(1) + "M", "Remaining", allocated > env ? "risk" : "")}
    ${RR.kpi(p.tsr_days, "Days under TSR across all sections", "warn")}
    ${RR.kpi(Object.keys(dec).length, "Sections with a decision")}
   </div>
   ${RR.card("Ranked portfolio", `<table class="bx--data-table"><thead><tr><th>#</th><th>Section</th><th>Evidence score</th><th>Breaches</th><th>TSR days</th><th>Work orders</th><th>Health</th><th>Decision</th><th>Cost</th></tr></thead><tbody>
     ${ranked.map((r, i) => `<tr class="${r.assetnum === selected ? "sel" : ""}" data-a="${RR.esc(r.assetnum)}" style="cursor:pointer"><td>${i + 1}</td><td><b>${RR.esc(r.assetnum)}</b><div class="small muted">${RR.esc(r.location || "")}</div></td><td><div class="rr-bar"><i style="width:${r.score}%"></i></div><span class="small">${r.score}</span></td><td>${r.breaches}</td><td>${r.tsr_days}</td><td>${r.wos}</td><td>${RR.num(r.health, 0)}</td><td>${dTag(dec[r.assetnum])}</td><td>${dec[r.assetnum] ? "£" + dec[r.assetnum].cost + "M" : "–"}</td></tr>`).join("")}</tbody></table>
     <div class="small muted" style="margin-top:.5rem">Evidence score = 40% breach events + 25% TSR days + 15% events + 15% work orders + 5% low asset health, each scaled to the highest section. It is derived here from Maximo counts. Criticality, climate scores and benefit/cost ratios are not held in Maximo, so none are shown.</div>`, "c8")}
   ${RR.card("Risk vs recurring work", scatter(ranked, selected), "c4")}
   ${sel ? RR.card(`Why ${RR.esc(sel.assetnum)} ranks #${ranked.indexOf(sel) + 1}`, `
      ${RR.check(sel.breaches >= 3, "Climate exposure", `${sel.breaches} breach events of ${sel.events} heat events`)}
      ${RR.check(sel.health != null && sel.health < 70 ? false : true, "Asset health", `${RR.num(sel.health, 1)} / 100`)}
      ${RR.check(sel.tsr_days > 10 ? false : true, "Restrictions", `${sel.tsr_days} days under TSR`)}
      ${RR.check(sel.wos > 6 ? false : true, "Recurring work", `${sel.wos} work orders: ${sel.em} emergency, ${sel.cm} corrective, ${sel.pm} planned`)}
      <div style="margin-top:.5rem"><a href="improve.html">Riley's pattern analysis →</a> · <a href="judge.html">Events</a> · <a href="geo.html?a=${encodeURIComponent(sel.assetnum)}">Where it is →</a></div>`, "c5") : ""}
   ${sel ? RR.card(`Investment decision · ${RR.esc(sel.assetnum)}`, `<div class="rr-form">
      <div class="rr-seg">${["Monitor", "Renew", "Adapt"].map(d => `<label><input type="radio" name="iv" value="${d}" ${(cur?.decision || "Adapt") === d ? "checked" : ""}><span>${d}</span></label>`).join("")}</div>
      ${RR.field("Cost (£M): your estimate, not stored elsewhere in Maximo", `<input class="bx--text-input" id="iv-cost" type="number" min="0" step="0.1" value="${cur?.cost ?? ""}" placeholder="0.9">`, "iv-cost")}
      ${RR.field("Rationale (audit record)", `<textarea class="bx--text-area" id="iv-why" rows="3">${RR.esc(cur?.rationale || `${sel.breaches} breach events and ${sel.tsr_days} TSR days on ${sel.assetnum}.`)}</textarea>`, "iv-why")}
      <div>${RR.btn("iv-go", cur ? "Replace decision" : "Record decision")}</div></div>
      ${cur ? `<div class="rr-note ok">Current: <b>${RR.esc(cur.decision)}</b> £${cur.cost}M by ${RR.esc(cur.by)} ${RR.fd(cur.at)} (${RR.esc(cur.ticketid)})</div>` : ""}`, "c7") : ""}
  </div>`;
  main.querySelectorAll("tr[data-a]").forEach(t => t.onclick = () => { selected = t.dataset.a; RR.refresh(); });
  RR.$("env").onchange = e => { env = +e.target.value || 0; RR.refresh(); };
  RR.$("iv-go")?.addEventListener("click", e => RR.act(e.target, () => RR.api("/api/invest", { assetnum: selected, decision: main.querySelector("input[name=iv]:checked").value, cost: RR.$("iv-cost").value, rationale: RR.$("iv-why").value }), r => `Decision ${r.ticketid} recorded in Maximo`));
}

function scatter(rows, sel) {
  const w = 300, h = 220, L = 34, B = 26, P = 26, mx = Math.max(1, ...rows.map(r => r.wos)), my = Math.max(1, ...rows.map(r => r.breaches));
  const X = v => L + v / mx * (w - L - P), Y = v => 18 + (1 - v / my) * (h - B - 24);
  return `<svg viewBox="0 0 ${w} ${h}" width="100%"><line x1="${L}" y1="${h - B}" x2="${w - 6}" y2="${h - B}" stroke="#8d8d8d"/><line x1="${L}" y1="8" x2="${L}" y2="${h - B}" stroke="#8d8d8d"/>
   ${rows.map(r => `<circle cx="${X(r.wos)}" cy="${Y(r.breaches)}" r="${r.assetnum === sel ? 7 : 5}" fill="${r.assetnum === sel ? "#da1e28" : "#0f62fe"}" opacity=".75"/>${r.assetnum === sel || r.breaches === my ? `<text x="${X(r.wos) + 8}" y="${Y(r.breaches) + 3}" font-size="10">${RR.esc(r.assetnum.slice(-4))}</text>` : ""}`).join("")}
   <text x="${w / 2}" y="${h - 6}" font-size="10" text-anchor="middle" fill="#525252">Work orders →</text><text x="10" y="${h / 2}" font-size="10" fill="#525252" transform="rotate(-90 10 ${h / 2})" text-anchor="middle">Breach events →</text></svg>`;
}
