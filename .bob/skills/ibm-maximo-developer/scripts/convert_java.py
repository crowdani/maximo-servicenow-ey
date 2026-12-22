#!/usr/bin/env python3
"""
convert_java.py — Stage 1 pre-processor for the Maximo Java → Jython converter.

Parses a single Maximo Java customisation class (.java) using the `javalang`
AST parser (with regex fallback for patterns the AST cannot reach) and emits a
structured JSON analysis file alongside the input.

Usage:
    python3 convert_java.py path/to/MyClass.java
    python3 convert_java.py path/to/MyClass.java --output-dir /tmp/out
    python3 convert_java.py path/to/MyClass.java --json   # print to stdout

Output:
    <stem>_analysis.json  written to --output-dir (default: same dir as input)

Requirements:
    pip install javalang
"""

import os
import sys
import json
import re
import argparse
import javalang

# ── Helpers ───────────────────────────────────────────────────────────────────

def _node_line(node):
    """Return the 1-based line number of a javalang AST node, or None."""
    pos = getattr(node, "position", None)
    return pos.line if pos else None


def _collect_method_body(source_lines, start_line):
    """
    Extract the raw Java body text of a method/constructor starting at
    `start_line` (1-based).  Scans forward counting braces until the
    matching closing brace is found.  Returns the body text (including
    the outer braces).
    """
    depth = 0
    body_lines = []
    found_open = False
    for i in range(start_line - 1, len(source_lines)):
        line = source_lines[i]
        for ch in line:
            if ch == "{":
                depth += 1
                found_open = True
            elif ch == "}":
                depth -= 1
        body_lines.append(line)
        if found_open and depth == 0:
            break
    return "".join(body_lines)


# ── Block-comment extraction ──────────────────────────────────────────────────

# Known metadata keywords in Maximo inline block comments (case-insensitive).
_META_PATTERNS = {
    "object":         re.compile(r"object\s+name\s+([A-Z0-9_]+)", re.IGNORECASE),
    "attribute":      re.compile(r"attribute\s+name\s+([A-Z0-9_]+)", re.IGNORECASE),
    "launch_point_type": re.compile(r"launch\s+point\s+type\s+([A-Z0-9_]+)", re.IGNORECASE),
    "event_type":     re.compile(r"even(?:t)?type\s+([A-Z0-9_ ]+)", re.IGNORECASE),
}


