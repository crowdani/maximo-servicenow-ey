# Maximo — Query Cookbook (reference)

Reading data back to verify a load or to drive a demo. Query parameters operate
on a **collection URI**. Always send `lean=1`. The JSON wraps members in
`member` (alias `rdfs:member`) and metadata in `responseInfo`.

---

## Selecting — `oslc.select`

Pick attributes from the OS and related objects:
```
GET /oslc/os/mxapiasset?oslc.pageSize=2&oslc.select=assetnum,location,description,status&lean=1
```
Null-valued attributes are **omitted** by default (smaller payload). Force them
with `addnulls=1` (verify name per instance). Domain-bound attributes (e.g.
`status`) auto-include a `_<attr>` description from the ML domain cache.

### Child objects — `child{...}`
```
oslc.select=assetnum,status,assetmeter{*}            # all attrs of the assetmeter child
oslc.select=assetnum,assetmeter{metername,lastreading}
```
Works at multiple levels; `{*}` = all persistent attrs (add non-persistent ones
explicitly, e.g. `assetmeter{*,displayreading}`).

### Related 1:1 — dot notation
```
oslc.select=assetnum,location,location.description,location.status
```
Format `<relation>[.<relation>]*.<attribute>`; the leaf is always an attribute.
**Perf:** each dot-notation hop fires a SQL per row (N+1) — don't add
`location.location` when `location` (a native asset attribute) already has it.

### Related 1:n — `rel.<name>{...}`
```
oslc.select=assetnum,rel.openwo{wonum,description}&oslc.where=openwo.wonum="*"
```
Produces a JSON **array** named after the relation. Nestable:
`rel.allwo{wonum,rel.wpmaterial{itemnum},pm.pmnum}`.

### Aliasing — resolve name clashes
When an attribute name clashes with a relation/object name, rename it with `--`:
```
oslc.select=assetnum,location--mylocation,location.status
```

### Traverse to a related set (independent collection)
```
GET /oslc/os/mxapiasset/{rest id}/openwo?oslc.select=*
GET /oslc/os/mxapiasset/{rest id}/openwo.mxapiwodetail?oslc.select=*   # as a different OS
GET /oslc/os/mxapiasset/{rest id}/openwo/{rest id}/jobplan?oslc.select=*  # nest deeper
```

### Other select extras
- `internalvalues=1` → adds `<attr>_maxvalue` with the synonym-domain **internal**
  value (base-provided, customer-stable).
- DB aggregates inline: `openwo.actlabhrs._dbsum`, `._dbavg`, `._dbmax`, `._dbmin`,
  `openwo._dbcount`.
- **Formula properties:** select a Database-Configuration object formula as
  `exp.<formulaname>` — a calculated value with no non-persistent attribute needed.

---

## Filtering — `oslc.where`

Data-type sensitive: **double-quote strings and ISO dates**, bare numerics/booleans.
```
oslc.where=status="OPERATING" and location.status="OPERATING"
oslc.where=status in ["OPERATING","NOT READY"] and priority=3 and statusdate>"2026-01-01" and linear=false
oslc.where=priority in [1,2,3]
oslc.where=description="pump%"        # LIKE (starts-with: "%pump", ends-with: "pump%")
oslc.where=status=*                    # is NOT null
oslc.where=status!="*"                 # IS null
oslc.where=status not in ["APPR"]      # not-in (ALN attributes only)
oslc.where=priority>1 and priority<=3 and installdate>="2025-01-01" and installdate<"2026-01-01"   # range
```
Dot notation reaches related MBOs even if not in the OS (e.g.
`location.status`).

### Synonym-domain internal filters
```
GET <collection>?oslc.where=...&domaininternalwhere=status!=APPR,INPRG
```
Filters by **internal** domain values; `=` → IN, `!=` → NOT IN; comma-delimited;
no nulls.

### Timeline filters
```
GET /oslc/os/mxapiwodetail?tlrange=-3M&tlattribute=reportdate     # last 3 months
&tlattribute=reportdate=<iso date>                                # index on a specific date
```

