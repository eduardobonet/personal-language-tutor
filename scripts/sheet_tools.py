#!/usr/bin/env python3
"""Create and read Google-Sheets-friendly .xlsx workbooks (e.g., Q-Matrix).

Zero external dependencies (Python 3 stdlib only).
Writes clean, styled OOXML .xlsx workbooks from JSON input (stdin or --input)
with real formulas, frozen headers, auto-filter, column widths, active Google
Drive download waits, atomic writes, and --if-unchanged conflict checks.
Reads back both script-generated and Google-Sheets/Excel-resaved .xlsx files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

ROOT_DIR = Path(__file__).resolve().parent.parent
S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

COL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")


# ---------------------------------------------------------------------------
# Google Drive local sync safeguards (matches scripts/docx_tools.py)
# ---------------------------------------------------------------------------


def find_drive_tmp_dir(path: Path) -> Path | None:
    resolved = path.resolve()
    search_start = resolved if resolved.is_dir() else resolved.parent
    for parent in (search_start, *search_start.parents):
        candidate = parent / ".tmp.drivedownload"
        if candidate.is_dir():
            return candidate
        if parent == ROOT_DIR:
            break
    fallback = ROOT_DIR / "road_to_B1" / ".tmp.drivedownload"
    return fallback if fallback.is_dir() else None


def active_drive_downloads(tmp_dir: Path | None) -> list[Path]:
    if tmp_dir is None or not tmp_dir.is_dir():
        return []
    try:
        return sorted(p for p in tmp_dir.iterdir() if p.name != ".DS_Store")
    except OSError:
        return []


def wait_for_drive_sync(path: Path, timeout_s: float = 15.0, poll_s: float = 0.5) -> bool:
    tmp_dir = find_drive_tmp_dir(path)
    if tmp_dir is None:
        return True
    deadline = time.monotonic() + max(timeout_s, 0.0)
    warned = False
    while True:
        active = active_drive_downloads(tmp_dir)
        if not active:
            return True
        if time.monotonic() >= deadline:
            return False
        if not warned:
            print(
                f"[sync] Waiting for {len(active)} active Google Drive download(s) in {tmp_dir.name}...",
                file=sys.stderr,
            )
            warned = True
        time.sleep(poll_s)


def wait_until_file_stable(path: Path, max_wait_s: float = 3.0, settle_s: float = 0.4) -> None:
    if not path.exists():
        return
    try:
        st = path.stat()
    except OSError:
        return
    if time.time() - st.st_mtime > 5.0:
        return
    deadline = time.monotonic() + max_wait_s
    prev = (st.st_size, st.st_mtime_ns)
    while time.monotonic() < deadline:
        time.sleep(settle_s)
        try:
            st2 = path.stat()
        except OSError:
            return
        cur = (st2.st_size, st2.st_mtime_ns)
        if cur == prev:
            return
        prev = cur


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def format_age(seconds: float) -> str:
    if seconds < 0:
        return "in the future"
    if seconds < 60:
        return f"{int(seconds)}s ago"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        return f"{h}h {m}m ago"
    d = int(seconds // 86400)
    h = int((seconds % 86400) // 3600)
    return f"{d}d {h}h ago"


def format_sync_meta(path: Path) -> str:
    st = path.stat()
    mtime_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    age_str = format_age(time.time() - st.st_mtime)
    resolved = path.resolve()
    rel = resolved.relative_to(ROOT_DIR) if resolved.is_relative_to(ROOT_DIR) else path
    return f"[sync] {rel} | mtime={mtime_str} ({age_str}) | mtime_ns={st.st_mtime_ns} | size={st.st_size}B"


# ---------------------------------------------------------------------------
# OOXML .xlsx Writer (stdlib-only)
# ---------------------------------------------------------------------------


def col_letter(idx_1based: int) -> str:
    out: list[str] = []
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def col_index_from_letters(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="3">
    <numFmt numFmtId="164" formatCode="0%"/>
    <numFmt numFmtId="165" formatCode="#,##0"/>
    <numFmt numFmtId="166" formatCode="0.0"/>
  </numFmts>
  <fonts count="4">
    <font><sz val="10"/><color rgb="FF1F2937"/><name val="Arial"/></font>
    <font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Arial"/></font>
    <font><b/><sz val="10"/><color rgb="FF1F4E79"/><name val="Arial"/></font>
    <font><sz val="10"/><color rgb="FF6B7280"/><name val="Arial"/></font>
  </fonts>
  <fills count="5">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF1F4E79"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFEAF1FB"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF9FAFB"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="3">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFE5E7EB"/></left>
      <right style="thin"><color rgb="FFE5E7EB"/></right>
      <top style="thin"><color rgb="FFE5E7EB"/></top>
      <bottom style="thin"><color rgb="FFE5E7EB"/></bottom>
      <diagonal/>
    </border>
    <border>
      <left style="thin"><color rgb="FFCBD5E1"/></left>
      <right style="thin"><color rgb="FFCBD5E1"/></right>
      <top style="medium"><color rgb="FF1F4E79"/></top>
      <bottom style="thin"><color rgb="FF1F4E79"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
  </cellStyleXfs>
  <cellXfs count="10">
    <!-- 0: Normal text -->
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="left" vertical="center" wrapText="1"/>
    </xf>
    <!-- 1: Header -->
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="left" vertical="center" wrapText="1"/>
    </xf>
    <!-- 2: Percent -->
    <xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="right" vertical="center"/>
    </xf>
    <!-- 3: Integer -->
    <xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="right" vertical="center"/>
    </xf>
    <!-- 4: Decimal -->
    <xf numFmtId="166" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="right" vertical="center"/>
    </xf>
    <!-- 5: Summary text -->
    <xf numFmtId="0" fontId="2" fillId="3" borderId="2" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="left" vertical="center" wrapText="1"/>
    </xf>
    <!-- 6: Summary percent -->
    <xf numFmtId="164" fontId="2" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="right" vertical="center"/>
    </xf>
    <!-- 7: Summary integer -->
    <xf numFmtId="165" fontId="2" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="right" vertical="center"/>
    </xf>
    <!-- 8: Muted / Low-priority text -->
    <xf numFmtId="0" fontId="3" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="left" vertical="center" wrapText="1"/>
    </xf>
    <!-- 9: Bold text (no fill) -->
    <xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="left" vertical="center" wrapText="1"/>
    </xf>
  </cellXfs>
</styleSheet>
"""