def extract_block_comments(source):
    """
    Return list of {start_line, end_line, text} for every /* ... */ comment.
    Line numbers are 1-based.
    """
    comments = []
    # Build a list of byte-offsets where each line starts (line 1 starts at offset 0).
    line_starts = [0]
    for idx, ch in enumerate(source):
        if ch == "\n":
            line_starts.append(idx + 1)

    def offset_to_line(offset):
        # Binary search: find the last entry in line_starts that is <= offset.
        lo, hi = 0, len(line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if line_starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1  # 1-based

    i = 0
    while i < len(source) - 1:
        if source[i] == "/" and source[i + 1] == "*":
            start_offset = i
            end_offset = source.find("*/", i + 2)
            if end_offset == -1:
                break
            end_offset += 2
            text = source[start_offset:end_offset]
            comments.append({
                "start_line": offset_to_line(start_offset),
                "end_line":   offset_to_line(end_offset - 1),
                "text":       text,
            })
            i = end_offset
        else:
            i += 1
    return comments


def extract_maximo_metadata(block_comments):
    """
    Scan block comments for Maximo metadata keywords.
    Returns a dict with any found keys, plus sets HAS_INLINE_METADATA pattern flag.
    """
    meta = {}
    for bc in block_comments:
        text = bc["text"]
        for key, pat in _META_PATTERNS.items():
            m = pat.search(text)
            if m:
                meta[key] = m.group(1).strip()
    return meta


# ── Core parser ───────────────────────────────────────────────────────────────

def parse_java(source):
    """
    Parse `source` (Java source string) using javalang and return an analysis
    dict with all fields required by Stage 2.
    """
    source_lines = source.splitlines(keepends=True)

    # ── javalang AST parse ────────────────────────────────────────────────────
    try:
        tree = javalang.parse.parse(source)
    except javalang.parser.JavaSyntaxError as exc:
        print(f"WARNING: javalang parse error: {exc} — falling back to regex only",
              file=sys.stderr)
        tree = None

    analysis = {
        "class_name":         None,
        "package":            None,
        "superclass":         None,
        "interfaces":         [],
        "imports":            [],
        "constructor":        None,
        "methods":            [],
        "detected_patterns":  [],
        "sql_concatenations": [],
        "mbo_calls":          [],
        "service_calls":      [],
        "mxserver_calls":     [],
        "block_comments":     [],
        "maximo_metadata":    {},
    }

    # ── Package & imports ─────────────────────────────────────────────────────
    if tree:
        if tree.package:
            analysis["package"] = tree.package.name
        analysis["imports"] = [imp.path for imp in (tree.imports or [])]

        # ── Class declaration ─────────────────────────────────────────────────
        for _, class_decl in tree.filter(javalang.tree.ClassDeclaration):
            analysis["class_name"] = class_decl.name
            if class_decl.extends:
                analysis["superclass"] = class_decl.extends.name
            if class_decl.implements:
                analysis["interfaces"] = [i.name for i in class_decl.implements]

            # ── Constructor ───────────────────────────────────────────────────
            for ctor in (class_decl.constructors or []):
                params = ", ".join(
                    f"{p.type.name} {p.name}" for p in (ctor.parameters or [])
                )
                sig = f"public {class_decl.name}({params})"
                start = _node_line(ctor) or 1
                analysis["constructor"] = {
                    "signature": sig,
                    "body_raw":  _collect_method_body(source_lines, start),
                }

            # ── Methods ───────────────────────────────────────────────────────
            for meth in (class_decl.methods or []):
                params = ", ".join(
                    f"{p.type.name} {p.name}" for p in (meth.parameters or [])
                )
                # javalang 0.13: throws is a list of strings, not ReferenceType objects
                raw_throws = meth.throws or []
                throws = [t if isinstance(t, str) else t.name for t in raw_throws]
                modifiers = " ".join(sorted(meth.modifiers or []))
                sig = f"{modifiers} {meth.return_type.name if meth.return_type else 'void'} {meth.name}({params})"
                start = _node_line(meth) or 1
                analysis["methods"].append({
                    "name":       meth.name,
                    "visibility": next((m for m in (meth.modifiers or [])
                                        if m in ("public", "protected", "private")), "package"),
                    "signature":  sig.strip(),
                    "body_raw":   _collect_method_body(source_lines, start),
                    "throws":     throws,
                })
    else:
        # Regex-only fallback for package/imports/class when AST failed
        pkg_m = re.search(r"^\s*package\s+([\w.]+)\s*;", source, re.MULTILINE)
        if pkg_m:
            analysis["package"] = pkg_m.group(1)
        analysis["imports"] = re.findall(r"^\s*import\s+([\w.*]+)\s*;", source, re.MULTILINE)
        cls_m = re.search(
            r"public\s+class\s+(\w+)(?:\s+extends\s+(\w+))?(?:\s+implements\s+([\w,\s]+))?",
            source)
        if cls_m:
            analysis["class_name"] = cls_m.group(1)
            analysis["superclass"] = cls_m.group(2)
            if cls_m.group(3):
                analysis["interfaces"] = [i.strip() for i in cls_m.group(3).split(",")]

    # ── Block comments & metadata ─────────────────────────────────────────────
    analysis["block_comments"] = extract_block_comments(source)
    analysis["maximo_metadata"] = extract_maximo_metadata(analysis["block_comments"])

    # ── Pattern detection (AST + regex) ───────────────────────────────────────
    analysis["detected_patterns"] = detect_patterns(tree, source, source_lines, analysis)

    # ── MBO / service / MXServer call extraction ──────────────────────────────
    extract_calls(tree, source, source_lines, analysis)

    return analysis


# ── Pattern detection ─────────────────────────────────────────────────────────

# Regex patterns used in line-by-line scanning (compiled once)
_RE_SQL_CONCAT    = re.compile(r'(WHERE|AND|OR|FROM|SELECT|HAVING)[^;]*?\"\s*\+', re.IGNORECASE)
_RE_SYSTEM_OUT    = re.compile(r'\bSystem\s*\.\s*out\s*\.\s*print')
_RE_NULL_CHECK    = re.compile(r'(!= *null|== *null|null *!=|null *==)')
_RE_IDENTITY_STR  = re.compile(r'==\s*"[^"]*"|!=\s*"[^"]*"|"[^"]*"\s*==|"[^"]*"\s*!=')
_RE_TYPE_CAST     = re.compile(r'\(\s*[A-Z][A-Za-z0-9_]*\s*\)\s*\w')
_RE_MXSERVER      = re.compile(r'\bMXServer\s*\.\s*getMXServer\s*\(')
_RE_DATE_USE      = re.compile(r'\bjava\.util\.Date\b|MXServer.*getDate\(\)|new\s+Date\s*\(')
_RE_CALLS_SUPER   = re.compile(r'\bsuper\s*\.\s*\w+\s*\(')
_RE_THROWS_MX     = re.compile(r'\bthrows\b[^{;]*\bMX(?:Application)?Exception\b')
_RE_GETS_MBOSET   = re.compile(r'\bgetMboSet\s*\(')
_RE_USES_SQLFMT   = re.compile(r'\bSqlFormat\b')
_RE_MOB_CONST     = re.compile(r'\bMbo\s*\.\s*(?:NOVALIDATION_AND_NOACTION|NOACCESSCHECK|READONLY|'
                                r'NOVALIDATION|NOACCESSCHECK|NOACTION|NOSAVE|NOWRITE|'
                                r'POSITIVENUM|NOTNULL)\b')
_RE_BARE_CONST    = re.compile(r'\bNOVALIDATION_AND_NOACTION\b|\bNOACCESSCHECK\b|\bREADONLY\b')
_RE_MXAPP_EXC     = re.compile(r'\bMXApplicationException\b')
_RE_SET_FIELD_FLAG = re.compile(r'\bsetFieldFlag\s*\(')
_RE_DATE_COMPARE  = re.compile(r'\.\s*before\s*\(|\.\s*after\s*\(')
_RE_DATE_IN_IMPORT = re.compile(r'\bjava\.util\.Date\b')


def detect_patterns(tree, source, source_lines, analysis):
    """
    Return a de-duplicated list of pattern tag strings.
    Combines AST evidence with line-by-line regex scanning.
    """
    tags = set()
    imports_str = " ".join(analysis.get("imports", []))
    methods = analysis.get("methods", [])
    num_non_ctor_methods = len(methods)

    for i, line in enumerate(source_lines, start=1):
        # THROWS_MXEXCEPTION
        if _RE_THROWS_MX.search(line):
            tags.add("THROWS_MXEXCEPTION")

        # GETS_MBOSET
        if _RE_GETS_MBOSET.search(line):
            tags.add("GETS_MBOSET")

        # USES_SQLFORMAT
        if _RE_USES_SQLFMT.search(line):
            tags.add("USES_SQLFORMAT")

        # SQL_CONCAT — string concatenation in SQL context
        if _RE_SQL_CONCAT.search(line):
            tags.add("SQL_CONCAT")
            analysis["sql_concatenations"].append(i)

        # USES_MXSERVER
        if _RE_MXSERVER.search(line):
            tags.add("USES_MXSERVER")

        # USES_DATE — import or runtime
        if _RE_DATE_USE.search(line) or _RE_DATE_IN_IMPORT.search(line):
            tags.add("USES_DATE")

        # CALLS_SUPER
        if _RE_CALLS_SUPER.search(line):
            tags.add("CALLS_SUPER")

        # TYPE_CAST
        if _RE_TYPE_CAST.search(line):
            tags.add("TYPE_CAST")

        # SYSTEM_OUT
        if _RE_SYSTEM_OUT.search(line):
            tags.add("SYSTEM_OUT")

        # NULL_CHECK
        if _RE_NULL_CHECK.search(line):
            tags.add("NULL_CHECK")

        # IDENTITY_STRING_COMPARE
        if _RE_IDENTITY_STR.search(line):
            tags.add("IDENTITY_STRING_COMPARE")

        # MOB_CONSTANT — Mbo.SOME_CONSTANT
        if _RE_MOB_CONST.search(line):
            tags.add("MOB_CONSTANT")

        # MOB_CONSTANT — bare unqualified constant (test3: NOVALIDATION_AND_NOACTION without Mbo.)
        if _RE_BARE_CONST.search(line) and not _RE_MOB_CONST.search(line):
            # Only flag if not already qualified with Mbo. and not MboConstants.
            stripped = line.strip()
            if not stripped.startswith("//") and "MboConstants" not in line:
                tags.add("MOB_CONSTANT")

        # MXAPPLICATION_EXCEPTION
        if _RE_MXAPP_EXC.search(line):
            tags.add("MXAPPLICATION_EXCEPTION")

        # SET_FIELD_FLAG
        if _RE_SET_FIELD_FLAG.search(line):
            tags.add("SET_FIELD_FLAG")

        # DATE_COMPARISON
        if _RE_DATE_COMPARE.search(line):
            tags.add("DATE_COMPARISON")

    # MULTI_METHOD — more than one non-constructor method
    if num_non_ctor_methods > 1:
        tags.add("MULTI_METHOD")

    # HAS_INLINE_METADATA — block comment with Maximo metadata
    if analysis.get("maximo_metadata"):
        tags.add("HAS_INLINE_METADATA")

    return sorted(tags)


# ── Call extraction ───────────────────────────────────────────────────────────

_MBO_METHODS = {
    "getString", "getInt", "getDouble", "getDate", "getBoolean", "getLong",
    "setValue", "getMboSet", "getMbo", "getThisMboSet", "getApp",
    "setFieldFlag", "changeStatus", "moveFirst", "moveNext",
}
_MXSERVER_METHODS = {"getMXServer", "getDate", "getMaximoDD", "lookup"}
_SERVICE_METHODS  = {"log", "error", "info", "getUserInfo", "getService"}

_RE_CALL_LINE = re.compile(
    r'(?:(\w+)\s*\.\s*)?(\w+)\s*\(\s*(.*?)\s*\)\s*;', re.DOTALL)


def extract_calls(tree, source, source_lines, analysis):
    """
    Populate mbo_calls, service_calls, and mxserver_calls by scanning
    source lines with regex (javalang method-invocation nodes do not carry
    reliable line numbers in all versions).
    """
    for i, line in enumerate(source_lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("*"):
            continue
        for m in _RE_CALL_LINE.finditer(line):
            target, method, args = m.group(1), m.group(2), m.group(3)
            entry = {"method": method, "args": args.strip(), "line": i}
            if method in _MBO_METHODS:
                analysis["mbo_calls"].append(entry)
            if target == "MXServer" or method in _MXSERVER_METHODS and target:
                if method in _MXSERVER_METHODS or target == "MXServer":
                    analysis["mxserver_calls"].append(entry)
            if target == "service" or method in _SERVICE_METHODS and target == "service":
                analysis["service_calls"].append(entry)


# ── Draft emission — Stage 1 output ─────────────────────────────────────────


def build_imports(analysis: dict) -> list:
    """
    Return a list of Jython import lines based on detected_patterns and imports.
    Never emits Java import statements.
    """
    patterns = set(analysis.get("detected_patterns", []))
    java_imports = set(analysis.get("imports", []))
    lines = []

    # MboConstants — needed when Mbo.CONSTANT or bare constant is used
    if "MOB_CONSTANT" in patterns or any("MboConstants" in imp for imp in java_imports):
        lines.append("from psdi.mbo import MboConstants")

    # SqlFormat — needed when getMboSet is used without already-present SqlFormat
    if "GETS_MBOSET" in patterns and "USES_SQLFORMAT" not in patterns:
        lines.append("from psdi.mbo import SqlFormat  # TODO: wrap raw SQL in SqlFormat")

    # Date
    if "USES_DATE" in patterns:
        lines.append("from java.util import Date")

    # MXServer
    if "USES_MXSERVER" in patterns:
        lines.append("from psdi.server import MXServer")

    return lines


# ── Regex patterns used by transform_body ─────────────────────────────────────

_TB_ANNOTATION      = re.compile(r'^\s*@\w+')
_TB_JAVA_IMPORT     = re.compile(r'^\s*import\s+[\w.*]+\s*;')
_TB_METHOD_SIG      = re.compile(
    r'^\s*(?:(?:public|private|protected|static|final|synchronized|abstract)\s+)+'
    r'(?:void|String|int|double|boolean|long|Date|Mbo\w*|\w+Remote|Object)'
    r'\s+\w+\s*\([^)]*\)\s*(?:throws\s+[\w\s,]+)?\s*\{?\s*$'
)
_TB_CTOR_SIG        = re.compile(
    r'^\s*public\s+\w+\s*\(MboValue\s+\w+\)\s*(?:throws[^{]*)?\s*\{?\s*$'
)
_TB_SUPER_MBV       = re.compile(r'^\s*super\s*\(\s*mbv\s*\)\s*;?\s*$')
_TB_AUTO_TODO       = re.compile(r'//\s*TODO\s+Auto-generated')
_TB_TYPE_DECL       = re.compile(
    r'^(\s*)(String|int|double|boolean|long|Date|Mbo\w*|Object\[\]|\w+Remote)\s+(\w+\s*=)'
)
_TB_NULL_NE         = re.compile(r'!=\s*null\b')
_TB_NULL_EQ         = re.compile(r'==\s*null\b')
_TB_NULL_VAL        = re.compile(r'\bnull\b')
_TB_TRUE_VAL        = re.compile(r'\btrue\b')
_TB_FALSE_VAL       = re.compile(r'\bfalse\b')
_TB_SEMI_EOL        = re.compile(r';\s*$')
_TB_SYSTEM_OUT      = re.compile(r'\bSystem\s*\.\s*out\s*\.\s*println\s*\(')
_TB_THROW_MXAPP3    = re.compile(
    r'throw\s+new\s+MXApplicationException\s*\(\s*("[\w]+")\s*,\s*("[\w]+")\s*,\s*(\w+)\s*\)'
)
_TB_THROW_MXAPP2    = re.compile(
    r'throw\s+new\s+MXApplicationException\s*\(\s*("[\w]+")\s*,\s*("[\w]+")\s*\)'
)
_TB_THROW_MX2       = re.compile(
    r'throw\s+new\s+MXException\s*\(\s*("[\w]+")\s*,\s*("[\w]+")\s*\)'
)
# Type cast in any assignment (with or without a leading type declaration):
#   [Type ]varName = (CastType) expr
_TB_CAST_ASSIGN     = re.compile(
    r'^(\s*(?:\w[\w.\s]*\s*=\s*))\s*\(\s*([A-Z]\w+)\s*\)\s*(.+)'
)
# Inline type cast: ((CastType) expr).method() — captures outer optional parens
_TB_TYPE_CAST_INLINE= re.compile(r'\(?\s*\(\s*([A-Z][A-Za-z0-9_]+)\s*\)\s*(\w+)\s*\)?')
_TB_MBO_NOVAL_NOACT = re.compile(r'\bMbo\s*\.\s*NOVALIDATION_AND_NOACTION\b')
_TB_MBO_NOACCESS    = re.compile(r'\bMbo\s*\.\s*NOACCESSCHECK\b')
_TB_MBO_READONLY    = re.compile(r'\bMbo\s*\.\s*READONLY\b')
_TB_BARE_NOVAL_NOACT= re.compile(r'\bNOVALIDATION_AND_NOACTION\b')
_TB_EQ_IGNORE       = re.compile(r'\.equalsIgnoreCase\s*\(\s*(".*?")\s*\)')
_TB_EQ_CASE         = re.compile(r'\.equals\s*\(\s*(".*?")\s*\)')
_TB_STR_IDENTITY    = re.compile(r'(==\s*"[^"]*")')
_TB_WHILE_NULL      = re.compile(r'\bwhile\s*\(\s*(\w+)\s*!=\s*null\s*\)')
_TB_WHILE_COND      = re.compile(r'\bwhile\s*\((.+)\)')
_TB_IF_COND         = re.compile(r'\bif\s*\((.+)\)')
_TB_ELSE_IF         = re.compile(r'\}\s*else\s+if\s*\((.+)\)\s*\{?\s*$')
_TB_ELSE            = re.compile(r'^\s*\}\s*else\s*\{?\s*$')
_TB_CLOSE_BRACE     = re.compile(r'^\s*\}\s*$')
_TB_OPEN_BRACE_EOL  = re.compile(r'\s*\{\s*$')
_TB_SUPER_CALL      = re.compile(r'\bsuper\s*\.\s*(\w+)\s*\(([^)]*)\)')
_TB_THIS_GETMBOV_MBO= re.compile(r'\bthis\.getMboValue\(\)\.getMbo\(\)')
_TB_THIS_GETMBOV_STR= re.compile(r'\bthis\.getMboValue\(\)\.getString\(\)')
_TB_THIS_GETMBOV_INT= re.compile(r'\bthis\.getMboValue\(\)\.getInt\(\)')
_TB_THIS_GETMBOV_DBL= re.compile(r'\bthis\.getMboValue\(\)\.getDouble\(\)')
_TB_THIS_GETMBOV_NM = re.compile(r'\bthis\.getMboValue\(\)\.getName\(\)')
_TB_THIS_GETMBOVF   = re.compile(r'\bthis\.getMboValue\s*\(\s*"(\w+)"\s*\)\.getString\(\)')
_TB_GETTHISMBOSET   = re.compile(r'\bmbo\.getThisMboSet\(\)\.getApp\(\)')
_TB_SET_FIELD_FLAG  = re.compile(r'\bsetFieldFlag\s*\(')
_TB_DATE_BEFORE     = re.compile(r'\b(\w+)\.before\s*\((\w+)\)')
_TB_JAVA_AND        = re.compile(r'\s*&&\s*')
_TB_JAVA_OR         = re.compile(r'\s*\|\|\s*')
_TB_LINE_COMMENT    = re.compile(r'//')   # first occurrence
_TB_BLOCK_COMMENT_START = re.compile(r'/\*')


def _indent(line: str) -> str:
    """Return the leading whitespace of `line`."""
    return line[: len(line) - len(line.lstrip())]


def transform_body(body_raw: str, analysis: dict) -> str:
    """
    Apply mechanical line-by-line transforms to a raw Java method/constructor body.
    Returns transformed Jython text (no outer braces, no method signature).
    """
    lines = body_raw.splitlines()
    out = []
    skip_next = False
    in_block_comment = False
    i = 0

    while i < len(lines):
        line = lines[i]
        raw_line = line  # keep original for reference
        ind = _indent(line)
        stripped = line.strip()

        # ── Block comments: pass through as # comments ────────────────────────
        if in_block_comment:
            if "*/" in stripped:
                in_block_comment = False
                # emit closing line minus */
                text = stripped.replace("*/", "").replace("*", "").strip()
                if text:
                    out.append(f"{ind}# {text}")
            else:
                text = stripped.lstrip("*").strip()
                if text:
                    out.append(f"{ind}# {text}")
            i += 1
            continue

        if _TB_BLOCK_COMMENT_START.search(stripped) and "*/=" not in stripped:
            # Inline /* ... */ on a single line
            if "*/" in stripped:
                text = re.sub(r'/\*.*?\*/', '', stripped).strip()
                if text:
                    out.append(f"{ind}{text}")
            else:
                in_block_comment = True
                text = stripped.replace("/*", "").replace("*", "").strip()
                if text:
                    out.append(f"{ind}# {text}")
            i += 1
            continue

        # ── Skip outer opening brace (first line of body) ─────────────────────
        if stripped == "{" and i == 0:
            i += 1
            continue

        # ── Skip outer closing brace (last non-empty line) ────────────────────
        if stripped == "}" and i == len(lines) - 1:
            i += 1
            continue

        # ── Annotations ───────────────────────────────────────────────────────
        if _TB_ANNOTATION.match(stripped):
            i += 1
            continue

        # ── Java import lines ─────────────────────────────────────────────────
        if _TB_JAVA_IMPORT.match(stripped):
            i += 1
            continue

        # ── TODO Auto-generated ───────────────────────────────────────────────
        if _TB_AUTO_TODO.search(stripped):
            i += 1
            continue

        # ── Constructor signature: public ClassName(MboValue mbv) ─────────────
        if _TB_CTOR_SIG.match(stripped):
            i += 1
            continue

        # ── super(mbv); inside constructor ────────────────────────────────────
        if _TB_SUPER_MBV.match(stripped):
            out.append(f"{ind}# constructor: super(mbv) — handled by Maximo runtime")
            i += 1
            continue

        # ── Method signature lines ────────────────────────────────────────────
        if _TB_METHOD_SIG.match(stripped):
            i += 1
            continue

        # ── Lone closing brace ────────────────────────────────────────────────
        if _TB_CLOSE_BRACE.match(stripped):
            i += 1
            continue

        # ── Apply transforms to the line content ──────────────────────────────

        # Convert // line comment to # — replace only the first occurrence
        line = _TB_LINE_COMMENT.sub('#', line, count=1)

        # super.action() / super.methodName(args) — must come before general super handling
        def replace_super(m):
            mname = m.group(1)
            margs = m.group(2).strip()
            if mname == "action" and not margs:
                return f"# TODO: super.action() — verify if parent class field-validator logic is still needed in Jython context"
            return f"# TODO: super.{mname}({margs}) — verify parent class call"
        line = _TB_SUPER_CALL.sub(replace_super, line)

        # this.getMboValue().getMbo()
        line = _TB_THIS_GETMBOV_MBO.sub("mbo  # implicit variable", line)

        # this.getMboValue("FIELD").getString()
        line = _TB_THIS_GETMBOVF.sub(lambda m: f'mbo.getString("{m.group(1)}")', line)

        # this.getMboValue().getString() / getInt() / getDouble() / getName()
        line = _TB_THIS_GETMBOV_STR.sub(
            'mbo.getString(launchPoint)  # TODO: verify field name — launchPoint is the attribute name', line)
        line = _TB_THIS_GETMBOV_INT.sub(
            'mbo.getInt(launchPoint)  # TODO: verify field name', line)
        line = _TB_THIS_GETMBOV_DBL.sub(
            'mbo.getDouble(launchPoint)  # TODO: verify field name', line)
        line = _TB_THIS_GETMBOV_NM.sub(
            'launchPoint  # implicit variable — attribute name', line)

        # mbo.getThisMboSet().getApp()
        line = _TB_GETTHISMBOSET.sub(
            'mboset.getApp()  # TODO: verify mboset implicit variable is correct here', line)

        # setFieldFlag(...)
        if _TB_SET_FIELD_FLAG.search(line):
            ind2 = _indent(line)
            out.append(
                f"{ind2}# TODO: setFieldFlag() not directly available in Jython scripts"
                f" — use mbo.setFlag(MboConstants.READONLY) or configure field flags via Object Structure"
            )
            i += 1
            continue

        # System.out.println(...)
        line = _TB_SYSTEM_OUT.sub('service.log(', line)
        if 'service.log(' in line and '# TODO' not in line:
            line = line.rstrip() + '  # TODO: verify log message'

        # throw new MXApplicationException("g", "k", params)
        line = _TB_THROW_MXAPP3.sub(
            lambda m: f'service.error({m.group(1)}, {m.group(2)}, list({m.group(3)}))',
            line)
        # throw new MXApplicationException("g", "k")
        line = _TB_THROW_MXAPP2.sub(
            lambda m: f'service.error({m.group(1)}, {m.group(2)}, [])',
            line)
        # throw new MXException("g", "k")
        line = _TB_THROW_MX2.sub(
            lambda m: f'service.error({m.group(1)}, {m.group(2)}, [])',
            line)

        # Date.before() comparison
        line = _TB_DATE_BEFORE.sub(
            lambda m: (
                f'{m.group(1)}.before({m.group(2)})'
                f'  # TODO: Java Date.before() — works via Jython JVM bridge'
                f' but consider using java.util.Date comparison'
            ),
            line)

        # Mbo.NOVALIDATION_AND_NOACTION → MboConstants.NOVALIDATION | MboConstants.NOACCESSCHECK
        line = _TB_MBO_NOVAL_NOACT.sub(
            'MboConstants.NOVALIDATION | MboConstants.NOACCESSCHECK', line)

        # Mbo.NOACCESSCHECK → MboConstants.NOACCESSCHECK
        line = _TB_MBO_NOACCESS.sub('MboConstants.NOACCESSCHECK', line)

        # Mbo.READONLY → MboConstants.READONLY
        line = _TB_MBO_READONLY.sub('MboConstants.READONLY', line)

        # bare NOVALIDATION_AND_NOACTION (unqualified) — emit TODO as preceding comment
        if _TB_BARE_NOVAL_NOACT.search(line):
            out.append(f"{ind}# TODO: was unqualified Mbo constant — resolved to MboConstants")
            line = _TB_BARE_NOVAL_NOACT.sub(
                'MboConstants.NOVALIDATION | MboConstants.NOACCESSCHECK', line)

        # .equalsIgnoreCase("X") → .upper() == "X"
        line = _TB_EQ_IGNORE.sub(lambda m: f'.upper() == {m.group(1).upper()}', line)

        # .equals("X") → == "X"   (replace the whole method call, not just the name)
        line = _TB_EQ_CASE.sub(lambda m: f' == {m.group(1)}', line)

        # == "LITERAL" — add TODO note about string identity
        def add_str_identity_todo(m):
            expr = m.group(1)
            if "# TODO" in line:
                return expr
            return expr + '  # TODO: Java string identity — in Jython == compares by value (correct), but verify intent'
        line = _TB_STR_IDENTITY.sub(add_str_identity_todo, line)

        # != null → is not None  (before general null replacement)
        line = _TB_NULL_NE.sub('is not None', line)

        # == null → is None
        line = _TB_NULL_EQ.sub('is None', line)

        # remaining bare null → None
        line = _TB_NULL_VAL.sub('None', line)

        # true / false → True / False
        line = _TB_TRUE_VAL.sub('True', line)
        line = _TB_FALSE_VAL.sub('False', line)

        # Java type cast — two forms:
        # 1. Assignment (with or without leading type decl): `[Type] varName = (CastType) expr`
        ca = _TB_CAST_ASSIGN.match(line)
        if ca:
            lhs = ca.group(1)   # "    PlusDWORemote woMbo = " or "    woMbo = "
            cast_type = ca.group(2)
            rest = ca.group(3).rstrip('; \t')  # strip trailing ; from Java line end
            line = f"{lhs}{rest}  # TODO: was cast to {cast_type} — not needed in Jython"
        else:
            # 2. Inline cast in expression: `((CastType) mbo).changeStatus(...)` → strip cast
            # Emit a preceding TODO comment line + stripped expression
            def _inline_cast(m):
                # Replace the entire cast+expr with just the expr variable name
                return m.group(2)
            if _TB_TYPE_CAST_INLINE.search(line):
                cast_m = _TB_TYPE_CAST_INLINE.search(line)
                cast_type = cast_m.group(1)
                out.append(f"{ind}# TODO: was cast to {cast_type} — not needed in Jython")
                line = _TB_TYPE_CAST_INLINE.sub(_inline_cast, line)

        # && → and,  || → or
        line = _TB_JAVA_AND.sub(' and ', line)
        line = _TB_JAVA_OR.sub(' or ', line)

        # while (x != null) / while (x is not None) → while x is not None:
        line = re.sub(
            r'\bwhile\s*\(\s*(\w+)\s+is\s+not\s+None\s*\)',
            lambda m: f'while {m.group(1)} is not None:',
            line)
        line = re.sub(
            r'\bwhile\s*\(\s*(\w+)\s*!=\s*None\s*\)',
            lambda m: f'while {m.group(1)} is not None:',
            line)
        # while (condition) → while condition:  handle embedded TODO comments
        def _rewrite_while(m):
            cond = m.group(1).strip()
            todo_idx = cond.find('  #')
            if todo_idx != -1:
                comment = cond[todo_idx:]
                cond = cond[:todo_idx].rstrip()
                return f'while {cond}:{comment}'
            return f'while {cond}:'
        line = _TB_WHILE_COND.sub(_rewrite_while, line)

        # } else if (condition) { → elif condition:  handle embedded TODO comments
        # Note: the leading whitespace before `}` is preserved by re.sub (not part of match)
        def _rewrite_elif(m):
            cond = m.group(1).strip()
            todo_idx = cond.find('  #')
            if todo_idx != -1:
                comment = cond[todo_idx:]
                cond = cond[:todo_idx].rstrip()
                return f'elif {cond}:{comment}'
            return f'elif {cond}:'
        line = _TB_ELSE_IF.sub(_rewrite_elif, line)

        # } else { → else:
        if _TB_ELSE.match(stripped):
            out.append(f"{ind}else:")
            i += 1
            continue

        # if (condition) → if condition:
        # Handle trailing # TODO that may have been inserted into the condition
        def _rewrite_if(m):
            cond = m.group(1).strip()
            # Split off any trailing # comment that got embedded in the condition
            todo_idx = cond.find('  #')
            if todo_idx != -1:
                comment = cond[todo_idx:]
                cond = cond[:todo_idx].rstrip()
                return f'if {cond}:{comment}'
            return f'if {cond}:'
        line = _TB_IF_COND.sub(_rewrite_if, line)

        # Remove trailing { from control structures
        line = _TB_OPEN_BRACE_EOL.sub('', line)

        # Remove trailing semicolons
        line = _TB_SEMI_EOL.sub('', line)

        # Strip type declarations: "SomeType varName =" → "varName ="
        tm = _TB_TYPE_DECL.match(line)
        if tm:
            line = f"{tm.group(1)}{tm.group(3)}{line[tm.end():]}"

        out.append(line.rstrip())
        i += 1

    # Remove leading/trailing blank lines
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()

    return "\n".join(out)


def _dedent(text: str) -> str:
    """Remove common leading whitespace from all non-empty lines."""
    import textwrap
    lines = text.splitlines()
    non_empty = [l for l in lines if l.strip()]
    if not non_empty:
        return text
    common = min(len(l) - len(l.lstrip()) for l in non_empty)
    return "\n".join(l[common:] if l.strip() else l for l in lines)


def flatten_methods(analysis: dict) -> str:
    """
    Produce the full Jython script body from the analysis dict.

    For MULTI_METHOD classes: the public action() body becomes the main block;
    each private helper becomes a def helper_name(mbo): function.
    For single-method classes: just the action() body directly.
    """
    patterns = set(analysis.get("detected_patterns", []))
    methods = analysis.get("methods", [])
    constructor = analysis.get("constructor")

    # Separate public action-like method from private helpers
    action_method = None
    helpers = []
    for m in methods:
        if m.get("visibility") in ("public",) and m.get("name") in ("action", "run", "validate"):
            action_method = m
        elif m.get("visibility") == "private":
            helpers.append(m)
        else:
            # any other public method — treat as action if none found yet
            if action_method is None:
                action_method = m

    blocks = []

    # Constructor comment
    if constructor:
        ctor_body = _dedent(transform_body(constructor.get("body_raw", ""), analysis))
        if ctor_body.strip():
            blocks.append(f"# constructor\n{ctor_body}")

    # Main action body
    if action_method:
        action_body = _dedent(transform_body(action_method.get("body_raw", ""), analysis))
        if action_body.strip():
            blocks.append(action_body)

    # Private helpers
    if helpers:
        blocks.append(
            "# TODO: private helper methods converted to Jython functions"
            " — consider inlining if logic is simple"
        )
        for h in helpers:
            h_body = _dedent(transform_body(h.get("body_raw", ""), analysis))
            # Build def signature — strip types from each param
            params_raw = h.get("signature", "")
            pm = re.search(r'\(([^)]*)\)', params_raw)
            param_str = ""
            if pm:
                raw_params = pm.group(1).strip()
                if raw_params:
                    param_parts = []
                    for p in raw_params.split(","):
                        p = p.strip()
                        parts = p.split()
                        param_parts.append(parts[-1] if len(parts) > 1 else parts[0])
                    param_str = ", ".join(param_parts)
            def_line = f"def {h['name']}({param_str}):"
            blocks.append(
                f"\n# --- helper: was private Java method ---\n"
                f"{def_line}\n"
                f"{_indent_block(h_body, '    ')}"
            )

    return "\n\n".join(blocks)


def _indent_block(text: str, prefix: str) -> str:
    """Indent every line of `text` by `prefix`."""
    lines = text.splitlines()
    return "\n".join(prefix + l if l.strip() else l for l in lines)


def emit_draft(analysis: dict) -> str:
    """
    Assemble the full draft .py text from the analysis dict.
    """
    class_name   = analysis.get("class_name", "Unknown")
    superclass   = analysis.get("superclass", "")
    source_file  = analysis.get("source_file", "")
    patterns     = analysis.get("detected_patterns", [])

    header = (
        "# ============================================================\n"
        "# DRAFT — generated by convert_java.py (Stage 1)\n"
        "# Review all # TODO comments before deploying to Maximo\n"
        "# ============================================================\n"
        "#\n"
        f"# Original Java class: {class_name}  (extends {superclass})\n"
        f"# Source file: {source_file}\n"
        "#\n"
        f"# DETECTED PATTERNS: {', '.join(patterns) if patterns else 'none'}\n"
        "#\n"
    )

    imports = build_imports(analysis)
    imports_block = "\n".join(imports) if imports else ""

    body = flatten_methods(analysis)

    parts = [header]
    if imports_block:
        parts.append(imports_block)
    parts.append(body)

    return "\n\n".join(parts) + "\n"


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Stage 1 pre-processor: parse a Maximo Java class and emit analysis JSON.")
    parser.add_argument("input_file",
                        help="Path to the .java source file to analyse")
    parser.add_argument("--output-dir", default=None,
                        help="Directory to write <stem>_analysis.json (default: same dir as input)")
    parser.add_argument("--json", action="store_true",
                        help="Print analysis JSON to stdout instead of writing a file")
    args = parser.parse_args()

    input_path = os.path.abspath(args.input_file)
    if not os.path.isfile(input_path):
        print(f"ERROR: file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    with open(input_path, encoding="utf-8") as fh:
        source = fh.read()

    analysis = parse_java(source)
    analysis["source_file"] = os.path.basename(input_path)

    json_text = json.dumps(analysis, indent=2)

    if args.json:
        print(json_text)
        return

    # Determine output path
    stem = re.sub(r"\.java$", "", os.path.basename(input_path), flags=re.IGNORECASE)
    out_dir = args.output_dir if args.output_dir else os.path.dirname(input_path)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{stem}_analysis.json")

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json_text)

    print(f"Wrote: {out_path}", file=sys.stderr)

    # ── Stage 1b: emit first-pass Jython draft ────────────────────────────────
    draft_text = emit_draft(analysis)
    draft_path = os.path.join(out_dir, f"{stem}_draft.py")
    with open(draft_path, "w", encoding="utf-8") as fh:
        fh.write(draft_text)

    print(f"Wrote: {draft_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
