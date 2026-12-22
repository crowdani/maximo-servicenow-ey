# How the response files relate to each other

Every number below is taken from the files in this folder. Start at `01-work-order.json` and follow the arrows.

## 1. File-to-file map

Each arrow reads "this field in the first file is the key to the second file". The label is the field that carries the link.

```mermaid
flowchart LR
    WO["01 work order<br/>wonum 19281"]

    subgraph FROM_WO["Owned by the work order"]
        T["02 tasks<br/>6 rows"]
        WL["03 WO worklogs"]
        AT["04 attachments<br/>2 photos + 6 evidence packs"]
    end

    subgraph CAUSE["What caused it"]
        INC["05 incident<br/>ticketid 1032"]
        IWL["06 incident worklogs<br/>RR-DECISION, RR-PLAN ..."]
    end

    subgraph ASSETSIDE["The asset and what is on it"]
        AS["07 asset<br/>9001040992"]
        GEO["08 geometry<br/>GeoJSON"]
        SEN["09 sensor<br/>9001040992-S3"]
        HIST["14 WO history"]
        IH["15 incident history"]
        SR["16 service requests"]
    end

    subgraph PLANREF["Reference data the WO points at"]
        PM["10 permit<br/>1005 (deleted); current 1006"]
        SP["11 safety pack<br/>hazards + precautions"]
        INV["12 inventory<br/>BALLAST-T"]
        JP["13 job plan<br/>JP-CWR-04"]
        LAB["17 labour<br/>NR0001"]
    end

    WO -- "parent = wonum" --> T
    WO -- "recordkey = wonum, class WORKORDER" --> WL
    WO -- "doclinks, ownerid 56949 = workorderid" --> AT
    WO -- "origrecordid 1032, class INCIDENT" --> INC
    INC -- "recordkey = ticketid, class INCIDENT" --> IWL
    INC -- "doclinks, ownerid 355 = ticketuid" --> AT
    WO -- "assetnum" --> AS
    INC -- "assetnum" --> AS
    AS -- "assetnum + '-S3'" --> SEN
    AS -. "no key: held outside Maximo<br/>(centre point = serviceaddress)" .-> GEO
    AS -- "assetnum" --> HIST
    AS -- "assetnum" --> IH
    AS -- "assetnum" --> SR
    WO -- "plusgpermitworknum" --> PM
    WO -- "wosafetylink.hazardid" --> SP
    AS -- "assetnum" --> SP
    WO -- "wpmaterial / matusetrans: itemnum + location" --> INV
    WO -- "jpnum" --> JP
    T -- "taskid = jptask" --> JP
    WO -- "labtrans.laborcode" --> LAB
    INC -- "origrecordid = ticketid" --> SR
    WO -- "same record, as 14[19281]" --> HIST
    IH -- "ticketid 1032 = 05" --> INC
```

Two things to read off this map:
- The asset (07) is the hub. The work order (01) and the incident (05) both point at it, and so do the sensor, history and service request files. Everything about a track section hangs off `assetnum`.
- The dotted line to geometry is the only link that is not a Maximo key (see section 4).

## 2. Record-level model (keys and their targets)

This is the same structure as an entity diagram. It shows only the fields that carry a link.

```mermaid
erDiagram
    ASSET ||--o| SENSOR : "assetnum + -S3"
    ASSET ||--o{ INCIDENT : "assetnum"
    ASSET ||--o{ WORKORDER : "assetnum"
    ASSET ||--o{ SERVICEREQUEST : "assetnum"
    ASSET ||--o{ PERMIT : "assetnum"
    ASSET }o--o{ HAZARD : "RR_SAFETYPACK"
    INCIDENT ||--o{ WORKORDER : "origrecordid (class INCIDENT)"
    INCIDENT ||--o{ SERVICEREQUEST : "origrecordid (class INCIDENT)"
    INCIDENT ||--o{ WORKLOG : "recordkey (class INCIDENT)"
    WORKORDER ||--o{ TASK : "parent"
    WORKORDER ||--o{ WORKLOG : "recordkey (class WORKORDER)"
    WORKORDER ||--o{ LABTRANS : "refwo"
    WORKORDER ||--o{ MATUSETRANS : "wonum child"
    WORKORDER ||--o{ WPMATERIAL : "wonum child"
    WORKORDER }o--|| JOBPLAN : "jpnum"
    WORKORDER }o--o| PERMIT : "plusgpermitworknum"
    WORKORDER }o--o{ HAZARD : "wosafetylink.hazardid"
    WORKORDER ||--o{ WORKORDER : "origrecordid (class WORKORDER) = follow-up"
    JOBPLAN ||--o{ TASK : "jptask = taskid"
    LABTRANS }o--|| LABOR : "laborcode"
    MATUSETRANS }o--|| INVENTORY : "itemnum + storeloc + binnum"
    WPMATERIAL }o--|| INVENTORY : "itemnum + location"

    ASSET {
        string assetnum PK "9001040992"
        int assetid "8479"
        string classstructureid "2338"
        string location "ELR-SWM2"
    }
    INCIDENT {
        string ticketid PK "1032"
        int ticketuid "355"
        string assetnum FK
    }
    WORKORDER {
        string wonum PK "19281"
        int workorderid "56949"
        string origrecordid FK "1032"
        string origrecordclass "INCIDENT"
        string assetnum FK
        string jpnum FK "JP-CWR-04"
        string plusgpermitworknum FK "1005"
    }
    TASK {
        string wonum PK "19282 to 19287"
        int taskid "10 to 60"
        string parent FK "19281"
    }
    WORKLOG {
        int worklogid PK
        string recordkey FK
        string class "INCIDENT or WORKORDER"
    }
    SENSOR {
        string assetnum PK "9001040992-S3"
    }
    PERMIT {
        string permitworknum PK
        string assetnum FK
    }
    HAZARD {
        string hazardid PK "RRELEC ..."
    }
    INVENTORY {
        string itemnum PK "BALLAST-T"
        string location PK "STR-CWMBACH"
        string binnum "A1"
    }
    LABOR {
        string laborcode PK "NR0001"
    }
    SERVICEREQUEST {
        string ticketid PK
        string origrecordid FK
        string assetnum FK
    }
    JOBPLAN {
        string jpnum PK "JP-CWR-04"
    }
```