STYLE_MAP = {
    "normal": 0,
    "header": 1,
    "percent": 2,
    "int": 3,
    "decimal": 4,
    "summary": 5,
    "summary_percent": 6,
    "summary_int": 7,
    "muted": 8,
    "bold": 9,
}


def cell_xml(ref: str, value: Any, default_style: int = 0) -> str:
    if isinstance(value, dict):
        fmt = value.get("fmt")
        style_name = value.get("style")
        if style_name in STYLE_MAP:
            style_id = STYLE_MAP[style_name]
        elif fmt in STYLE_MAP:
            style_id = STYLE_MAP[fmt]
        else:
            style_id = default_style

        if "f" in value:
            formula = escape(str(value["f"]))
            cached = value.get("v")
            if cached is None:
                return f'<c r="{ref}" s="{style_id}"><f>{formula}</f></c>'
            if isinstance(cached, (int, float)) and not isinstance(cached, bool):
                return f'<c r="{ref}" s="{style_id}"><f>{formula}</f><v>{cached}</v></c>'
            return f'<c r="{ref}" s="{style_id}" t="str"><f>{formula}</f><v>{escape(str(cached))}</v></c>'
        raw = value.get("v")
        return cell_xml(ref, raw, default_style=style_id)

    if value is None or value == "":
        return f'<c r="{ref}" s="{default_style}"/>'
    if isinstance(value, bool):
        return f'<c r="{ref}" s="{default_style}" t="b"><v>{1 if value else 0}</v></c>'
    if isinstance(value, int):
        s = STYLE_MAP["int"] if default_style == 0 else default_style
        return f'<c r="{ref}" s="{s}"><v>{value}</v></c>'
    if isinstance(value, float):
        s = STYLE_MAP["decimal"] if default_style == 0 else default_style
        return f'<c r="{ref}" s="{s}"><v>{value}</v></c>'
    text = escape(str(value))
    return f'<c r="{ref}" s="{default_style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def build_worksheet_xml(sheet: dict[str, Any]) -> str:
    headers: list[Any] = sheet.get("headers", [])
    rows: list[list[Any]] = sheet.get("rows", [])
    freeze_header: bool = sheet.get("freeze_header", True)
    auto_filter: bool = sheet.get("auto_filter", True)
    col_widths: list[float] = sheet.get("col_widths", [])

    num_cols = max([len(headers)] + [len(r) for r in rows] + [1])
    total_rows = (1 if headers else 0) + len(rows)

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
    ]

    if freeze_header and headers:
        parts.append(
            '<sheetViews><sheetView workbookViewId="0">'
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
            "</sheetView></sheetViews>"
        )
    else:
        parts.append('<sheetViews><sheetView workbookViewId="0"/></sheetViews>')

    parts.append('<sheetFormatPr defaultRowHeight="20"/>')

    if col_widths:
        cols_xml = ['<cols>']
        for idx, width in enumerate(col_widths, start=1):
            cols_xml.append(
                f'<col min="{idx}" max="{idx}" width="{width}" customWidth="1"/>'
            )
        cols_xml.append('</cols>')
        parts.append("".join(cols_xml))

    parts.append("<sheetData>")
    row_num = 0
    if headers:
        row_num += 1
        cells = [
            cell_xml(f"{col_letter(c)}{row_num}", val, default_style=STYLE_MAP["header"])
            for c, val in enumerate(headers, start=1)
        ]
        parts.append(f'<row r="{row_num}" ht="26" customHeight="1">{"".join(cells)}</row>')

    for r in rows:
        row_num += 1
        row_style = 0
        if isinstance(r, dict):
            row_style = STYLE_MAP.get(r.get("style", "normal"), 0)
            vals = r.get("cells", [])
        else:
            vals = r
        cells = []
        for c, val in enumerate(vals, start=1):
            cells.append(cell_xml(f"{col_letter(c)}{row_num}", val, default_style=row_style))
        parts.append(f'<row r="{row_num}">{"".join(cells)}</row>')

    parts.append("</sheetData>")

    if auto_filter and headers and total_rows >= 1:
        end_col = col_letter(num_cols)
        parts.append(f'<autoFilter ref="A1:{end_col}{total_rows}"/>')

    parts.append("</worksheet>")
    return "\n".join(parts)


