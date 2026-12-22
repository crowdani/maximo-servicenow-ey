# 03-jobplan - JP-CWR-04

`jobplan.json` (`mxapijobplan`): "CWR heat-risk intervention: ballast top-up and de-stress",
6 tasks (brief, ballast-depth measurement, ballast + tamp, rail clamps, de-stress check, sensor check),
4 h duration. Referenced by `WO-88305` on persona pages 5-7.

Loader behaviour: `create_only`. SYNC on an existing job plan fails with `BMXAA1339E`
(it wants `PLUSCJPREVNUM`), and tasks should not be replaced once work orders use the plan.
