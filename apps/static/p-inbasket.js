let ibTimer = null;
async function page(main) {
  const me = RR.state.user;
  const d = await RR.api("/api/inbasket"), people = RR.state.people, who = id => (people.find(p => p.id === id) || {}).name || id;
  clearInterval(ibTimer);                  // items arrive as other roles finish their step: re-read Maximo every 10 s
  ibTimer = setInterval(() => { if (!document.hidden) RR.refresh(); }, 10000);
  main.innerHTML = `
  <div class="rr-title"><div><h1>In-basket: ${RR.esc(who(me))}</h1><div class="sub">${RR.esc(d.rule)}</div>
    <div class="sub"><span class="rr-live"></span> Live from Maximo · updated ${new Date().toLocaleTimeString("en-GB")} · an item appears here when the step before it is recorded</div></div></div>
  <div class="rr-grid"><div class="c12">${RR.card(`${d.items.length} item(s) waiting`, RR.basketTable(d.items, me === "CROW"), "c12")}</div></div>`;
}