def write_xlsx_from_spec(spec: dict[str, Any], out_path: Path) -> None:
    sheets: list[dict[str, Any]] = spec.get("sheets", [])
    if not sheets:
        raise ValueError("Workbook spec must contain a non-empty 'sheets' list.")

    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '  <Default Extension="xml" ContentType="application/xml"/>',
        '  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    wb_sheets = []
    wb_rels = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
    ]

    for idx, sheet in enumerate(sheets, start=1):
        name = str(sheet.get("name", f"Sheet{idx}"))[:31]
        content_types.append(
            f'  <Override PartName="/xl/worksheets/sheet{idx}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        wb_sheets.append(
            f'    <sheet name="{escape(name)}" sheetId="{idx}" r:id="rId{idx}"/>'
        )
        wb_rels.append(
            f'  <Relationship Id="rId{idx}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{idx}.xml"/>'
        )

    style_rid = len(sheets) + 1
    wb_rels.append(
        f'  <Relationship Id="rId{style_rid}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
    )
    wb_rels.append("</Relationships>")
    content_types.append("</Types>")

    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
"""

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<workbook xmlns="{S_NS}" xmlns:r="{R_NS}">\n'
        "  <sheets>\n"
        + "\n".join(wb_sheets)
        + "\n  </sheets>\n"
        "</workbook>\n"
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{out_path.name}.", suffix=".tmp", dir=str(out_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        os.close(fd)
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", "\n".join(content_types))
            zf.writestr("_rels/.rels", root_rels)
            zf.writestr("xl/workbook.xml", workbook_xml)
            zf.writestr("xl/_rels/workbook.xml.rels", "\n".join(wb_rels))
            zf.writestr("xl/styles.xml", STYLES_XML)
            for idx, sheet in enumerate(sheets, start=1):
                zf.writestr(f"xl/worksheets/sheet{idx}.xml", build_worksheet_xml(sheet))
        os.replace(tmp_path, out_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# OOXML .xlsx Reader (handles inlineStr, sharedStrings, numbers, formulas)
# ---------------------------------------------------------------------------


MAX_ZIP_MEMBER_BYTES = 20 * 1024 * 1024


def _safe_zip_read(zf: zipfile.ZipFile, member: str, max_bytes: int = MAX_ZIP_MEMBER_BYTES) -> bytes:
    info = zf.getinfo(member)
    if info.file_size > max_bytes:
        raise ValueError(f"Zip member '{member}' exceeds maximum allowed size ({max_bytes} bytes)")
    with zf.open(info, "r") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Zip member '{member}' exceeded decompressed size limit ({max_bytes} bytes)")
    return data


def parse_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(_safe_zip_read(zf, "xl/sharedStrings.xml"))
    strings: list[str] = []
    for si in root.findall(f"{{{S_NS}}}si"):
        texts = [t.text or "" for t in si.iter(f"{{{S_NS}}}t")]
        strings.append("".join(texts))
    return strings


def read_xlsx(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path, "r") as zf:
        shared = parse_shared_strings(zf)
        wb_root = ET.fromstring(_safe_zip_read(zf, "xl/workbook.xml"))
        rels_root = ET.fromstring(_safe_zip_read(zf, "xl/_rels/workbook.xml.rels"))

        rid_to_target: dict[str, str] = {}
        for rel in rels_root.findall(f"{{{PKG_REL_NS}}}Relationship"):
            rid = rel.attrib.get("Id", "")
            target = rel.attrib.get("Target", "")
            if rid and target:
                rid_to_target[rid] = target

        sheets_out: list[dict[str, Any]] = []
        sheets_el = wb_root.find(f"{{{S_NS}}}sheets")
        if sheets_el is None:
            return {"sheets": []}

        for sheet_el in sheets_el.findall(f"{{{S_NS}}}sheet"):
            name = sheet_el.attrib.get("name", "Sheet")
            rid = sheet_el.attrib.get(f"{{{R_NS}}}id", "")
            target = rid_to_target.get(rid, "")
            if not target:
                continue
            xml_path = target.lstrip("/")
            if not xml_path.startswith("xl/"):
                xml_path = f"xl/{xml_path}"
            if xml_path not in zf.namelist():
                continue

            ws_root = ET.fromstring(_safe_zip_read(zf, xml_path))
            sheet_data = ws_root.find(f"{{{S_NS}}}sheetData")
            parsed_rows: list[list[Any]] = []
            max_cols = 0

            if sheet_data is not None:
                for row_el in sheet_data.findall(f"{{{S_NS}}}row"):
                    row_cells: dict[int, Any] = {}
                    auto_col = 1
                    for c_el in row_el.findall(f"{{{S_NS}}}c"):
                        ref = c_el.attrib.get("r", "")
                        m = COL_REF_RE.match(ref)
                        col_idx = col_index_from_letters(m.group(1)) if m else auto_col
                        auto_col = col_idx + 1

                        ctype = c_el.attrib.get("t", "")
                        f_el = c_el.find(f"{{{S_NS}}}f")
                        v_el = c_el.find(f"{{{S_NS}}}v")
                        val: Any = ""

                        if ctype == "inlineStr":
                            is_el = c_el.find(f"{{{S_NS}}}is")
                            if is_el is not None:
                                val = "".join(t.text or "" for t in is_el.iter(f"{{{S_NS}}}t"))
                        elif ctype == "s" and v_el is not None and v_el.text is not None:
                            sidx = int(v_el.text)
                            val = shared[sidx] if 0 <= sidx < len(shared) else ""
                        elif ctype == "b" and v_el is not None:
                            val = v_el.text == "1"
                        elif ctype == "str" and v_el is not None:
                            val = v_el.text or ""
                        elif v_el is not None and v_el.text is not None:
                            raw = v_el.text
                            try:
                                num = float(raw)
                                val = int(num) if num.is_integer() and "." not in raw else num
                            except ValueError:
                                val = raw
                        elif f_el is not None and f_el.text:
                            val = f"={f_el.text}"

                        row_cells[col_idx] = val
                        if col_idx > max_cols:
                            max_cols = col_idx

                    if row_cells:
                        row_list = [row_cells.get(i, "") for i in range(1, max_cols + 1)]
                        parsed_rows.append(row_list)

            # Pad rows to uniform width
            for r in parsed_rows:
                if len(r) < max_cols:
                    r.extend([""] * (max_cols - len(r)))

            headers = parsed_rows[0] if parsed_rows else []
            data_rows = parsed_rows[1:] if len(parsed_rows) > 1 else []
            sheets_out.append({"name": name, "headers": headers, "rows": data_rows})

    return {"sheets": sheets_out}


def format_cell_display(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float):
        if 0.0 <= val <= 1.0:
            return f"{val:.3f}".rstrip("0").rstrip(".")
        return f"{val:.2f}".rstrip("0").rstrip(".")
    return str(val).replace("|", "\\|").replace("\n", " ")


def render_markdown(workbook: dict[str, Any], sheet_filter: str | None = None) -> str:
    blocks: list[str] = []
    for sheet in workbook.get("sheets", []):
        name = sheet["name"]
        if sheet_filter and name.lower() != sheet_filter.lower():
            continue
        blocks.append(f"## {name}")
        headers = sheet.get("headers", [])
        rows = sheet.get("rows", [])
        if not headers:
            blocks.append("_(empty sheet)_")
            continue
        blocks.append("| " + " | ".join(format_cell_display(h) for h in headers) + " |")
        blocks.append("| " + " | ".join("---" for _ in headers) + " |")
        for r in rows:
            blocks.append("| " + " | ".join(format_cell_display(c) for c in r) + " |")
        blocks.append("")
    return "\n".join(blocks).rstrip()


# ---------------------------------------------------------------------------
# CLI Commands
# ---------------------------------------------------------------------------


def cmd_write(args: argparse.Namespace) -> int:
    if args.input:
        raw_text = Path(args.input).read_text(encoding="utf-8")
    else:
        raw_text = sys.stdin.read()

    if not raw_text.strip():
        print("Error: empty JSON input.", file=sys.stderr)
        return 1

    spec = json.loads(raw_text)
    out_path = Path(args.output)

    if not wait_for_drive_sync(out_path, timeout_s=args.wait_timeout):
        msg = (
            f"Google Drive still has active downloads in .tmp.drivedownload after {args.wait_timeout}s."
        )
        if not args.force:
            print(f"Error: {msg} Retry shortly or pass --force.", file=sys.stderr)
            return 2
        print(f"[sync] Warning: {msg} Proceeding because --force was set.", file=sys.stderr)

    wait_until_file_stable(out_path)

    if args.if_unchanged is not None:
        expected = args.if_unchanged.strip()
        if expected.lower() == "absent":
            if out_path.exists():
                print(
                    f"Sync conflict: {out_path} already exists (expected absent). "
                    f"Current state: {format_sync_meta(out_path)}",
                    file=sys.stderr,
                )
                return 2
        elif not out_path.exists():
            print(
                f"Sync conflict: {out_path} does not exist (expected {expected}).",
                file=sys.stderr,
            )
            return 2
        elif expected.startswith("sha256:"):
            actual_hash = file_sha256(out_path)
            if actual_hash != expected.split(":", 1)[1]:
                print(
                    f"Sync conflict: {out_path} changed on disk (sha256 mismatch). "
                    f"Re-read before writing. {format_sync_meta(out_path)}",
                    file=sys.stderr,
                )
                return 2
        else:
            actual_ns = str(out_path.stat().st_mtime_ns)
            if actual_ns != expected:
                print(
                    f"Sync conflict: {out_path} changed on disk "
                    f"(expected mtime_ns={expected}, got {actual_ns}). "
                    f"Re-read before writing. {format_sync_meta(out_path)}",
                    file=sys.stderr,
                )
                return 2

    write_xlsx_from_spec(spec, out_path)
    st = out_path.stat()
    mtime_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    resolved = out_path.resolve()
    rel = resolved.relative_to(ROOT_DIR) if resolved.is_relative_to(ROOT_DIR) else out_path
    print(f"Wrote {rel} (mtime={mtime_str}, mtime_ns={st.st_mtime_ns})")
    if out_path.name.lower() == "qmatrix.xlsx":
        tj = export_tracker_json(out_path)
        tj_rel = tj.resolve().relative_to(ROOT_DIR) if tj.resolve().is_relative_to(ROOT_DIR) else tj
        print(f"Synced PWA tracker JSON: {tj_rel}")
    return 0


def export_tracker_json(xlsx_path: Path, out_json: Path | None = None) -> Path:
    """Export a lightweight PWA-friendly tracker.json companion next to qmatrix.xlsx."""
    wb = read_xlsx(xlsx_path)
    by_key: dict[str, dict[str, Any]] = {}
    for s in wb.get("sheets", []):
        name = s.get("name", "")
        low = name.lower()
        if "tier 1" in low or "active" in low:
            by_key["active"] = s
        elif "trend" in low or "matrix" in low:
            by_key["trend"] = s
        elif "tier 2" in low or "roadmap" in low:
            by_key["roadmap"] = s
        elif "audit" in low:
            by_key["audit"] = s
    payload = {
        "version": 1,
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "source": xlsx_path.name,
        "sheets": by_key,
    }
    target = out_json if out_json is not None else (xlsx_path.parent / "tracker.json")
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target


def cmd_export_json(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        print(f"Error: {path} not found", file=sys.stderr)
        return 1
    out = Path(args.out) if args.out else None
    written = export_tracker_json(path, out)
    rel = written.resolve().relative_to(ROOT_DIR) if written.resolve().is_relative_to(ROOT_DIR) else written
    print(f"Exported {rel} ({written.stat().st_size} B)")
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not wait_for_drive_sync(path, timeout_s=args.wait_timeout):
        print(
            f"[sync] Warning: Google Drive still downloading after {args.wait_timeout}s; reading current local file.",
            file=sys.stderr,
        )
    if not path.exists():
        print(f"Error: {path} not found", file=sys.stderr)
        return 1
    wait_until_file_stable(path)
    if not args.quiet:
        print(format_sync_meta(path), file=sys.stderr)

    wb = read_xlsx(path)
    if args.json:
        if args.sheet:
            wb = {
                "sheets": [
                    s for s in wb["sheets"] if s["name"].lower() == args.sheet.lower()
                ]
            }
        print(json.dumps(wb, indent=2, ensure_ascii=False))
    else:
        print(render_markdown(wb, sheet_filter=args.sheet))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    target = Path(args.path)
    if not target.exists():
        print(f"Error: {target} not found", file=sys.stderr)
        return 1

    tmp_dir = find_drive_tmp_dir(target)
    active = active_drive_downloads(tmp_dir)
    if tmp_dir is None:
        print("Drive staging: not detected (no .tmp.drivedownload folder found)")
    elif active:
        print(f"Drive staging ({tmp_dir}): ACTIVE ({len(active)} file(s) downloading)")
        for item in active:
            print(f"  - {item.name}")
    else:
        print(f"Drive staging ({tmp_dir}): idle")

    files = [target] if target.is_file() else sorted(
        target.rglob("*.xlsx"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for f in files:
        if ".tmp." in str(f):
            continue
        print(format_sync_meta(f))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write/read Google-Sheets-friendly .xlsx files with Google Drive sync guards."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_write = sub.add_parser("write", help="Write a .xlsx workbook from JSON stdin or --input.")
    p_write.add_argument("output", help="Destination .xlsx file path")
    p_write.add_argument("--input", "-i", help="Optional JSON input file (defaults to stdin)")
    p_write.add_argument(
        "--if-unchanged",
        help="Abort with exit code 2 if file changed since read: pass <mtime_ns>, sha256:<hex>, or 'absent'.",
    )
    p_write.add_argument(
        "--wait-timeout",
        type=float,
        default=15.0,
        help="Seconds to wait for active Google Drive downloads (default: 15).",
    )
    p_write.add_argument(
        "--force",
        action="store_true",
        help="Proceed with write even if Google Drive downloads are still active after timeout.",
    )
    p_write.set_defaults(func=cmd_write)

    p_read = sub.add_parser("read", help="Read a .xlsx workbook as Markdown tables or --json.")
    p_read.add_argument("file", help="Path to .xlsx file")
    p_read.add_argument("--json", action="store_true", help="Output structured JSON instead of Markdown")
    p_read.add_argument("--sheet", help="Filter to a single sheet name")
    p_read.add_argument(
        "--wait-timeout",
        type=float,
        default=15.0,
        help="Seconds to wait for active Google Drive downloads (default: 15).",
    )
    p_read.add_argument("-q", "--quiet", action="store_true", help="Suppress [sync] metadata line on stderr")
    p_read.set_defaults(func=cmd_read)

    p_check = sub.add_parser("check", help="Check Google Drive staging activity and .xlsx sync timestamps.")
    p_check.add_argument("path", nargs="?", default="road_to_B1", help="File or directory to check")
    p_check.set_defaults(func=cmd_check)

    p_exp = sub.add_parser("export-json", help="Export a lightweight PWA tracker.json next to qmatrix.xlsx.")
    p_exp.add_argument("file", help="Path to qmatrix.xlsx")
    p_exp.add_argument("--out", help="Optional output path (default: <xlsx_dir>/tracker.json)")
    p_exp.set_defaults(func=cmd_export_json)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
