// Generates BPMN 2.0 XML (with diagram interchange), a standalone SVG and an HTML viewer
// from a single process model so the three outputs always agree.
import { writeFileSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
const OUT = dirname(fileURLToPath(import.meta.url));

/* ---------- geometry constants ---------- */
const PITCH = 160, TW = 130, TH = 76, GWS = 50, EV = 36;
const POOL_X = 30, POOL_Y = 44, LANE_X = 60;
const SP_W = 1140, SP_H = 250;

/* ---------- lanes ---------- */
const LANES = [
  { id: 'Lane_Maximo',  name: 'Maximo – asset & work system of record', rows: 2, h: 220, tint: '#eef4ff' },
  { id: 'Lane_SN',      name: 'ServiceNow – orchestrator',              rows: 1, h: 140, tint: '#eaf5f1' },
  { id: 'Lane_Alex',    name: 'Alex – Track Maintenance Engineer',      rows: 2, h: 220, tint: '#ffffff' },
  { id: 'Lane_Sam',     name: 'Sam – Section Planner',                  rows: 2, h: 220, tint: '#fafbfc' },
  { id: 'Lane_Jordan',  name: 'Jordan – Maintenance Team Leader',       rows: 0, h: 360, tint: '#ffffff' },
  { id: 'Lane_Morgan',  name: 'Morgan – Route Operations Controller',   rows: 2, h: 220, tint: '#fafbfc' },
  { id: 'Lane_Riley',   name: 'Riley – Asset Strategy Manager',         rows: 1, h: 140, tint: '#ffffff' },
  { id: 'Lane_Taylor',  name: 'Taylor – Route Asset Director',          rows: 1, h: 140, tint: '#fafbfc' },
];
const SHORT = {"Lane_Maximo": ["Maximo", "Asset & work system of record"], "Lane_SN": ["ServiceNow", "Orchestrator"], "Lane_Alex": ["Alex", "Track Maintenance Engineer"], "Lane_Sam": ["Sam", "Section Planner"], "Lane_Jordan": ["Jordan", "Maint. Team Leader · ServiceNow"], "Lane_Morgan": ["Morgan", "Route Operations Controller"], "Lane_Riley": ["Riley", "Asset Strategy Manager"], "Lane_Taylor": ["Taylor", "Route Asset Director"]};
let yy = POOL_Y;
for (const l of LANES) { l.y = yy; yy += l.h; }
const POOL_H = yy - POOL_Y;
const laneOf = id => LANES.find(l => l.id === id);
const rowY = (laneId, row) => {
  const l = laneOf(laneId);
  return l.rows === 2 ? l.y + (row ? 170 : 80) : l.y + 70;
};

/* ---------- columns (columns 21-29 are consumed by the Field-execution sub-process) ---------- */
const xc20 = LANE_X + 100 + 20 * PITCH;
const SP_X = xc20 + 70;
const SP_END = SP_X + SP_W;
const xc = c => c <= 20 ? LANE_X + 100 + c * PITCH : SP_END + 120 + (c - 30) * PITCH;
const MAXCOL = 52;
const DIAG_W = xc(MAXCOL) + 110;
const POOL_W = DIAG_W - POOL_X;

/* ---------- nodes ---------- */
// [id, type, name, lane, col, row, extra]
const N = [];
const n = (id, type, name, lane, col, row = 0, extra = {}) => N.push({ id, type, name, lane, col, row, ...extra });

n('Start_Forecast', 'start',   'Heat forecast & telemetry received', 'Lane_Maximo', 0);
n('Task_Correlate', 'service', 'Correlate forecast, telemetry, condition, work & access', 'Lane_Maximo', 1);
n('Task_Score',     'rule',    'Score risk & apply escalation rules', 'Lane_Maximo', 2);
n('GW_Meaningful',  'xor',     'Meaningful, contextualised risk?', 'Lane_Maximo', 3);
n('End_NoAlert',    'end',     'Signal logged – no alert', 'Lane_Maximo', 3, 1);
n('Task_Alert',     'service', 'Assemble evidence pack & raise asset alert', 'Lane_Maximo', 4);

n('Task_OpenEvent', 'service', 'Receive alert, open event & route to Alex', 'Lane_SN', 5);

n('Task_Validate',  'user',    'Validate data & confidence', 'Lane_Alex', 6);
n('Task_Local',     'user',    'Apply local knowledge', 'Lane_Alex', 7);
n('GW_Decision',    'xor',     'Engineering decision', 'Lane_Alex', 8);
n('Task_Hold',      'service', 'Record rationale; downgrade, hold or monitor', 'Lane_SN', 9);
n('End_Held',       'end',     'Event held / monitored', 'Lane_SN', 10);
n('Task_ReqInspect','user',    'Request inspection', 'Lane_Alex', 9);
n('Task_ReqInterv', 'user',    'Request intervention', 'Lane_Alex', 10);
n('Task_ReqTSR',    'user',    'Request temporary operating control (TSR)', 'Lane_Alex', 11);
n('Task_RecDecision','service','Record decision & rationale; route to Sam', 'Lane_SN', 12);
n('Task_RaiseReqs', 'service', 'Raise inspection & intervention requests on asset', 'Lane_Maximo', 13);

n('Task_Review',    'user',    'Review engineering requirement & deadline', 'Lane_Sam', 14);
n('Task_Compare',   'user',    'Compare access, crews, materials, working time & service impact', 'Lane_Sam', 15);
n('GW_Viable',      'xor',     'Existing line block meets deadline?', 'Lane_Sam', 16);
n('Task_SelectBlock','user',   'Select existing line block', 'Lane_Sam', 17);
n('Task_NewPoss',   'user',    'Request new possession / alternative', 'Lane_Sam', 17, 1);
n('GW_PlanMerge',   'xor',     '', 'Lane_Sam', 18);
n('Task_CreateWO',  'service', 'Create work order: labour, materials & schedule', 'Lane_Maximo', 19);
n('Task_Release',   'service', 'Release one task to field; track status & exceptions', 'Lane_SN', 20);

n('Task_MaterialsEvidence', 'service', 'Receive synced evidence, defects & materials; update work order', 'Lane_Maximo', 30);
n('Task_RouteReassess', 'service', 'Route residual-risk reassessment to Alex', 'Lane_SN', 31);
n('Task_CompareField', 'user',  'Compare field evidence with live telemetry & latest forecast', 'Lane_Alex', 32);
n('Task_Reassess',  'user',    'Reassess residual risk', 'Lane_Alex', 33);
n('GW_Controlled',  'xor',     'Risk controlled?', 'Lane_Alex', 34);
n('Task_ReqRemoveTSR','user',  'Request removal of TSR', 'Lane_Alex', 35);
n('Task_Extend',    'user',    'Recommend extend / change operating control', 'Lane_Alex', 35, 1);
n('GW_RecMerge',    'xor',     '', 'Lane_Alex', 36);
n('Task_Package',   'service', 'Package evidence & recommendation; request approval', 'Lane_SN', 37);
n('Task_MorganReview','user',  'Review reason, work, measurements & recommendation', 'Lane_Morgan', 38);
n('GW_Authority',   'xor',     'Operational decision', 'Lane_Morgan', 39);
n('End_Rejected',   'end',     'Change rejected – control remains', 'Lane_Morgan', 39, 1);
n('Task_Authorise', 'user',    'Authorise operating change', 'Lane_Morgan', 40);
n('Task_RecordApproval','service','Record approval, update restriction & notify', 'Lane_SN', 41);

n('Task_VerifyClosure','rule', 'Verify work, evidence, review & approval', 'Lane_Maximo', 42);
n('GW_Complete',    'xor',     'All complete?', 'Lane_Maximo', 43);
n('Task_Block',     'service', 'Block closure; notify owner of missing item', 'Lane_Maximo', 43, 1);
n('Task_Close',     'service', 'Close work order; update asset & work history once', 'Lane_Maximo', 44);
n('Task_Lineage',   'service', 'Publish navigable lineage timeline', 'Lane_Maximo', 45);
n('GW_Learn',       'and',     '', 'Lane_Maximo', 46);

n('Task_Aggregate', 'user',    'Aggregate exposure, defects, restrictions & response time', 'Lane_Riley', 47);
n('Task_Analyse',   'user',    'Analyse repeat defects & root causes', 'Lane_Riley', 48);
n('Task_Propose',   'user',    'Propose governed changes: thresholds, inspections, PM, job plans', 'Lane_Riley', 49);
n('GW_Governance',  'xor',     'Governance approves?', 'Lane_Riley', 50);
n('Task_UpdateRegime','user',  'Update maintenance regime & job plans', 'Lane_Riley', 51);
n('End_Regime',     'end',     'Maintenance regime improved', 'Lane_Riley', 52);

n('Task_Portfolio', 'user',    'Compare climate risk, asset health, criticality, cost & deliverability', 'Lane_Taylor', 47);
n('Task_Rank',      'user',    'Rank portfolio; open evidence behind each ranking', 'Lane_Taylor', 48);
n('Task_Choose',    'user',    'Choose monitor, renew or adapt; prioritise capital', 'Lane_Taylor', 49);
n('Task_Publish',   'user',    'Record rationale & publish investment programme', 'Lane_Taylor', 50);
n('End_Invest',     'end',     'Resilience investment published', 'Lane_Taylor', 51);

/* ---------- sub-process: field execution (Jordan) ---------- */
const jl = laneOf('Lane_Jordan');
const SP = { id: 'Sub_Field', name: 'Field execution – ServiceNow Mobile task', lane: 'Lane_Jordan',
  x: SP_X, y: jl.y + 20, w: SP_W, h: SP_H };
SP.connY = SP.y + 95;
const SUB = [];
const sn = (id, type, name, ox, row, extra = {}) => SUB.push({ id, type, name, ox, row, ...extra });
sn('Start_Pack',  'start',  'Task pack received', 40, 0);
sn('Task_Pack',   'user',   'Review asset, steps, access, safety controls & conditions', 150, 0);
sn('Task_Before', 'user',   'Capture before evidence', 300, 0);
sn('GW_Site',     'xor',    'Site conditions match plan?', 420, 0);
sn('Task_Carry',  'user',   'Carry out intervention', 540, 0);
sn('Task_Defects','user',   'Record defects & materials', 690, 0);
sn('Task_After',  'user',   'Capture after evidence', 840, 0);
sn('Task_Complete','user',  'Complete work order & sign off', 990, 0);
sn('End_Done',    'end',    'Work complete', 1100, 0);
sn('Task_Stop',   'user',   'Pause / stop work & raise exception', 540, 1);
sn('End_Exception','errorEnd','Exception raised', 690, 1);
for (const s of SUB) { s.cx = SP.x + s.ox; s.cy = SP.y + (s.row ? 190 : 95); s.sub = true; }
const BE = { id: 'Boundary_Exception', type: 'boundary', name: '', lane: 'Lane_Jordan',
  cx: SP.x + 690, cy: SP.y + SP.h };

for (const nd of N) { nd.cx = xc(nd.col); nd.cy = rowY(nd.lane, nd.row); }
const ALL = [...N, ...SUB, BE];
const byId = Object.fromEntries(ALL.map(x => [x.id, x]));

const isTask = t => ['user', 'service', 'rule'].includes(t);
const isGw = t => t === 'xor' || t === 'and';
const dims = nd => isTask(nd.type) ? [TW, TH] : isGw(nd.type) ? [GWS, GWS] : [EV, EV];
for (const nd of ALL) [nd.w, nd.h] = dims(nd);

// the sub-process as a flow node (for DI/refs)
const SPN = { ...SP, type: 'subprocess', cx: SP.x + SP.w / 2, cy: SP.y + SP.h / 2, w: SP.w, h: SP.h };
byId['Sub_Field'] = SPN;

/* ---------- edges ---------- */
const EDGES = [];
const R = nd => ({ x: nd.cx + nd.w / 2, y: nd.cy });
const L = nd => ({ x: nd.cx - nd.w / 2, y: nd.cy });
const T = nd => ({ x: nd.cx, y: nd.cy - nd.h / 2 });
const B = nd => ({ x: nd.cx, y: nd.cy + nd.h / 2 });
function e(id, from, to, mode, name = '', opt = {}) {
  const s = byId[from], t = byId[to];
  let pts;
  if (mode === 'H') {
    const a = R(s), b = L(t);
    if (a.y === b.y) pts = [a, b];
    else { const mx = (a.x + b.x) / 2; pts = [a, { x: mx, y: a.y }, { x: mx, y: b.y }, b]; }
  } else if (mode === 'RV') {
    const a = R(s); pts = [a, { x: t.cx, y: a.y }, t.cy > s.cy ? T(t) : B(t)];
  } else if (mode === 'VH') {
    const a = t.cy > s.cy ? B(s) : T(s); pts = [a, { x: a.x, y: t.cy }, L(t)];
  } else if (mode === 'V') {
    pts = [t.cy > s.cy ? B(s) : T(s), t.cy > s.cy ? T(t) : B(t)];
  } else pts = opt.pts(s, t);
  EDGES.push({ id, from, to, name, pts, labelSeg: opt.labelSeg ?? 0, sub: !!(s.sub), inSub: !!s.sub });
}
const CH = jl.y + 335; // routing channel in Jordan's lane

e('F01', 'Start_Forecast', 'Task_Correlate', 'H');
e('F02', 'Task_Correlate', 'Task_Score', 'H');
e('F03', 'Task_Score', 'GW_Meaningful', 'H');
e('F04', 'GW_Meaningful', 'End_NoAlert', 'V', 'No');
e('F05', 'GW_Meaningful', 'Task_Alert', 'H', 'Yes');
e('F06', 'Task_Alert', 'Task_OpenEvent', 'RV');
e('F07', 'Task_OpenEvent', 'Task_Validate', 'RV');
e('F08', 'Task_Validate', 'Task_Local', 'H');
e('F09', 'Task_Local', 'GW_Decision', 'H');
e('F10', 'GW_Decision', 'Task_Hold', 'VH', 'Hold / downgrade / monitor');
e('F11', 'Task_Hold', 'End_Held', 'H');
e('F12', 'GW_Decision', 'Task_ReqInspect', 'H', 'Escalate');
e('F13', 'Task_ReqInspect', 'Task_ReqInterv', 'H');
e('F14', 'Task_ReqInterv', 'Task_ReqTSR', 'H');
e('F15', 'Task_ReqTSR', 'Task_RecDecision', 'RV');
e('F16', 'Task_RecDecision', 'Task_RaiseReqs', 'RV');
e('F17', 'Task_RaiseReqs', 'Task_Review', 'RV');
e('F18', 'Task_Review', 'Task_Compare', 'H');
e('F19', 'Task_Compare', 'GW_Viable', 'H');
e('F20', 'GW_Viable', 'Task_SelectBlock', 'H', 'Yes');
e('F21', 'GW_Viable', 'Task_NewPoss', 'VH', 'No');
e('F22', 'Task_SelectBlock', 'GW_PlanMerge', 'H');
e('F23', 'Task_NewPoss', 'GW_PlanMerge', 'RV');
e('F24', 'GW_PlanMerge', 'Task_CreateWO', 'RV');
e('F25', 'Task_CreateWO', 'Task_Release', 'RV');
e('F26', 'Task_Release', 'Sub_Field', 'custom', '', { pts: (s) => [B(s), { x: s.cx, y: SP.connY }, { x: SP.x, y: SP.connY }] });
e('F27', 'Sub_Field', 'Task_MaterialsEvidence', 'custom', '', { pts: (s, t) => [{ x: SP.x + SP.w, y: SP.connY }, { x: t.cx, y: SP.connY }, B(t)] });
e('F28', 'Boundary_Exception', 'Task_Compare', 'custom', 'Conditions differ – stop, notify Alex & Sam, re-plan',
  { labelSeg: 1, pts: (s, t) => [B(s), { x: s.cx, y: CH }, { x: t.cx, y: CH }, B(t)] });
e('F29', 'Task_MaterialsEvidence', 'Task_RouteReassess', 'RV');
e('F30', 'Task_RouteReassess', 'Task_CompareField', 'RV');
e('F31', 'Task_CompareField', 'Task_Reassess', 'H');
e('F32', 'Task_Reassess', 'GW_Controlled', 'H');
e('F33', 'GW_Controlled', 'Task_ReqRemoveTSR', 'H', 'Yes');
e('F34', 'GW_Controlled', 'Task_Extend', 'VH', 'No');
e('F35', 'Task_ReqRemoveTSR', 'GW_RecMerge', 'H');
e('F36', 'Task_Extend', 'GW_RecMerge', 'RV');
e('F37', 'GW_RecMerge', 'Task_Package', 'RV');
e('F38', 'Task_Package', 'Task_MorganReview', 'RV');
e('F39', 'Task_MorganReview', 'GW_Authority', 'H');
e('F40', 'GW_Authority', 'Task_Authorise', 'H', 'Approve');
e('F41', 'GW_Authority', 'End_Rejected', 'V', 'Reject');
e('F42', 'GW_Authority', 'Task_CompareField', 'custom', 'Return for further evidence',
  { labelSeg: 1, pts: (s, t) => [T(s), { x: s.cx, y: CH }, { x: t.cx, y: CH }, B(t)] });
e('F43', 'Task_Authorise', 'Task_RecordApproval', 'RV');
e('F44', 'Task_RecordApproval', 'Task_VerifyClosure', 'RV');
e('F45', 'Task_VerifyClosure', 'GW_Complete', 'H');
e('F46', 'GW_Complete', 'Task_Close', 'H', 'Yes');
e('F47', 'GW_Complete', 'Task_Block', 'V', 'No');
e('F48', 'Task_Block', 'Task_VerifyClosure', 'custom', 'Re-verify',
  { pts: (s, t) => [L(s), { x: t.cx, y: s.cy }, B(t)] });
e('F49', 'Task_Close', 'Task_Lineage', 'H');
e('F50', 'Task_Lineage', 'GW_Learn', 'H');
e('F51', 'GW_Learn', 'Task_Aggregate', 'VH');
e('F52', 'GW_Learn', 'Task_Portfolio', 'VH');
e('F53', 'Task_Aggregate', 'Task_Analyse', 'H');
e('F54', 'Task_Analyse', 'Task_Propose', 'H');
e('F55', 'Task_Propose', 'GW_Governance', 'H');
e('F56', 'GW_Governance', 'Task_UpdateRegime', 'H', 'Yes');
e('F57', 'GW_Governance', 'Task_Propose', 'custom', 'No – revise proposal',
  { labelSeg: 1, pts: (s, t) => [B(s), { x: s.cx, y: laneOf('Lane_Riley').y + 128 }, { x: t.cx, y: laneOf('Lane_Riley').y + 128 }, B(t)] });
e('F58', 'Task_UpdateRegime', 'End_Regime', 'H');
e('F59', 'Task_Portfolio', 'Task_Rank', 'H');
e('F60', 'Task_Rank', 'Task_Choose', 'H');
e('F61', 'Task_Choose', 'Task_Publish', 'H');
e('F62', 'Task_Publish', 'End_Invest', 'H');
// inner flows
e('S01', 'Start_Pack', 'Task_Pack', 'H');
e('S02', 'Task_Pack', 'Task_Before', 'H');
e('S03', 'Task_Before', 'GW_Site', 'H');
e('S04', 'GW_Site', 'Task_Carry', 'H', 'Yes');
e('S05', 'Task_Carry', 'Task_Defects', 'H');
e('S06', 'Task_Defects', 'Task_After', 'H');
e('S07', 'Task_After', 'Task_Complete', 'H');
e('S08', 'Task_Complete', 'End_Done', 'H');
e('S09', 'GW_Site', 'Task_Stop', 'VH', 'No');
e('S10', 'Task_Stop', 'End_Exception', 'H');


/* ---------- helpers ---------- */
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
function wrap(text, max) {
  const words = text.split(' '), lines = []; let cur = '';
  for (const w of words) {
    if ((cur + ' ' + w).trim().length > max && cur) { lines.push(cur); cur = w; } else cur = (cur + ' ' + w).trim();
  }
  if (cur) lines.push(cur); return lines;
}
const incoming = id => EDGES.filter(x => x.to === id).map(x => x.id);
const outgoing = id => EDGES.filter(x => x.from === id).map(x => x.id);

/* ---------- BPMN XML ---------- */
function xmlNode(nd, ind) {
  const p = ' '.repeat(ind);
  const nm = nd.name ? ` name="${esc(nd.name)}"` : '';
  const io = [...incoming(nd.id).map(i => `${p}  <bpmn:incoming>${i}</bpmn:incoming>`), ...outgoing(nd.id).map(o => `${p}  <bpmn:outgoing>${o}</bpmn:outgoing>`)].join('\n');
  const tag = { user: 'userTask', service: 'serviceTask', rule: 'businessRuleTask', xor: 'exclusiveGateway', and: 'parallelGateway', start: 'startEvent', end: 'endEvent', errorEnd: 'endEvent' }[nd.type];
  let inner = io;
  if (nd.id === 'Start_Forecast') inner += `\n${p}  <bpmn:messageEventDefinition id="MED_Forecast" messageRef="Message_Forecast" />`;
  if (nd.type === 'errorEnd') inner += `\n${p}  <bpmn:errorEventDefinition id="EED_Site" errorRef="Error_Site" />`;
  const extra = nd.type === 'xor' && outgoing(nd.id).length > 1 ? '' : '';
  return `${p}<bpmn:${tag} id="${nd.id}"${nm}>\n${inner}\n${p}</bpmn:${tag}>`;
}
function xmlFlow(ed, ind) {
  const p = ' '.repeat(ind);
  const nm = ed.name ? ` name="${esc(ed.name)}"` : '';
  return `${p}<bpmn:sequenceFlow id="${ed.id}"${nm} sourceRef="${ed.from}" targetRef="${ed.to}" />`;
}
const topNodes = N;
let proc = '';
proc += `    <bpmn:laneSet id="LaneSet_1">\n`;
for (const l of LANES) {
  const refs = N.filter(x => x.lane === l.id).map(x => x.id);
  if (l.id === 'Lane_Jordan') refs.push('Sub_Field', 'Boundary_Exception');
  proc += `      <bpmn:lane id="${l.id}" name="${esc(l.name)}">\n${refs.map(r => `        <bpmn:flowNodeRef>${r}</bpmn:flowNodeRef>`).join('\n')}\n      </bpmn:lane>\n`;
}
proc += `    </bpmn:laneSet>\n`;
for (const nd of topNodes) proc += xmlNode(nd, 4) + '\n';
// sub-process
proc += `    <bpmn:subProcess id="Sub_Field" name="${esc(SP.name)}">\n`;
proc += incoming('Sub_Field').map(i => `      <bpmn:incoming>${i}</bpmn:incoming>`).join('\n') + '\n';
proc += outgoing('Sub_Field').map(i => `      <bpmn:outgoing>${i}</bpmn:outgoing>`).join('\n') + '\n';
for (const s of SUB) proc += xmlNode(s, 6) + '\n';
for (const ed of EDGES.filter(x => x.inSub)) proc += xmlFlow(ed, 6) + '\n';
proc += `    </bpmn:subProcess>\n`;
proc += `    <bpmn:boundaryEvent id="Boundary_Exception" name="Site conditions differ" attachedToRef="Sub_Field">\n      <bpmn:outgoing>F28</bpmn:outgoing>\n      <bpmn:errorEventDefinition id="EED_Boundary" errorRef="Error_Site" />\n    </bpmn:boundaryEvent>\n`;
// top-level flows
for (const ed of EDGES.filter(x => !x.inSub)) {
  if (ed.id === 'F28') { proc += xmlFlow(ed, 4) + '\n'; continue; }
  proc += xmlFlow(ed, 4) + '\n';
}
// fix flows that must not appear inside sub-process but whose source is boundary/sub: they are top level (inSub false) – ok.

let di = '';
const bounds = (nd) => `<dc:Bounds x="${Math.round(nd.cx - nd.w / 2)}" y="${Math.round(nd.cy - nd.h / 2)}" width="${nd.w}" height="${nd.h}" />`;
di += `      <bpmndi:BPMNShape id="Participant_1_di" bpmnElement="Participant_1" isHorizontal="true">\n        <dc:Bounds x="${POOL_X}" y="${POOL_Y}" width="${POOL_W}" height="${POOL_H}" />\n      </bpmndi:BPMNShape>\n`;
for (const l of LANES) di += `      <bpmndi:BPMNShape id="${l.id}_di" bpmnElement="${l.id}" isHorizontal="true">\n        <dc:Bounds x="${LANE_X}" y="${l.y}" width="${DIAG_W - LANE_X}" height="${l.h}" />\n      </bpmndi:BPMNShape>\n`;
for (const nd of ALL) {
  if (nd.id === 'Boundary_Exception') {
    di += `      <bpmndi:BPMNShape id="${nd.id}_di" bpmnElement="${nd.id}">\n        ${bounds(nd)}\n      </bpmndi:BPMNShape>\n`; continue;
  }
  const lbl = (nd.type === 'start' || nd.type === 'end' || nd.type === 'errorEnd') && nd.name
    ? `\n        <bpmndi:BPMNLabel><dc:Bounds x="${Math.round(nd.cx - 55)}" y="${Math.round(nd.cy + 21)}" width="110" height="40" /></bpmndi:BPMNLabel>`
    : isGw(nd.type) && nd.name
      ? `\n        <bpmndi:BPMNLabel><dc:Bounds x="${Math.round(nd.cx - 123)}" y="${Math.round(nd.cy - 70)}" width="115" height="40" /></bpmndi:BPMNLabel>` : '';
  di += `      <bpmndi:BPMNShape id="${nd.id}_di" bpmnElement="${nd.id}"${nd.type === 'xor' ? ' isMarkerVisible="true"' : ''}>\n        ${bounds(nd)}${lbl}\n      </bpmndi:BPMNShape>\n`;
}
di += `      <bpmndi:BPMNShape id="Sub_Field_di" bpmnElement="Sub_Field" isExpanded="true">\n        <dc:Bounds x="${SP.x}" y="${SP.y}" width="${SP.w}" height="${SP.h}" />\n      </bpmndi:BPMNShape>\n`;
function labelPos(ed) {
  const i = Math.min(ed.labelSeg, ed.pts.length - 2);
  const a = ed.pts[i], b = ed.pts[i + 1];
  if (a.y === b.y) return { x: (a.x + b.x) / 2, y: a.y - 8, anchor: 'middle', horiz: true, a, b };
  return { x: a.x + 6, y: (a.y + b.y) / 2, anchor: 'start', horiz: false, a, b };
}
for (const ed of EDGES) {
  const lp = ed.name ? labelPos(ed) : null;
  const lb = lp ? `\n        <bpmndi:BPMNLabel><dc:Bounds x="${Math.round(lp.anchor === 'middle' ? lp.x - 50 : lp.x)}" y="${Math.round(lp.y - 14)}" width="100" height="28" /></bpmndi:BPMNLabel>` : '';
  di += `      <bpmndi:BPMNEdge id="${ed.id}_di" bpmnElement="${ed.id}">\n${ed.pts.map(p => `        <di:waypoint x="${Math.round(p.x)}" y="${Math.round(p.y)}" />`).join('\n')}${lb}\n      </bpmndi:BPMNEdge>\n`;
}
const xml = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_1" targetNamespace="http://example.com/climate-stressed-infrastructure" exporter="IBM Bob" exporterVersion="1.0">
  <bpmn:message id="Message_Forecast" name="Heat forecast &amp; telemetry" />
  <bpmn:error id="Error_Site" name="Site conditions differ from plan" errorCode="SITE_CONDITIONS_DIFFER" />
  <bpmn:collaboration id="Collaboration_1">
    <bpmn:participant id="Participant_1" name="Climate-stressed infrastructure – predict, decide, coordinate, execute, learn" processRef="Process_1" />
  </bpmn:collaboration>
  <bpmn:process id="Process_1" name="Heat-risk event to resilient regime" isExecutable="false">
${proc}  </bpmn:process>
  <bpmndi:BPMNDiagram id="BPMNDiagram_1">
    <bpmndi:BPMNPlane id="BPMNPlane_1" bpmnElement="Collaboration_1">
${di}    </bpmndi:BPMNPlane>
  </bpmndi:BPMNDiagram>
</bpmn:definitions>
`;
writeFileSync(join(OUT, 'resilient-railway.bpmn'), xml);

/* ---------- SVG ---------- */
const PH = [
  ['1 DETECT', LANE_X, xc(5) + 85, '#6929c4'],
  ['2 JUDGE', xc(5) + 85, xc(13) + 85, '#0f62fe'],
  ['3 PLAN', xc(13) + 85, SP_X - 10, '#007d79'],
  ['4 DELIVER', SP_X - 10, xc(30) - 80, '#198038'],
  ['5 REASSESS & AUTHORISE', xc(30) - 80, xc(42) - 85, '#b28600'],
  ['6 CLOSE & LEARN', xc(42) - 85, DIAG_W, '#da1e28'],
];
const SVG_H = POOL_Y + POOL_H + 20;
let s = '';
s += `<svg xmlns="http://www.w3.org/2000/svg" width="${DIAG_W + 20}" height="${SVG_H}" viewBox="0 0 ${DIAG_W + 20} ${SVG_H}" font-family="-apple-system,'Segoe UI',system-ui,sans-serif">\n`;
s += `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#1b1f24"/></marker>
<style>.t{font-size:11.5px;fill:#1b1f24}.g{font-size:11px;fill:#1b1f24;font-weight:600}.ev{font-size:11px;fill:#1b1f24}.el{font-size:10.5px;fill:#57606a;paint-order:stroke;stroke:#fff;stroke-width:3px;font-weight:600}.ln{font-size:13px;font-weight:700;fill:#1b1f24}</style></defs>\n`;
s += `<rect width="100%" height="100%" fill="#fff"/>\n`;
// phase bands
for (const [label, x0, x1, col] of PH) {
  s += `<rect x="${x0}" y="4" width="${x1 - x0}" height="30" fill="${col}" opacity=".12"/><rect x="${x0}" y="4" width="${x1 - x0}" height="3" fill="${col}"/><text x="${x0 + 10}" y="25" font-size="13" font-weight="700" fill="${col}">${esc(label)}</text>\n`;
  s += `<line x1="${x0}" y1="40" x2="${x0}" y2="${POOL_Y + POOL_H}" stroke="${col}" stroke-dasharray="3 5" opacity=".45"/>\n`;
}
// pool + lanes
s += `<rect x="${POOL_X}" y="${POOL_Y}" width="${POOL_W}" height="${POOL_H}" fill="#fff" stroke="#1b1f24" stroke-width="1.5"/>\n`;
s += `<rect x="${POOL_X}" y="${POOL_Y}" width="30" height="${POOL_H}" fill="#e9edf1" stroke="#1b1f24" stroke-width="1.5"/>`;
s += `<text transform="translate(${POOL_X + 19},${POOL_Y + POOL_H / 2}) rotate(-90)" text-anchor="middle" font-size="13" font-weight="700">Climate-stressed infrastructure – predict, decide, coordinate, execute, learn</text>\n`;
for (const l of LANES) {
  s += `<rect x="${LANE_X}" y="${l.y}" width="${DIAG_W - LANE_X}" height="${l.h}" fill="${l.tint}" stroke="#1b1f24" stroke-width="1"/>`;
  s += `<rect x="${LANE_X}" y="${l.y}" width="30" height="${l.h}" fill="#f1f3f5" stroke="#1b1f24" stroke-width="1"/>`;
  s += `<text transform="translate(${LANE_X + 13},${l.y + l.h / 2}) rotate(-90)" text-anchor="middle"><tspan x="0" font-size="13" font-weight="700">${esc(SHORT[l.id][0])}</tspan><tspan x="0" dy="13" font-size="9.5" fill="#57606a">${esc(SHORT[l.id][1])}</tspan></text>`;
}
// sub-process frame
s += `<rect x="${SP.x}" y="${SP.y}" width="${SP.w}" height="${SP.h}" rx="12" fill="#f4faf5" stroke="#1b1f24" stroke-width="1.5"/>`;
s += `<text x="${SP.x + 14}" y="${SP.y + 20}" font-size="12.5" font-weight="700">${esc(SP.name)}</text>\n`;
// edges
const arrow = (pts, id) => `<polyline points="${pts.map(p => `${p.x},${p.y}`).join(' ')}" fill="none" stroke="#1b1f24" stroke-width="1.5" stroke-linejoin="round" marker-end="url(#arr)"/>`;
for (const ed of EDGES) {
  const isExc = ed.id === 'F28';
  const isRet = ed.id === 'F42' || ed.id === 'F57' || ed.id === 'F48';
  const pl = ed.pts.map(p => `${p.x},${p.y}`).join(' ');
  s += `<polyline points="${pl}" fill="none" stroke="${isExc ? '#da1e28' : '#1b1f24'}" stroke-width="1.5" stroke-linejoin="round" ${isExc || isRet ? 'stroke-dasharray="7 4"' : ''} marker-end="url(#arr)"/>\n`;
}
// nodes
function icon(nd) {
  const x = nd.cx - nd.w / 2 + 7, y = nd.cy - nd.h / 2 + 7;
  if (nd.type === 'user') return `<circle cx="${x + 5}" cy="${y + 3.5}" r="3.2" fill="none" stroke="#1b1f24"/><path d="M${x},${y + 12} q0,-5 5,-5 q5,0 5,5 z" fill="none" stroke="#1b1f24"/>`;
  if (nd.type === 'service') return `<circle cx="${x + 5}" cy="${y + 5}" r="4" fill="none" stroke="#1b1f24" stroke-width="2.2" stroke-dasharray="2.2 1.3"/><circle cx="${x + 5}" cy="${y + 5}" r="1.6" fill="none" stroke="#1b1f24"/>`;
  return `<rect x="${x}" y="${y}" width="11" height="9" fill="none" stroke="#1b1f24"/><line x1="${x}" y1="${y + 3}" x2="${x + 11}" y2="${y + 3}" stroke="#1b1f24"/><line x1="${x + 4}" y1="${y + 3}" x2="${x + 4}" y2="${y + 9}" stroke="#1b1f24"/>`;
}
const bolt = (cx, cy, col) => `<path d="M${cx - 5},${cy + 6} l3,-8 l3,3 l4,-9 l-1,8 l-3,-3 z" fill="${col}"/>`;
for (const nd of ALL) {
  const { cx, cy, w, h } = nd;
  if (isTask(nd.type)) {
    s += `<rect x="${cx - w / 2}" y="${cy - h / 2}" width="${w}" height="${h}" rx="10" fill="#fff" stroke="#1b1f24" stroke-width="1.6"/>${icon(nd)}`;
    const ls = wrap(nd.name, 19), y0 = cy - (ls.length - 1) * 6.5 + 7;
    s += `<text text-anchor="middle" class="t">${ls.map((t, i) => `<tspan x="${cx}" y="${y0 + i * 13}">${esc(t)}</tspan>`).join('')}</text>\n`;
  } else if (isGw(nd.type)) {
    s += `<polygon points="${cx},${cy - 25} ${cx + 25},${cy} ${cx},${cy + 25} ${cx - 25},${cy}" fill="#fff" stroke="#1b1f24" stroke-width="1.6"/>`;
    s += nd.type === 'xor'
      ? `<path d="M${cx - 8},${cy - 8} L${cx + 8},${cy + 8} M${cx + 8},${cy - 8} L${cx - 8},${cy + 8}" stroke="#1b1f24" stroke-width="3"/>`
      : `<path d="M${cx - 10},${cy} H${cx + 10} M${cx},${cy - 10} V${cy + 10}" stroke="#1b1f24" stroke-width="3"/>`;
    if (nd.name) { const ls = wrap(nd.name, 20); s += `<text text-anchor="end" class="g">${ls.map((t, i) => `<tspan x="${cx - 8}" y="${cy - 44 - (ls.length - 1 - i) * 13}">${esc(t)}</tspan>`).join('')}</text>\n`; }
  } else if (nd.type === 'start') {
    s += `<circle cx="${cx}" cy="${cy}" r="18" fill="#fff" stroke="#198038" stroke-width="2"/><rect x="${cx - 7}" y="${cy - 5}" width="14" height="10" fill="none" stroke="#198038"/><path d="M${cx - 7},${cy - 5} L${cx},${cy + 1} L${cx + 7},${cy - 5}" fill="none" stroke="#198038"/>`;
  } else if (nd.type === 'end') {
    s += `<circle cx="${cx}" cy="${cy}" r="18" fill="#fff" stroke="#1b1f24" stroke-width="4"/>`;
  } else if (nd.type === 'errorEnd') {
    s += `<circle cx="${cx}" cy="${cy}" r="18" fill="#fff" stroke="#da1e28" stroke-width="4"/>${bolt(cx, cy, '#da1e28')}`;
  } else if (nd.type === 'boundary') {
    s += `<circle cx="${cx}" cy="${cy}" r="18" fill="#fff" stroke="#da1e28" stroke-width="1.6"/><circle cx="${cx}" cy="${cy}" r="14.5" fill="none" stroke="#da1e28" stroke-width="1.2"/>${bolt(cx, cy, '#fff')}${bolt(cx, cy, 'none')}<path d="M${cx - 5},${cy + 6} l3,-8 l3,3 l4,-9 l-1,8 l-3,-3 z" fill="none" stroke="#da1e28"/>`;
  }
  if ((nd.type === 'start' || nd.type === 'end' || nd.type === 'errorEnd') && nd.name) {
    const ls = wrap(nd.name, 17);
    s += `<text text-anchor="middle" class="ev">${ls.map((t, i) => `<tspan x="${cx}" y="${cy + 34 + i * 13}">${esc(t)}</tspan>`).join('')}</text>\n`;
  }
}
// edge labels (after nodes so they stay legible)
for (const ed of EDGES) if (ed.name) {
  const lp = labelPos(ed);
  s += `<text x="${lp.x}" y="${lp.horiz ? lp.y : lp.y + 4}" text-anchor="${lp.anchor}" class="el" ${ed.id === 'F28' ? 'style="fill:#da1e28"' : ''}>${esc(ed.name)}</text>\n`;
}
// legend
const LY = SVG_H - 14;
s += `</svg>\n`;
writeFileSync(join(OUT, 'resilient-railway.svg'), s);

/* ---------- HTML viewer ---------- */
const counts = { user: 0, service: 0, rule: 0 };
for (const nd of ALL) if (counts[nd.type] !== undefined) counts[nd.type]++;
const html = `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Resilient Railway – BPMN process</title>
<style>
body{margin:0;font:14px/1.45 -apple-system,"Segoe UI",system-ui,sans-serif;color:#1b1f24;background:#f3f5f8}
header{background:#032d42;color:#fff;padding:12px 20px;display:flex;gap:16px;align-items:center;flex-wrap:wrap;position:sticky;top:0;z-index:5}
header h1{font-size:17px;margin:0}header a,header button{color:#fff;background:#0b4a6b;border:1px solid #3a7d9c;border-radius:5px;padding:5px 12px;font-size:13px;cursor:pointer;text-decoration:none}
header .sp{flex:1}
.legend{display:flex;gap:18px;flex-wrap:wrap;padding:10px 20px;background:#fff;border-bottom:1px solid #dfe3e8;font-size:12.5px;color:#57606a}
.legend b{color:#1b1f24}
#wrap{overflow:auto;height:calc(100vh - 110px);background:#fff}
#stage{transform-origin:0 0}
</style></head><body>
<header><h1>Heat-risk event → resilient regime · BPMN 2.0</h1><span class="sp"></span>
<button onclick="z(0.1)">Zoom +</button><button onclick="z(-0.1)">Zoom −</button><button onclick="fit()">Fit width</button><button onclick="set(1)">100%</button>
<a href="resilient-railway.bpmn" download>Download .bpmn</a><a href="resilient-railway.svg" download>Download .svg</a><a href="../ux/index.html">Persona UX →</a></header>
<div class="legend"><span><b>${counts.user}</b> user tasks (people decide)</span><span><b>${counts.service}</b> service tasks (automated)</span><span><b>${counts.rule}</b> business-rule tasks</span><span>Dashed red = exception loop · dashed black = return / rework loop</span><span>Lanes: Maximo · ServiceNow · Alex · Sam · Jordan · Morgan · Riley · Taylor</span></div>
<div id="wrap"><div id="stage">${s}</div></div>
<script>
var k=0.45,st=document.getElementById('stage'),w=document.getElementById('wrap');
function set(v){k=Math.max(.15,Math.min(2,v));st.style.transform='scale('+k+')';st.style.width=(${DIAG_W + 20}*k)+'px';}
function z(d){set(k+d)}function fit(){set((w.clientWidth-10)/${DIAG_W + 20})}
set(0.45);
</script></body></html>`;
writeFileSync(join(OUT, 'resilient-railway.html'), html);
console.log('width', DIAG_W, 'height', SVG_H, 'nodes', ALL.length, 'edges', EDGES.length, counts);

/* ---------- hotspots for the combined PDF (node -> persona page) ---------- */
const PAGE_OF = nd => {
  const c = nd.col;
  switch (nd.lane) {
    case 'Lane_Maximo': return c <= 4 ? 1 : c === 13 ? 2 : c === 19 ? 3 : c === 30 ? 5 : c >= 42 ? 7 : 0;
    case 'Lane_SN': return c <= 12 ? 2 : c === 20 ? 4 : c <= 31 ? 5 : 6;
    case 'Lane_Alex': return c <= 11 ? 2 : 5;
    case 'Lane_Sam': return 3;
    case 'Lane_Morgan': return 6;
    case 'Lane_Riley': return 8;
    case 'Lane_Taylor': return 9;
    default: return 0;
  }
};
const LANE_PAGE = { Lane_Maximo: 1, Lane_Alex: 2, Lane_Sam: 3, Lane_Jordan: 4, Lane_Morgan: 6, Lane_Riley: 8, Lane_Taylor: 9 };
const hot = [];
for (const nd of N) { const p = PAGE_OF(nd); if (p) hot.push({ x: nd.cx - nd.w / 2 - 3, y: nd.cy - nd.h / 2 - 3, w: nd.w + 6, h: nd.h + 6, p, t: nd.name || nd.id }); }
hot.push({ x: SP.x, y: SP.y, w: SP.w, h: SP.h, p: 4, t: SP.name });
hot.push({ x: BE.cx - 20, y: BE.cy - 20, w: 40, h: 40, p: 4, t: 'Exception' });
for (const l of LANES) if (LANE_PAGE[l.id]) hot.push({ x: LANE_X, y: l.y, w: 30, h: l.h, p: LANE_PAGE[l.id], t: l.name });
writeFileSync(join(OUT, 'hotspots.json'), JSON.stringify({ W: DIAG_W + 20, H: SVG_H, hot }));