## 3. Link table: where each value is found and where it leads

| From (file, field) | Value in these files | To (file, field) |
|---|---|---|
| 01 `origrecordid` + `origrecordclass` | `1032` + `INCIDENT` | 05 `ticketid` |
| 01 `assetnum` | `9001040992` | 07 `assetnum` |
| 01 `jpnum` | `JP-CWR-04` | 13 `jpnum` |
| 01 `plusgpermitworknum` | `1005` | 10 `permitworknum` (see section 4) |
| 01 `wosafetylink[].hazardid` | `RRELEC`, `RRACCESS`, `RRTRAFFC`, `RRMANHND`, `RRHOTRL`, `RRHTBUCK` | 11 `hazards[].hazardid` |
| 01 `wpmaterial[]` and `matusetrans[]` | `BALLAST-T` at `STR-CWMBACH`, bin `A1` | 12 `itemnum`, `location`, `invbalances[].binnum` |
| 01 `labtrans[].laborcode` | `NR0001` | 17 `laborcode` |
| 02 `parent` | `19281` | 01 `wonum` |
| 02 `taskid` | `10`, `20` ... `60` | 13 `jobtask[].jptask` |
| 02 `wonum` | `19282` ... `19287` | the task's own number, not a link |
| 03 `recordkey` + `class` | `19281` + `WORKORDER` | 01 `wonum` |
| 04 `describedBy.ownerid` | `56949` (`ownertable` WORKORDER) | 01 `workorderid`. These are the before and after photos. |
| 04 `describedBy.ownerid` | `355` (`ownertable` INCIDENT) | 05 `ticketuid`. These are the six evidence packs. |
| 05 `assetnum` | `9001040992` | 07 `assetnum` |
| 06 `recordkey` + `class` | `1032` + `INCIDENT` | 05 `ticketid` |
| 07 `assetnum` + `-S3` | `9001040992-S3` | 09 `assetnum` |
| 07 `serviceaddress` | latitude and longitude of the centre | 08 centre-point feature |
| 11 `assetnum`, `hazards[]` | `9001040992` | 07, and 01 `wosafetylink` |
| 14 `assetnum`, `origrecordid` | `9001040992`; WOs `19288` (from 1035) and `19281` (from 1032) | 07 and 05 |
| 15 `assetnum` | `9001040992`; incidents `1035`, `1032`, `1031` and four older `HE-` events | 07 |
| 16 `assetnum`, `origrecordid` | SRs `1036`-`1038` from event 1035, `1033` from 1032, and `1034`, which has no event | 07 and 05 |

## 4. Where the chain is not clean

- **Geometry (08) is not linked by a Maximo key.** Maximo holds only the centre point in 07 `serviceaddress`. The line comes from the Network Rail centre-line extract, matched on `asset_id` = `assetnum`. An integration needs that file as a second source.
- **Permit (10) does not match the work order.** 01 points at permit `1005`, which a demo reset deleted. 10 returns the asset's current permit, `1006`, which belongs to the live event 1035. Following 01 `plusgpermitworknum` to 10 therefore finds nothing for this work order.
- **Attachments (04) mix two owners.** Reading the work order's `doclinks` also returns the incident's evidence packs. Use `ownertable` and `ownerid` to tell them apart.
- **Two ids per record.** `ticketid` / `wonum` / `assetnum` are business keys, which you use to join files. `ticketuid` / `workorderid` / `assetid` are database ids. Only attachments (04) use the database ids.
- **Task numbers.** A task's `wonum` (19282) is not its parent's (19281). Join tasks to their work order with `parent`, and to the job plan with `taskid` = `jptask`.
- **Old wording.** The task text in 02 and 13 still says `TS-1142-S3`. That is in Maximo.

## 5. Reading order for a demo

```mermaid
flowchart TB
    A["01 work order"] --> B["05 incident that caused it"]
    A --> C["07 asset it is on"]
    B --> C
    C --> D["08 where the track is and its shape"]
    C --> E["09 sensor readings"]
    A --> F["02 tasks, 03 worklogs, 04 photos"]
    A --> G["10 permit, 11 hazards, 12 stock, 13 job plan, 17 labour"]
    C --> H["14, 15, 16 history on the same section"]
    B --> I["06 decision trail"]
```
