# 02-people - persons and labor

| File | Object structure | Content |
|---|---|---|
| `persons.json` | `mxapiperson` | Alex Moreno `AMORENO`, Sam Patel `SPATEL`, Jordan Reyes `JREYES`, Morgan Ellis `MELLIS`, Riley Chen `RCHEN`, Taylor Brooks `TBROOKS`. |
| `labor.json` | `mxapilabor` | One labor record per person (same code). Craft rows for the field roles: `TRK` (Alex, Jordan), `GEN` (Sam). |

Loader behaviour: persons via BULK `Add`; labor via SYNC + MERGE (key `laborcode`, `orgid`).
Persons are not Maximo users; log-in accounts are out of scope (MAS users are LDAP-backed).
Craft rows carry rate 0 because the existing labor records on the instance have no rates either.
