# 05-requests - service requests

`srs.json` (`mxapisr`): `SR-UX-01` (inspect TS-1142 for heat-induced buckling risk) and
`SR-UX-02` (intervene: ballast top-up and de-stress), both raised by `AMORENO` against `TS-1142`
and referencing `EVT-2041` / `LB-0412` in the description.

Loader behaviour: SYNC + MERGE on `ticketid` + `class` (`class: SR` is part of the key; without it
a re-run fails with `BMXAA4129E`).
Limit: `EVT-2041` and `LB-0412` are text only, not linked records.

Added in the second pass: `links.json` makes both SRs originate from the heat incident `EVT-2041` (real link, no longer text only).
