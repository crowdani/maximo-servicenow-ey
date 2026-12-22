/* Resilient Railway apps: shared client helpers (no framework). Every number shown is read from Maximo via /api. */
const RR = (() => {
  const PAGES = [
    ["alerts", "Live alerts"], ["geo", "Geo map"], ["inbasket", "In-baskets"], ["detect", "1 Detect"], ["judge", "2 Judge"], ["plan", "3 Plan"], ["deliver", "4 Deliver"], ["reassess", "5 Reassess"],
    ["authorise", "6 Authorise"], ["closure", "7 Close"], ["improve", "8 Improve"], ["invest", "9 Invest"]];
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fd = s => s ? new Date(s).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
  const fdate = s => s ? new Date(s).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) : "–";
  const num = (v, d = 1) => v == null || v === "" || isNaN(v) ? "–" : Number(v).toFixed(d).replace(/\.0+$/, "");
  const q = new URLSearchParams(location.search);
  const state = { user: null, signed: null, me: null, people: [], render: null, main: null, cfg: null };

  const tag = (txt, kind = "gray") => `<span class="bx--tag bx--tag--${kind}">${esc(txt)}</span>`;
  const STATUS = { NEW: "blue", QUEUED: "purple", INPROG: "cyan", RESOLVED: "green", CLOSED: "gray", CAN: "gray", WAPPR: "gray", APPR: "blue",
    INPRG: "cyan", COMP: "green", CLOSE: "gray", DEFERRED: "magenta", ISSUED: "green" };
  const st = s => tag(s || "–", STATUS[s] || "gray");
  const urg = u => u === 1 ? tag("HIGH", "red") : u === 2 ? tag("MEDIUM", "magenta") : tag("LOW", "cool-gray");

  async function api(path, body, opts = {}) {
    const init = { headers: { "X-RR-User": state.user || state.signed || "CROW", "X-RR-Signed": state.signed || "" } };
    if (body !== undefined || opts.method) {
      init.method = opts.method || "POST";
      if (opts.raw) { init.body = body; init.headers["Content-Type"] = opts.type; }
      else { init.body = JSON.stringify(body || {}); init.headers["Content-Type"] = "application/json"; }
    }
    const r = await fetch(path, init);
    const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
    if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }

  function toast(kind, title, msg) {
    let box = document.querySelector(".rr-toasts");
    if (!box) { box = document.createElement("div"); box.className = "rr-toasts"; document.body.appendChild(box); }
    const el = document.createElement("div");
    el.className = `bx--toast-notification bx--toast-notification--${kind}`;
    el.setAttribute("role", "alert");
    el.innerHTML = `<div class="bx--toast-notification__details"><h3 class="bx--toast-notification__title">${esc(title)}</h3>` +
      (msg ? `<p class="bx--toast-notification__subtitle">${esc(msg)}</p>` : "") + `</div>`;
    box.appendChild(el);
    setTimeout(() => el.remove(), kind === "error" ? 12000 : 5000);
  }

  async function act(btn, fn, ok) {
    if (btn) btn.disabled = true;
    try {
      const r = await fn();
      toast("success", typeof ok === "function" ? ok(r) : ok || "Saved to Maximo");
      await refresh();
      return r;
    } catch (e) {
      toast("error", "Maximo did not accept that", e.message);
    } finally { if (btn && btn.isConnected) btn.disabled = false; }
  }

  async function refresh() {
    const y = scrollY;
    const tab = state.main.querySelector(".rr-tabs button.on")?.dataset.tab;
    await state.render(state.main);
    if (tab) setTab(tab);
    scrollTo(0, y);
  }

  function tabs(root) {
    root.querySelectorAll(".rr-tabs button").forEach(b => b.onclick = () => setTab(b.dataset.tab, root));
  }
  function setTab(name, root = state.main) {
    root.querySelectorAll(".rr-tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
    root.querySelectorAll(".rr-pane").forEach(p => p.classList.toggle("on", p.dataset.pane === name));
  }

  const first = id => ((state.people.find(p => p.id === id) || {}).name || id || "").split(" ")[0];
  const SECTION = { alerts: "Live alerts", geo: "Geo map", inbasket: "In-basket", detect: "1 Detect", judge: "2 Judge", plan: "3 Plan", deliver: "4 Deliver",
    reassess: "5 Reassess", authorise: "6 Authorise", closure: "7 Close", improve: "8 Improve", invest: "9 Invest" };
  const can = page => ["home", "alerts", "geo", "inbasket"].includes(page) || !!state.me?.apps.includes(page);
  const isAdmin = () => state.signed === "CROW";

  function signInScreen(people) {
    document.body.innerHTML = `<header class="rr-header"><a class="rr-brand" href="index.html">IBM <b>Maximo</b> · Resilient Railway</a></header>
      <main class="rr-main"><div class="rr-title"><div><h1>Who are you?</h1><div class="sub">Each person sees their own in-basket and the apps for their role. Names and job titles are read from Maximo.</div></div></div>
      <div class="rr-index">${people.map(p => `<a class="bx--tile" href="#" data-who="${esc(p.id)}"><div class="n">${esc(p.title || p.id)}</div><h3>${esc(p.name)}</h3><p>${esc(p.does)}</p></a>`).join("")}</div></main>`;
    document.querySelectorAll("[data-who]").forEach(a => a.onclick = e => { e.preventDefault(); localStorage.setItem("rr-signed", a.dataset.who); sessionStorage.removeItem("rr-as"); location.reload(); });
  }

  async function boot(cfg, render) {
    state.cfg = cfg;
    const first0 = await api("/api/me");
    state.people = first0.people;
    const link = q.get("u");                // bookmarkable sign-in: page.html?u=SPATEL
    if (link && state.people.some(p => p.id === link.toUpperCase())) { localStorage.setItem("rr-signed", link.toUpperCase()); sessionStorage.removeItem("rr-as"); q.delete("u"); history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "")); }
    const signed = localStorage.getItem("rr-signed");
    if (!signed || !state.people.some(p => p.id === signed)) return signInScreen(state.people);
    state.signed = signed;
    state.user = signed === "CROW" ? (sessionStorage.getItem("rr-as") || "CROW") : signed;
    const me = first0;
    const actor = state.people.find(p => p.id === state.user) || me.me;
    state.me = actor;                       // the persona the page is built for (the administrator can act as anyone)
    const sw = (id, label, val, opts) => `<label class="rr-actas"><span>${label}</span><select id="${id}">${opts.map(p => `<option value="${esc(p.id)}" ${p.id === val ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label>`;
    document.title = `${cfg.pill} · Resilient Railway`;
    const nav = [["home", "Home"], ...["alerts", "geo", "inbasket", ...actor.apps.filter(a => !["alerts", "geo", "inbasket"].includes(a))].map(p => [p, SECTION[p]])]
      .map(([p, l]) => `<a href="${p === "home" ? "index.html" : p + ".html"}${p === "home" ? "" : location.search}" class="${p === cfg.page ? "on" : ""}">${l}</a>`).join("");
    document.body.innerHTML = `<header class="rr-header"><a class="rr-brand" href="index.html">IBM <b>Maximo</b> · Resilient Railway</a>
      <nav class="rr-nav">${nav}</nav>
      <div style="margin-left:auto;display:flex;gap:1rem;align-items:center">${isAdmin() ? sw("rr-as", "Acting as", state.user, state.people) : ""}${sw("rr-signed", "Signed in", state.signed, state.people)}</div></header>
      <div class="rr-persona"><span class="bx--tag bx--tag--blue">${esc(cfg.pill)}</span><b>${esc(actor.name)}</b><span class="muted">${esc(actor.title || "")}</span>
      <span class="small muted">${esc(actor.does)}</span><span class="quote">“${esc(actor.quote)}”</span></div>
      <main class="rr-main" id="rr-main"><div class="rr-loading">Reading Maximo…</div></main>`;
    document.getElementById("rr-signed").onchange = e => { localStorage.setItem("rr-signed", e.target.value); sessionStorage.removeItem("rr-as"); location.reload(); };
    const as = document.getElementById("rr-as");
    if (as) as.onchange = e => { sessionStorage.setItem("rr-as", e.target.value); location.reload(); };
    state.main = document.getElementById("rr-main");
    state.render = async main => {
      if (!can(cfg.page)) return restricted(main, cfg.page);
      try { await render(main, me); }
      catch (e) { main.innerHTML = `<div class="rr-note bad"><b>Could not read Maximo.</b> ${esc(e.message)}</div>`; }
      await journeyBanner(main, cfg.page);
      await basketStrip(main, cfg.page);
    };
    await state.render(state.main);
  }

  function restricted(main, page) {
    const owners = state.people.filter(p => p.id !== "CROW" && p.apps.includes(page));
    main.innerHTML = `<div class="bx--tile" style="margin-top:1rem"><div class="rr-h">Not your step</div>
      <p><b>${esc(SECTION[page] || page)}</b> belongs to ${owners.map(o => esc(o.name) + " (" + esc(o.title || "") + ")").join(" and ") || "another role"}. You are signed in as ${esc(state.me.name)}.</p>
      <p style="margin-top:.75rem">${owners.map(o => `<button class="bx--btn bx--btn--primary bx--btn--sm" data-switch="${esc(o.id)}">Switch to ${esc(o.name)}</button>`).join(" ")}
      <a class="bx--btn bx--btn--secondary bx--btn--sm" href="index.html">Back to my home</a></p></div>`;
    main.querySelectorAll("[data-switch]").forEach(b => b.onclick = () => { localStorage.setItem("rr-signed", b.dataset.switch); sessionStorage.removeItem("rr-as"); location.reload(); });
  }

  // ---- follow-the-event banner: where the selected event is in the journey and who acts next --------------
  const NEXT = { Judge: ["judge", "AMORENO", "decides"], Plan: ["plan", "SPATEL", "plans the work"], Deliver: ["deliver", "JREYES", "delivers"],
    Reassess: ["reassess", "AMORENO", "reassesses"], Authorise: ["authorise", "MELLIS", "authorises"], Close: ["closure", "MELLIS", "runs the closure gate"],
    Done: ["improve", "RCHEN", "reviews the pattern"] };
  async function journeyBanner(main, page) {
    if (["improve", "invest", "alerts", "geo", "inbasket", "home"].includes(page)) return;
    try {
      const events = await api("/api/events"), key = evKey(events), ev = events.find(e => e.ticketid === key);
      if (!ev) return;
      const [target, wid, verb] = NEXT[ev.stage] || NEXT.Done, who = `${(state.people.find(p => p.id === wid) || {}).name || wid} ${verb}`;
      const here = target === page;
      const steps = ["Detect", "Judge", "Plan", "Deliver", "Reassess", "Authorise", "Close"];
      const at = ev.stage === "Done" ? 7 : steps.indexOf(ev.stage);
      const trail = steps.map((s, i) => `<span class="rr-step ${i < at ? "done" : i === at ? "now" : ""}">${s}</span>`).join("");
      const el = document.createElement("div");
      el.className = "rr-follow";
      el.innerHTML = `<div><b>${esc(ev.ticketid)}</b> on ${esc(ev.assetnum)}${ev.wonum ? " · " + esc(ev.wonum) + " " + esc(ev.wostatus) : ""}
        <div class="rr-steps">${trail}</div></div>
        <div>${here ? `You are at the right step: ${esc(who)}.` : `Next: ${esc(who)}`}
        ${here ? "" : `<a class="bx--btn bx--btn--primary bx--btn--sm" href="${target}.html?e=${encodeURIComponent(ev.ticketid)}">Go to ${esc(target[0].toUpperCase() + target.slice(1))} →</a>`}</div>`;
      main.prepend(el);
    } catch (e) { /* banner is optional */ }
  }

  // ---- in-basket: what is waiting for the user, computed from Maximo --------------------------------------
  function basketTable(items, showWho) {
    if (!items.length) return `<div class="rr-empty">Nothing is waiting. New work lands here when the step before it is recorded in Maximo.</div>`;
    return `<table class="bx--data-table"><thead><tr><th>Type</th><th>Record</th><th>Section</th><th>What</th><th>Status</th><th>Urgency</th>${showWho ? "<th>For</th>" : ""}<th>Why it is here</th><th></th></tr></thead><tbody>
      ${items.map(i => `<tr><td>${esc(i.kind)}</td><td><b>${esc(i.key)}</b></td><td>${esc(i.asset || "")}</td><td>${esc(i.title || "")}</td>
        <td>${i.status ? st(i.status) : ""}</td><td>${i.urgency ? urg(i.urgency) : ""}</td>${showWho ? `<td>${esc(PERSONS_SHORT[i.who] || i.who)}</td>` : ""}
        <td class="small">${esc(i.why)}${i.since ? `<div class="muted">${esc(fd(i.since))}</div>` : ""}</td>
        <td><a class="bx--btn bx--btn--primary bx--btn--sm" href="${i.page}.html${i.params ? "?" + i.params : ""}">${esc(i.action)} →</a></td></tr>`).join("")}</tbody></table>`;
  }
  const PERSONS_SHORT = new Proxy({}, { get: (_, id) => first(id) });
  async function basketStrip(main, page) {
    if (["alerts", "geo", "inbasket", "home"].includes(page)) return;
    try {
      const d = await api("/api/inbasket"), top = d.items.slice(0, 6);
      const el = document.createElement("details");
      el.className = "rr-strip";
      el.open = sessionStorage.getItem("rr-strip") !== "closed";
      el.innerHTML = `<summary><b>${esc(PERSONS_SHORT[d.user])}'s in-basket</b> <span class="bx--tag bx--tag--${d.items.length ? "blue" : "gray"}">${d.items.length}</span>
        <a href="inbasket.html" style="margin-left:1rem">All in-baskets</a> · <a href="alerts.html">Live alerts</a></summary>
        ${basketTable(top, d.user === "CROW")}${d.items.length > 6 ? `<div class="small muted">+ ${d.items.length - 6} more in the in-basket</div>` : ""}`;
      el.ontoggle = () => sessionStorage.setItem("rr-strip", el.open ? "open" : "closed");
      main.prepend(el);
    } catch (e) { /* strip is optional */ }
  }

  // ---- charts -------------------------------------------------------------------------------------------
  function chart({ series, limit, limitLabel, w = 640, h = 230, xfmt = x => x, yUnit = "", marker }) {
    const pts = series.flatMap(s => s.points).filter(p => p[1] != null);
    if (!pts.length) return `<div class="rr-empty">No readings in Maximo for this series yet.</div>`;
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]).concat(limit != null ? [limit] : []);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), pad = (Math.max(...ys) - Math.min(...ys) || 1) * 0.12;
    const y0 = Math.min(...ys) - pad, y1 = Math.max(...ys) + pad, L = 44, R = 12, T = 12, B = 26;
    const X = x => L + (x1 === x0 ? 0 : (x - x0) / (x1 - x0)) * (w - L - R), Y = y => T + (1 - (y - y0) / (y1 - y0)) * (h - T - B);
    let g = "";
    for (let i = 0; i <= 4; i++) { const v = y0 + (y1 - y0) * i / 4; g += `<line x1="${L}" x2="${w - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e0e0e0"/><text x="${L - 6}" y="${Y(v) + 3}" font-size="10" text-anchor="end" fill="#525252">${num(v, 1)}</text>`; }
    for (let i = 0; i <= 3; i++) { const v = x0 + (x1 - x0) * i / 3; g += `<text x="${X(v)}" y="${h - 8}" font-size="10" text-anchor="${i === 0 ? "start" : i === 3 ? "end" : "middle"}" fill="#525252">${esc(xfmt(v))}</text>`; }
    if (limit != null) g += `<line x1="${L}" x2="${w - R}" y1="${Y(limit)}" y2="${Y(limit)}" stroke="#da1e28" stroke-dasharray="5 4"/><text x="${L + 4}" y="${Y(limit) - 4}" font-size="10" fill="#da1e28">${esc(limitLabel || "limit " + limit + yUnit)}</text>`;
    for (const s of series) {
      const p = s.points.filter(p => p[1] != null);
      if (p.length) g += `<polyline fill="none" stroke="${s.color || "#0f62fe"}" stroke-width="${s.width || 2.5}" ${s.dash ? 'stroke-dasharray="4 3"' : ""} points="${p.map(a => X(a[0]) + "," + Y(a[1])).join(" ")}"/>`;
    }
    if (marker) g += `<circle cx="${X(marker.x)}" cy="${Y(marker.y)}" r="5" fill="#da1e28"/><text x="${Math.min(X(marker.x) + 8, w - 90)}" y="${Y(marker.y) - 8}" font-size="10" fill="#da1e28">${esc(marker.label)}</text>`;
    const lg = series.map((s, i) => `<span style="color:${s.color || "#0f62fe"}">━</span> ${esc(s.name)}`).join(" &nbsp; ");
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img">${g}</svg><div class="small muted">${lg}</div>`;
  }

  const csvRows = (files, prefix) => (files.find(f => f.name.startsWith(prefix)) || {}).rows || [];
  const fileText = (files, prefix) => (files.find(f => f.name.startsWith(prefix)) || {}).text || "";

  function fileLinks(kind, key, files) {
    return `<div class="rr-files">${files.map(f => `<a href="/api/doc/${kind}/${encodeURIComponent(key)}/${encodeURIComponent(f.id)}" target="_blank" title="${esc(f.description || "")}">${esc(f.name)}</a>`).join("")}</div>`;
  }
  function photos(key, files, filter = () => true) {
    const ph = files.filter(f => /\.(png|jpe?g)$/i.test(f.name) && filter(f));
    return ph.length ? `<div class="rr-photos">${ph.map(f => `<figure><a target="_blank" href="/api/doc/wo/${encodeURIComponent(key)}/${encodeURIComponent(f.id)}"><img loading="lazy" src="/api/doc/wo/${encodeURIComponent(key)}/${encodeURIComponent(f.id)}" alt=""></a><figcaption>${esc(f.name.replace(key + "-", ""))}</figcaption></figure>`).join("")}</div>` : `<div class="rr-empty">No photos attached to ${esc(key)}.</div>`;
  }

  // selected event helper: ?e=EVT-2041, else chooser decides
  const field = (label, html, id) => `<div><label class="bx--label" ${id ? `for="${id}"` : ""}>${label}</label>${html}</div>`;
  const btn = (id, label, kind = "primary", extra = "") => `<button class="bx--btn bx--btn--${kind} bx--btn--sm" id="${id}" ${extra}>${label}</button>`;
  const $ = (id, r = document) => r.getElementById ? r.getElementById(id) : r.querySelector("#" + id);
  const timeline = items => `<div class="rr-tl">${items.map(i => `<div class="it ${i.state || ""}"><b>${esc(i.title)}</b>${i.text ? `<div>${esc(i.text)}</div>` : ""}<div class="t">${esc(i.meta || "")}</div></div>`).join("")}</div>`;
  const check = (ok, label, detail) => `<div class="rr-chk ${ok === true ? "ok" : ok === false ? "bad" : "warn"}"><i>${ok === true ? "✓" : ok === false ? "✕" : "!"}</i><div>${label}${detail ? `<span class="d">${esc(detail)}</span>` : ""}</div></div>`;
  const kpi = (v, l, kind = "") => `<div class="rr-kpi ${kind}"><div class="v">${v}</div><div class="l">${l}</div></div>`;
  const card = (title, body, cls = "c12", right = "") => `<div class="bx--tile ${cls}"><div class="rr-h">${title}${right}</div>${body}</div>`;
  const eventSelect = (events, sel) => `<select class="bx--select-input" id="ev-pick" style="min-width:20rem">${events.map(e => `<option value="${esc(e.ticketid)}" ${e.ticketid === sel ? "selected" : ""}>${esc(e.ticketid)} · ${esc(e.assetnum)} · ${esc(e.stage)}</option>`).join("")}</select>`;
  const evKey = events => q.get("e") || (events.find(e => e.ticketid === "EVT-2041") || events[0] || {}).ticketid;
  const lastLog = (logs, tag) => (logs || []).find(w => w.tag === tag);

  const pickEvent = () => { const e = document.getElementById("ev-pick"); if (e) e.onchange = () => { q.set("e", e.value); history.replaceState(null, "", "?" + q); refresh(); }; };

  // limit strings written by the field app: "±1.0", ">=150", "≥150", "<=2"
  function inLimit(value, limit) {
    if (!limit) return null;
    const m = String(limit).match(/^\s*(±|\+\/-|≥|≤|>=|<=|<|>)?\s*(-?\d+(?:\.\d+)?)/);
    if (!m) return null;
    const n = parseFloat(m[2]), op = m[1];
    if (op === "±" || op === "+/-") return Math.abs(value) <= n;
    if (op === "≥" || op === ">=") return value >= n;
    if (op === "≤" || op === "<=") return value <= n;
    if (op === ">") return value > n;
    if (op === "<") return value < n;
    return Math.abs(value) <= n;
  }


  // forecast pack + telemetry facts derived from the event bundle (all read from Maximo attachments / meters)
  function facts(b) {
    const limit = b.asset?.limit ?? null;
    const rows = csvRows(b.files, "forecast-pack-01").map(r => [Number(r.hour), Number(r.rail_temp_forecast_c)]).filter(r => !isNaN(r[1]));
    const peak = rows.length ? rows.reduce((a, r) => r[1] > a[1] ? r : a) : null;
    const over = limit != null ? rows.find(r => r[1] > limit) : null;
    const lat = b.sensor?.meters?.LATMOVE, rt = b.sensor?.meters?.RAILTEMP;
    const pts = m => (m?.points || []).map(p => [new Date(p.t).getTime(), p.v]);
    const sources = ["forecast-pack", "telemetry", "geometry", "inspection", "possession"].filter(p => b.files.some(f => f.name.startsWith(p)));
    return { limit, rows, peak, over, lat, rt, latPts: pts(lat), rtPts: pts(rt), sources, pred: b.asset?.prediction };
  }

  // ---- track map (inline SVG, works offline): the asset's NWR centre line, neighbouring lines and ELR waymarks -------------
  async function trackMap(assetnum, { w = 720, h = 420, sensor = false } = {}) {
    let g;
    try { g = await api("/api/map/" + encodeURIComponent(assetnum)); } catch (e) { return ""; }     // no NWR geometry for this asset: show nothing
    const [x0, y0, x1, y1] = g.bbox, k = Math.cos(((y0 + y1) / 2) * Math.PI / 180);
    const sc = Math.min((w - 20) / ((x1 - x0) * k), (h - 20) / (y1 - y0));
    const ox = (w - (x1 - x0) * k * sc) / 2, oy = (h - (y1 - y0) * sc) / 2;
    const P = c => [(ox + (c[0] - x0) * k * sc).toFixed(1), (oy + (y1 - c[1]) * sc).toFixed(1)];
    const pl = (xy, attrs) => `<polyline fill="none" ${attrs} points="${xy.map(c => P(c).join(",")).join(" ")}"/>`;
    const near = g.near.map(n => pl(n.xy, 'stroke="#a8a8a8" stroke-width="1.3"')).join("");
    const focus = g.focus.map(xy => pl(xy, 'stroke="#0f62fe" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"')).join("");
    const way = g.waymarks.map(m => { const [x, y] = P(m.xy); return `<circle cx="${x}" cy="${y}" r="3" fill="#161616"/>` +
      (Math.abs(m.miles - Math.round(m.miles)) < 0.0881 ? `<text x="${+x + 6}" y="${+y - 5}" font-size="10" fill="#161616">${esc(g.elr)} ${num(m.miles, 2)}</text>` : ""); }).join("");
    const all = g.focus.flat(), mid = all[Math.floor(all.length / 2)], [mx, my] = P(mid);
    const sn = sensor ? `<circle cx="${mx}" cy="${my}" r="9" fill="#da1e28" stroke="#fff" stroke-width="2"/><text x="${+mx + 13}" y="${+my + 4}" font-size="11" font-weight="600" fill="#da1e28">Track sensor</text>` : "";
    const metres = 200, bar = metres / 111320 * sc;     // scale bar: 200 m
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Map of ${esc(g.asset)}" style="background:#f4f4f4;border:1px solid #e0e0e0">
      ${near}${focus}${way}${sn}
      <g transform="translate(14,${h - 22})"><line x1="0" x2="${bar}" y1="0" y2="0" stroke="#161616" stroke-width="2"/><text x="0" y="-5" font-size="10" fill="#161616">200 m</text></g>
      <g transform="translate(${w - 24},28)"><path d="M0,-14 L6,6 L0,2 L-6,6 Z" fill="#161616"/><text x="0" y="20" font-size="10" text-anchor="middle" fill="#161616">N</text></g></svg>
      <div class="small muted"><span style="color:#0f62fe">━</span> ${esc(g.asset)} · ELR ${esc(g.elr)} track ${esc(g.track)} &nbsp; <span style="color:#a8a8a8">━</span> neighbouring lines &nbsp; ● ${esc(g.elr)} waymarks (miles)${sensor ? " &nbsp; <span style='color:#da1e28'>●</span> sensor (indicative position)" : ""}</div>
      <div class="small muted">${esc(g.copyright)}. NWR Geospatial Track Centre Line 20261123: information only, not for safety-critical decisions.</div>`;
  }

  const mapCard = async (assetnum, o = {}) => { const m = await trackMap(assetnum, { sensor: true, ...o }); return m ? card("Map: asset and track waypoints", m, "c12", `<a class="bx--btn bx--btn--ghost bx--btn--sm" style="margin-left:auto" href="geo.html?a=${encodeURIComponent(assetnum)}">Open in Geo →</a>`) : ""; };
  return { trackMap, mapCard, basketTable, first, can, isAdmin, facts, esc, fd, fdate, num, q, tag, st, urg, api, toast, act, refresh, tabs, setTab, boot, chart, csvRows, fileText, fileLinks, photos,
           field, btn, $, timeline, check, kpi, card, eventSelect, pickEvent, evKey, lastLog, inLimit, state };
})();
