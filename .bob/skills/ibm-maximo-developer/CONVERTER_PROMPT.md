# Maximo Java → Jython Converter — Bob Enrichment Guide

## 1. Overview

In Stage 2 of the Maximo Java-to-Jython conversion pipeline, Bob reads the outputs produced by the Stage 1 pre-processor (`convert_java.py`) and generates the final, polished Jython automation script (`.py`). The Stage 1 pre-processor has already completed all deterministic, mechanical syntax transformations (stripping Java type declarations, converting boolean/null literals, removing semicolons and braces, initial `MboConstants` mappings, and basic exception translation). Bob's role in Stage 2 is semantic enrichment: classifying the Java class type, selecting or verifying the target Maximo launch point and event, generating the standard §9.1 documentation header block, polishing any nuances that the mechanical pass missed, and inserting targeted, actionable `# TODO` comments for ambiguous patterns requiring human verification.

---

## 2. Inputs Bob Reads

For any converted source `<stem>.java`, Bob inspects two files generated in Stage 1:

1. **`<stem>_analysis.json`** — Structured AST and regex analysis containing:
   - `class_name`, `package`, `superclass`, `interfaces`
   - `imports` (Java import declarations from the original source)
   - `methods` (method names, signatures, bodies, and thrown exceptions)
   - `constructor` (constructor signature and body)
   - `detected_patterns` (list of pattern tags such as `HAS_INLINE_METADATA`, `MULTI_METHOD`, `THROWS_MXEXCEPTION`, `GETS_MBOSET`, `USES_SQLFORMAT`, `SQL_CONCAT`, `USES_MXSERVER`, `USES_DATE`, `CALLS_SUPER`, `TYPE_CAST`, `SYSTEM_OUT`, `NULL_CHECK`, `MOB_CONSTANT`, `SET_FIELD_FLAG`, `IDENTITY_STRING_COMPARE`, `DATE_COMPARISON`)
   - `maximo_metadata` (extracted metadata from inline block comments, e.g. `object`, `attribute`, `launch_point_type`, `event_type`)
   - `sql_concatenations`, `mbo_calls`, `service_calls`, `mxserver_calls`

2. **`<stem>_draft.py`** — The mechanically transformed Jython body emitted by Stage 1.

---

## 3. Step-by-Step Instructions

### Step 1 — Classify the Java Class Type and Launch Point

Determine the class type, launch point type, and event using the `superclass` and `detected_patterns` fields from `<stem>_analysis.json` alongside the mapping table below:

| Superclass matches | Class type | Suggested launch point | Suggested event |
|---|---|---|---|
| `Fld*` / `FldPartial*` / `MboValueAdapter` with single field action | Field validator | Attribute LP | VALIDATE or RUN ACTION |
| `MboValueAdapter` with multi-field dispatch (MULTI_METHOD + equalsIgnoreCase on attribute name) | Multi-attribute field validator | Attribute LP | RUN ACTION — one LP per attribute in the dispatch list |
| Direct `Mbo` subclass | MBO subclass | Object LP | INITIALIZE / SAVE / ADD / DELETE as appropriate |
| `Action` / `ActionImpl` | Action class | Action LP | EXECUTE |
| `CronTask` / `CronTaskInstance` | Cron task | Cron-task script | — |
| `ScriptBean` or REST marker | Script handler | Script handler | — |
| Processing class (no Mbo/Fld parent) | Integration | OS inbound/outbound | — |

**Priority Rule for Metadata:**
If `maximo_metadata` in `<stem>_analysis.json` is non-empty (`HAS_INLINE_METADATA` pattern tag present), **prefer those extracted metadata values** (`object`, `attribute`, `launch_point_type`, `event_type`) over any inferred values, as the original developer explicitly documented the deployment intent in the Java source.

---

### Step 2 — Generate the §9.1 Documentation Header Block

Construct the standardized documentation block as defined in SKILL.md §9.1:

```python
# ============================================================
# Script Name:        <class_name>
# Language:           Jython
# Script Type:        <Attribute LP | Object LP | Action LP | Cron | Script Handler>
# Launch Point:       <object name>.<attribute name> — <EVENT> (or best guess with TODO)
# Implicit Variables: <list all that the script uses: mbo, mboset, service, launchPoint, ...>
# Input Parameters:   <none, or list>
# Output/Side Effects: <what the script changes>
# Error Behavior:     <what service.error() calls are made and when>
# Version Tested:     MAS 9.x / Manage 8.x
# ============================================================
```

**Header Guidelines:**
- For `Implicit Variables`: list all Maximo automation script implicit variables accessed or required by the script (e.g. `mbo`, `mboset`, `service`, `launchPoint`, `userInfo`, `interactive`, etc.).
- For `MULTI_METHOD` classes: note in the header comments that the original Java class handled multiple attributes via dispatch logic. Provide clear guidance on either:
  1. Splitting the script into individual attribute scripts (one per attribute), or
  2. Wiring the single script to multiple Attribute Launch Points with `launchPoint` matching the attribute name.

---

### Step 3 — Review and Polish the Draft Body

Examine `<stem>_draft.py` and refine the script body:

