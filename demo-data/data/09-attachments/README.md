# 09-attachments - doclinks

| Target | Files |
|---|---|
| `WO-88305` | 4 evidence photos (before/after at 41+620 and 41+640), drawn by `gen_data.py` with the ballast depths from persona page 5 (85/90 mm before, 158/161 mm after). They are illustrative placeholders, not real site photos. |
| `EVT-2041` | The 14-file evidence pack from persona page 1: forecast grid (3), S3 telemetry (3), geometry (3), inspection (3), possession (2). |

Upload follows the skill (`actions-attachments-workflow.md`): `POST <record>/doclinks` with a raw body and
`x-document-meta: FILE/Attachments`, `slug` (file name) and `x-document-description`. No multipart.
Idempotent: a file is skipped when a doclink with the same name already exists.

Because `WO-88305` originates from `EVT-2041`, Maximo shows the **combined 18 files on both records**.
That matches the closure page, which pulls the whole evidence trail.
