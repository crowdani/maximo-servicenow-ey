# 06-workorders - schedules, WO-88305 lifecycle, history

| File | Content |
|---|---|
| `updates.json` | Owner/schedule on the seeded work orders: `WO-88305` (Wed 02 Dec 01:00-05:00, JP-CWR-04), `WO-88231` (Fri 04 Dec), `WO-88311` (sleeper replacement at 41+655). |
| `wo-88305.json` | Full lifecycle `WAPPR -> APPR -> INPRG -> COMP`: planned materials/labour (before INPRG), actual material issues, labour transaction and work log (before COMP). |
| `historic.json` | 10 closed historic work orders so the per-section counts on persona page 9 hold: `TS-1142` 7, `TS-0987` 5, `TS-1201` 4, `TS-0766` 2, `TS-1330` 1. |

All object structures used: `mxapiwodetail`, `mxapilabtrans`, `mxapiworklog`
(the legacy `mxapiwo` hides the planned/actual child collections).

Loader behaviour
- Status changes use `?action=wsmethod:changeStatus` with `x-method-override: PATCH`, never a direct `status` PATCH.
- Planned labour/materials are written while the WO is `APPR`; after `INPRG` they are read-only.
- Material issues need `binnum` (`A1`). Actual dates must be in the past (`BMXAA4494E`).
- Historic WOs are created in one BULK and walked to `CLOSE`; actual dates are set just before `COMP`.
- `WO-88305` is left at `COMP` on purpose: persona page 7 (closure) closes it and updates `TS-1142` health 62 -> 78.
- Schedule patches use `only_changed`, so a re-run does not touch attributes Maximo made read-only (`jpnum` after approval).

Added in the second pass
- `links.json`: `WO-88305` originates from incident `EVT-2041`; `WO-88311` is a follow-up of `WO-88305` (`origrecordid` / `origrecordclass`; Maximo then builds the `ORIGINATOR` related record).
- `measurements.json`: the 5 measurements of persona page 7 (lateral alignment before/after, ballast depth before/after, rail temperature margin) as work logs. With the labour note this is 6 logs.
- The line-block permit `LB-0412` (see `04-network`) is linked to `WO-88305` here, using its `workorderid`.
