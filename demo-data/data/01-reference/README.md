# 01-reference - units, storeroom, items, inventory

Loaded first (skill rule 3: locations -> items/storerooms before anything that points at them).

| File | Object structure | Content |
|---|---|---|
| `units.json` | `mxapimeasureunit` | `TONNE`, `EACH`, `MM`, `DEGC`. Only `NONE` ships with the instance. |
| `storeroom.json` | `mxapistoreloc` | `STR-CWMBACH` (type `STOREROOM`, site `WALES`). |
| `items.json` | `mxapiitem` | `BALLAST-T` (tonne), `CLAMP-RAIL` (each), item set `NRITEMS`. |
| `inventory.json` | `mxapiinventory` | Storeroom records with cost and opening balance in bin `A1`: 60 t ballast, 20 clamps. |

Loader behaviour
- Units: BULK `Add` (only missing ones), every response element inspected.
- Storeroom / items: SYNC + `patchtype: MERGE`.
- Inventory: `create_only`. A re-run must not reset balances already consumed by `WO-88305`
  (expected live balances: ballast 45.8 t, clamps 18).

Prototype link: persona page 7 (closure) quotes 14.2 t ballast and 2 rail clamps.