1. **Residual Java-isms:** Clean up any syntax that escaped Stage 1 (remaining type casts, untranslated method calls, unneeded `this.` references).
2. **Field Access:** Ensure any `this.getMboValue().getString()` or similar residual patterns are converted to idiomatic Jython field access (e.g. `mbo.getString(launchPoint)` or `mbo.getString("ATTRIBUTE")`).
3. **Multi-Method Dispatch (`MULTI_METHOD`):** Verify that helper methods and dispatch conditionals (`launchPoint.equalsIgnoreCase(...)` or `launchPoint == "..."`) are correctly organized and annotated so the script executes properly when triggered from different launch points.
4. **String Comparisons (`IDENTITY_STRING_COMPARE`):** Ensure `# TODO` comments clearly distinguish Java reference equality (`==`) from value equality (`.equals()`), noting that in Jython `==` compares strings by value.
5. **Mbo Constants (`MOB_CONSTANT`):** Verify that all `Mbo.*` and `MboConstants.*` flag references are accurately mapped and backed by `from psdi.mbo import MboConstants`.
6. **Superclass Invocations (`CALLS_SUPER`):** Ensure `# TODO: super.action()` or parent calls clearly state whether parent class validation logic must be preserved, adapted, or handled natively by Maximo.
7. **Field Flags (`SET_FIELD_FLAG`):** Verify that calls to `mbo.setFieldFlag(...)` contain actionable `# TODO` guidance explaining that field flags in scripts should use `mbo.setFlag(MboConstants.READONLY, True)` or `MboConstants.REQUIRED`.
8. **Date Comparisons (`DATE_COMPARISON` / `USES_DATE`):** Check that Java date comparisons (e.g. `.before()`, `.after()`, `compareTo()`) have clear `# TODO` guidance or are adapted cleanly for Jython.
9. **Inline Metadata (`HAS_INLINE_METADATA`):** Verify that all extracted metadata comments are reflected in the header and that obsolete comment blocks are cleanly removed from the execution body.

---

### Step 4 — Assemble and Write the Final File

Assemble the final script using this structure:

```python
<§9.1 doc header block>

<imports — only what is strictly needed>

# ============================================================
# Script body
# ============================================================

<polished Jython body>
```

Write the resulting script to `<output_dir>/<class_name>.py` (or the input file's directory / workspace root).

---

### Step 5 — Report to the User

Upon writing the output file, summarize the conversion results:
- **Output File Path:** Full or relative path to the generated `.py` file.
- **Detected Class Type & Launch Point:** Inferred class type, recommended launch point, target object, attribute, and event.
- **TODO Item Count:** Total number of `# TODO` comments requiring human review.
- **Unresolved Patterns & Special Notes:** Highlight any items that require architectural decisions (e.g. splitting multi-method classes, replacing raw SQL with `SqlFormat`, or adjusting custom business logic).

---

## 4. Invocation Pattern

When the user requests conversion (e.g., *"convert MyClass.java"* or *"create automation script from MyClass.java"*):

1. **Run Pre-processor:**
   ```powershell
   python .bob/skills/ibm-maximo-developer/scripts/convert_java.py <path/to/MyClass.java>
   ```
2. **Read Pre-processor Outputs:**
   - Read `<stem>_analysis.json`
   - Read `<stem>_draft.py`
3. **Apply Bob Enrichment:**
   Follow the steps in Section 3 to classify the class, generate the doc header, resolve TODOs, and polish the body.
4. **Write Final Script:**
   Write `<ClassName>.py` to disk.
5. **Report Summary:**
   Output the structured summary to the user.

---

## 5. Quality Checklist

Before finalizing and writing `<ClassName>.py`, verify every item:

- [ ] **Complete Doc Header:** §9.1 header block is present with all fields populated (use `"TODO: verify"` where input is uncertain).
- [ ] **No Java Imports:** All Java `import package.Class;` lines are removed.
- [ ] **Clean Python Imports:** Only required imports (`MboConstants`, `SqlFormat`, `MXServer`, `Date`, etc.) are imported.
- [ ] **No Java Type Declarations:** No `String x =`, `int x =`, `MboRemote mbo =`, etc.
- [ ] **No Java Semicolons:** No trailing semicolons at line ends.
- [ ] **No Dangling Java Braces:** No lone `{` or `}` lines.
- [ ] **Python Literals:** All `null` → `None`, `true` → `True`, `false` → `False`.
- [ ] **Maximo Exception Handling:** Uses `service.error(group, key, params)` for Maximo exceptions (no raw Python `raise` for Maximo errors).
- [ ] **Logging:** Uses `service.log(...)` for debug output (no `print(...)` statements).
- [ ] **Safe SQL Queries:** Includes `from psdi.mbo import SqlFormat` and `# TODO` wherever `getMboSet()` executes raw SQL.
- [ ] **Flag Imports:** `from psdi.mbo import MboConstants` included if any field/MBO flags are used.
- [ ] **Jython 2.7.2 Compatibility:** Strictly compatible with Jython 2.7.2 (no f-strings, no walrus `:=`, no `match/case`, no type annotations).