### Class-spec (classification attribute) search
```
GET /oslc/os/mxapiasset?attributesearch=[SPEED:>=50]
GET /oslc/os/mxapiasset?attributesearch=[SPEED:>=50;AREA;ELEV:=300]   # ANDed
```

---

## Sorting & paging

```
GET /oslc/os/mxapiasset?oslc.orderBy=-changedate,+assetnum&lean=1
```
Every attribute **must** be prefixed `+`/`-` (no default order); **URL-encode `+`**;
**persistent main-object attributes only** (no related attrs). Sorting a
non-indexed attribute is a known perf hit — let the DB order by default.

```
GET /oslc/os/mxapiasset?oslc.pageSize=10&lean=1          # page of ≤10
&collectioncount=1                                       # include total count in responseInfo
?count=1                                                 # count ONLY (cheapest; no oslc.select)
&stablepaging=1                                          # stable paging → stableId in nav links; 5-min idle expiry
```
Auto-paging kicks in when an OS has an auto-paging threshold and no `oslc.pageSize`
is given. `mxe.oslc.maxpagesize` caps client-requested sizes.

### Child collection filter/sort/limit (inline)
Pattern `<mbo>.<relation>.<operator>`:
```
&po.poline.where=itemnum="*" and linecost>100.0     # filter child
&po.poline.orderBy=-linecost                          # sort child
&po.poline.limit=1                                    # limit child rows
&po.poline.opmodeor=1                                 # OR semantics for the child where
```

---

## Saved queries & query templates

```
GET /oslc/apimeta/mxapiasset                  # discover authorized saved queries (+ links)
GET /oslc/os/mxapiasset?savedQuery=ITSTOCK    # run one (case-sensitive param)
GET /oslc/os/mxapiasset?savedQuery=KPI:ASSETKPI   # run a KPI where-clause
```
Types: java method, automation script, OS where-clause (`osclause`), application
public query (`appclause`). Query **templates** (`MXAPIQUERYTEMPLATE`) bundle
page size, search attributes, timeline attribute, selected attributes + order:
```
GET /oslc/os/mxapiasset?querytemplate=1001&oslc.searchTerm=...&tlrange=...
```
`searchAttributes` + `oslc.searchTerms`: one pair of `"` = tokenized search, two
pairs = literal.

---

## Aggregation — `gbcols`

```
GET /oslc/os/mxapiasset?gbcols=siteid,count.*,min.budgetcost,max.budgetcost,avg.totalcost
```
At least one grouping attribute (here `siteid`). Functions: `count`, `min`,
`max`, `avg`, `sum`. Results named `<fn>.<attr>` + a collection link per group.
- `gbfilter=siteid='BEDFORD'` — HAVING-style filter (SQL clause format).
- `gbsortby=-siteid` (URL-encode `+`).
- `gbrange=status={[APPR:WAPPR]}` — bucket synonym values; numeric ranges
  `gbrange=wopriority={[1..3],[4..7)}` (`[]` inclusive, `()` exclusive).

## Distinct
```
GET /oslc/os/mxapiasset?distinct=siteid&oslc.where=...
```

---

## Hierarchies

### Location hierarchy (scoped by system)
```
GET /oslc/os/mxapilocsystem?oslc.select=systemid,description                 # list systems
GET /oslc/os/mxapilocsystem/{id}/topleveloc.mxapioperloc?oslc.select=...      # top of a system
GET /oslc/os/mxapioperloc/{id}/syschildren.mxapioperloc?ctx=systemid=<sysid> # drill down
```
A location can belong to multiple systems → the `ctx=systemid=<id>` parameter is
**required** when drilling, else it defaults to the location's primary system.
Each level is a normal collection (filter/sort/page it).

### GL component hierarchy
```
GET /oslc/glcomp?lean=1&oslc.select=*                          # top segments (GL order 0)
GET /oslc/glcomp?glcomp=<comp0|comp1>&oslc.select=*            # next segments
GET /oslc/glcomp?glvalue=<comp0-comp1-???>&oslc.select=*       # by value
```
`responseInfo` carries `glsegmentcurrent` / `glsegmentcount`.
