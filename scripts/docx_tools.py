#!/usr/bin/env python3
"""Create and read Google-Docs-friendly .docx files (notes, exercises, prompts).

Zero external dependencies (Python 3 stdlib only).
Converts Markdown input (from stdin or --input) directly into formatted .docx
without keeping .md files around. Any <details>/<summary> Answer Key block is
rendered in invisible white text on a separate page for agent-assisted grading.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

ROOT_DIR = Path(__file__).resolve().parent.parent
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

DOC_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""

STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>
        <w:sz w:val="22"/>
        <w:szCs w:val="22"/>
        <w:color w:val="222222"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:spacing w:after="120" w:line="276" w:lineRule="auto"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:qFormat/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="120" w:after="180"/>
      <w:pBdr>
        <w:bottom w:val="single" w:sz="8" w:space="6" w:color="1F4E79"/>
      </w:pBdr>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:color w:val="1F4E79"/>
      <w:sz w:val="34"/>
      <w:szCs w:val="34"/>
    </w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="260" w:after="100"/>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:color w:val="2E75B6"/>
      <w:sz w:val="26"/>
      <w:szCs w:val="26"/>
    </w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="180" w:after="80"/>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:color w:val="333333"/>
      <w:sz w:val="23"/>
      <w:szCs w:val="23"/>
    </w:rPr>
  </w:style>
</w:styles>
"""

STYLES_XML_PRINT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>
        <w:sz w:val="18"/>
        <w:szCs w:val="18"/>
        <w:color w:val="111111"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:spacing w:after="30" w:line="216" w:lineRule="auto"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:qFormat/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="20" w:after="50"/>
      <w:pBdr>
        <w:bottom w:val="single" w:sz="6" w:space="3" w:color="333333"/>
      </w:pBdr>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:color w:val="000000"/>
      <w:sz w:val="24"/>
      <w:szCs w:val="24"/>
    </w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="90" w:after="25"/>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:color w:val="000000"/>
      <w:sz w:val="19"/>
      <w:szCs w:val="19"/>
    </w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="60" w:after="20"/>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:color w:val="111111"/>
      <w:sz w:val="18"/>
      <w:szCs w:val="18"/>
    </w:rPr>
  </w:style>
</w:styles>
"""

INLINE_TOKEN_RE = re.compile(
    r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))"
)


def make_run(
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    code: bool = False,
    color: str | None = None,
    hidden_white: bool = False,
    print_friendly: bool = False,
) -> str:
    if not text:
        return ""
    rpr_parts: list[str] = []
    if bold:
        rpr_parts.append("<w:b/>")
    if italic:
        rpr_parts.append("<w:i/>")
    if hidden_white:
        rpr_parts.append('<w:color w:val="FFFFFF"/>')
        rpr_parts.append('<w:sz w:val="16"/>')
        rpr_parts.append('<w:szCs w:val="16"/>')
    elif code:
        rpr_parts.append('<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/>')
        if print_friendly:
            rpr_parts.append('<w:color w:val="111111"/>')
        else:
            rpr_parts.append('<w:color w:val="1B4F72"/>')
            rpr_parts.append('<w:shd w:val="clear" w:color="auto" w:fill="EEF4FA"/>')
    elif color:
        rpr_parts.append(f'<w:color w:val="{"111111" if print_friendly else color}"/>')

    rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>" if rpr_parts else ""
    safe = escape(text)
    return f'<w:r>{rpr}<w:t xml:space="preserve">{safe}</w:t></w:r>'


def inline_md_to_runs(
    text: str,
    *,
    base_bold: bool = False,
    base_italic: bool = False,
    hidden_white: bool = False,
    print_friendly: bool = False,
) -> str:
    """Convert inline markdown (**bold**, *italic*, `code`, [label](url)) to OOXML runs."""
    runs: list[str] = []
    pos = 0
    for match in INLINE_TOKEN_RE.finditer(text):
        if match.start() > pos:
            runs.append(
                make_run(
                    text[pos : match.start()],
                    bold=base_bold,
                    italic=base_italic,
                    hidden_white=hidden_white,
                    print_friendly=print_friendly,
                )
            )
        token = match.group(0)
        if token.startswith("**") and token.endswith("**"):
            runs.append(
                inline_md_to_runs(
                    token[2:-2],
                    base_bold=True,
                    base_italic=base_italic,
                    hidden_white=hidden_white,
                    print_friendly=print_friendly,
                )
            )
        elif token.startswith("*") and token.endswith("*"):
            runs.append(
                inline_md_to_runs(
                    token[1:-1],
                    base_bold=base_bold,
                    base_italic=True,
                    hidden_white=hidden_white,
                    print_friendly=print_friendly,
                )
            )
        elif token.startswith("`") and token.endswith("`"):
            runs.append(
                make_run(
                    token[1:-1],
                    bold=base_bold,
                    italic=base_italic,
                    code=not hidden_white,
                    hidden_white=hidden_white,
                    print_friendly=print_friendly,
                )
            )
        elif token.startswith("[") and "](" in token:
            label = token[1 : token.index("](")]
            runs.append(
                make_run(
                    label,
                    bold=base_bold,
                    italic=base_italic,
                    hidden_white=hidden_white,
                    print_friendly=print_friendly,
                )
            )
        pos = match.end()
    if pos < len(text):
        runs.append(
            make_run(
                text[pos:],
                bold=base_bold,
                italic=base_italic,
                hidden_white=hidden_white,
                print_friendly=print_friendly,
            )
        )
    return "".join(runs)


def make_paragraph(
    runs_xml: str,
    *,
    style: str | None = None,
    indent_left: int = 0,
    space_before: int | None = None,
    space_after: int | None = None,
    page_break_before: bool = False,
    bottom_border: bool = False,
    left_accent: bool = False,
    print_friendly: bool = False,
) -> str:
    ppr_parts: list[str] = []
    if style:
        ppr_parts.append(f'<w:pStyle w:val="{style}"/>')
    if page_break_before:
        ppr_parts.append("<w:pageBreakBefore/>")
    if indent_left:
        ppr_parts.append(f'<w:ind w:left="{indent_left}"/>')
    if space_before is not None or space_after is not None:
        attrs = []
        if space_before is not None:
            attrs.append(f'w:before="{space_before}"')
        if space_after is not None:
            attrs.append(f'w:after="{space_after}"')
        ppr_parts.append(f"<w:spacing {' '.join(attrs)}/>")
    if bottom_border:
        ppr_parts.append(
            '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="4" w:color="CCCCCC"/></w:pBdr>'
        )
    if left_accent:
        if print_friendly:
            ppr_parts.append(
                '<w:pBdr><w:left w:val="single" w:sz="6" w:space="6" w:color="888888"/></w:pBdr>'
            )
        else:
            ppr_parts.append(
                '<w:pBdr><w:left w:val="single" w:sz="12" w:space="8" w:color="2E75B6"/></w:pBdr>'
            )
            ppr_parts.append('<w:shd w:val="clear" w:color="auto" w:fill="F4F8FC"/>')
    ppr = f"<w:pPr>{''.join(ppr_parts)}</w:pPr>" if ppr_parts else ""
    return f"<w:p>{ppr}{runs_xml}</w:p>"


def _strip_md_for_width(text: str) -> str:
    return re.sub(r"[*_`]", "", text).strip()


def _compute_col_widths(rows: list[list[str]], total_width: int) -> list[int]:
    """Compute proportional column widths (in dxa) so narrow index columns stay compact."""
    num_cols = max(len(r) for r in rows)
    if num_cols == 1:
        return [total_width]
    weights: list[float] = []
    for c_idx in range(num_cols):
        hdr = _strip_md_for_width(rows[0][c_idx]) if c_idx < len(rows[0]) else ""
        body_vals = [_strip_md_for_width(r[c_idx]) for r in rows[1:] if c_idx < len(r)]
        max_body = max((len(v) for v in body_vals), default=0)
        # Treat blank write-in columns (empty or punctuation-only like "/") as wide answer columns
        is_blank_col = bool(body_vals) and all(re.fullmatch(r"[\s/_.-]*", v) for v in body_vals)
        if is_blank_col:
            w = max(24.0, float(len(hdr)) + 4.0)
        elif max(len(hdr), max_body) <= 4:
            # Tiny index / number column (e.g., "Nr", "1".."50")
            w = 4.5
        else:
            w = max(8.0, min(36.0, float(max(len(hdr), max_body)) + 2.0))
        weights.append(w)

    total_w = sum(weights) or 1.0
    min_col = 520
    widths = [max(min_col, int(round(total_width * (w / total_w)))) for w in weights]
    diff = total_width - sum(widths)
    if diff != 0:
        widest = max(range(num_cols), key=lambda idx: widths[idx])
        widths[widest] = max(min_col, widths[widest] + diff)
    return widths


def make_table(rows: list[list[str]], *, print_friendly: bool = False) -> str:
    if not rows:
        return ""
    num_cols = max(len(r) for r in rows)
    total_width = 10440 if print_friendly else 9360
    col_widths = _compute_col_widths(rows, total_width)

    grid_xml = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)
    outer_color = "888888" if print_friendly else "CCCCCC"
    inner_color = "BBBBBB" if print_friendly else "DDDDDD"
    pad_v = "32" if print_friendly else "80"
    pad_h = "72" if print_friendly else "120"
    tbl_pr = (
        "<w:tblPr>"
        f'<w:tblW w:w="{total_width}" w:type="dxa"/>'
        "<w:tblBorders>"
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{outer_color}"/>'
        f'<w:left w:val="single" w:sz="4" w:space="0" w:color="{outer_color}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{outer_color}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{outer_color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
        "</w:tblBorders>"
        "<w:tblCellMar>"
        f'<w:top w:w="{pad_v}" w:type="dxa"/>'
        f'<w:left w:w="{pad_h}" w:type="dxa"/>'
        f'<w:bottom w:w="{pad_v}" w:type="dxa"/>'
        f'<w:right w:w="{pad_h}" w:type="dxa"/>'
        "</w:tblCellMar>"
        "</w:tblPr>"
    )

    tr_xml_list: list[str] = []
    for r_idx, row in enumerate(rows):
        is_header = r_idx == 0
        cells_xml: list[str] = []
        for c_idx in range(num_cols):
            cell_text = row[c_idx] if c_idx < len(row) else ""
            if is_header:
                if print_friendly:
                    shd = '<w:tcBorders><w:bottom w:val="single" w:sz="8" w:space="0" w:color="444444"/></w:tcBorders>'
                else:
                    shd = '<w:shd w:val="clear" w:color="auto" w:fill="E8F0FE"/>'
            else:
                shd = ""
            tc_pr = f'<w:tcPr><w:tcW w:w="{col_widths[c_idx]}" w:type="dxa"/>{shd}</w:tcPr>'
            runs = inline_md_to_runs(cell_text, base_bold=is_header, print_friendly=print_friendly)
            para = make_paragraph(runs, space_before=0, space_after=0 if print_friendly else 40)
            cells_xml.append(f"<w:tc>{tc_pr}{para}</w:tc>")
        if is_header:
            tr_pr = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>"
        elif print_friendly:
            tr_pr = '<w:trPr><w:cantSplit/><w:trHeight w:val="260" w:hRule="atLeast"/></w:trPr>'
        else:
            tr_pr = ""
        tr_xml_list.append(f"<w:tr>{tr_pr}{''.join(cells_xml)}</w:tr>")

    return f"<w:tbl>{tbl_pr}<w:tblGrid>{grid_xml}</w:tblGrid>{''.join(tr_xml_list)}</w:tbl>"


def is_table_separator(line: str) -> bool:
    stripped = line.strip().strip("|").strip()
    if not stripped:
        return False
    parts = [p.strip() for p in stripped.split("|")]
    return all(bool(re.fullmatch(r":?-{3,}:?", p)) for p in parts)


def split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [c.strip() for c in stripped.split("|")]


def markdown_to_document_xml(md_text: str, *, print_friendly: bool = False) -> str:
    lines = md_text.splitlines()
    blocks: list[str] = []
    i = 0
    in_answer_key = False

    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        # Handle <details> / <summary> -> render Answer Key in invisible white text on a new page
        if stripped.startswith("<details"):
            in_answer_key = True
            i += 1
            continue
        if stripped == "</details>":
            in_answer_key = False
            i += 1
            continue
        if stripped.startswith("<summary"):
            in_answer_key = True
            clean_title = re.sub(r"<[^>]+>", "", stripped).strip()
            clean_title = re.sub(r"\s*\(click to reveal\)\s*", "", clean_title, flags=re.IGNORECASE)
            blocks.append(
                make_paragraph(
                    inline_md_to_runs(clean_title or "Answer Key", base_bold=True, hidden_white=True),
                    page_break_before=True,
                    space_before=0,
                    space_after=60,
                )
            )
            i += 1
            continue

        # Horizontal rule
        if re.fullmatch(r"-{3,}|\*{3,}", stripped):
            if not in_answer_key:
                blocks.append(make_paragraph("", space_before=60, space_after=120, bottom_border=True))
            i += 1
            continue

        # Blockquote (e.g., "> Tip: ...")
        if stripped.startswith(">") and not in_answer_key:
            quote_text = stripped.lstrip(">").strip()
            blocks.append(
                make_paragraph(
                    inline_md_to_runs(quote_text, print_friendly=print_friendly),
                    indent_left=200 if print_friendly else 320,
                    space_before=30 if print_friendly else 60,
                    space_after=50 if print_friendly else 100,
                    left_accent=True,
                    print_friendly=print_friendly,
                )
            )
            i += 1
            continue

        # Headings (H1–H4)
        heading_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading_match:
            level = min(3, len(heading_match.group(1)))
            content = heading_match.group(2).strip()
            if in_answer_key:
                blocks.append(
                    make_paragraph(
                        inline_md_to_runs(content, base_bold=True, hidden_white=True),
                        space_before=80,
                        space_after=40,
                    )
                )
            else:
                blocks.append(
                    make_paragraph(
                        inline_md_to_runs(content),
                        style=f"Heading{level}",
                    )
                )
            i += 1
            continue

        # Tables
        if stripped.startswith("|") and i + 1 < len(lines) and is_table_separator(lines[i + 1]):
            table_rows = [split_table_row(stripped)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_rows.append(split_table_row(lines[i]))
                i += 1
            blocks.append(make_table(table_rows, print_friendly=print_friendly))
            if not print_friendly:
                blocks.append(make_paragraph("", space_before=0, space_after=80))
            continue

        # Numbered list item
        num_match = re.match(r"^(\d+\.)\s+(.*)$", stripped)
        if num_match:
            num_label = num_match.group(1)
            item_text = num_match.group(2)
            runs = make_run(
                f"{num_label} ", bold=True, hidden_white=in_answer_key
            ) + inline_md_to_runs(item_text, hidden_white=in_answer_key)
            blocks.append(
                make_paragraph(
                    runs,
                    indent_left=320,
                    space_before=20 if in_answer_key else 40,
                    space_after=40 if in_answer_key else 100,
                )
            )
            i += 1
            while i < len(lines) and lines[i].startswith("   ") and lines[i].strip():
                cont = lines[i].strip()
                sub_bullet = re.match(r"^[-*]\s+(.*)$", cont)
                if sub_bullet:
                    cont_runs = make_run(
                        "◦  ",
                        bold=True,
                        color=None if in_answer_key else "2E75B6",
                        hidden_white=in_answer_key,
                    ) + inline_md_to_runs(sub_bullet.group(1), hidden_white=in_answer_key)
                else:
                    cont_runs = inline_md_to_runs(cont, hidden_white=in_answer_key)
                blocks.append(
                    make_paragraph(
                        cont_runs,
                        indent_left=640,
                        space_before=0,
                        space_after=40 if in_answer_key else 100,
                    )
                )
                i += 1
            continue

        # Bullet list item (including nested indented bullets)
        bullet_match = re.match(r"^(\s*)[-*]\s+(.*)$", raw)
        if bullet_match:
            indent_spaces = len(bullet_match.group(1))
            is_sub = indent_spaces >= 2
            bullet_char = "◦  " if is_sub else "•  "
            indent_val = 640 if is_sub else 360
            runs = make_run(
                bullet_char,
                bold=True,
                color=None if in_answer_key else "2E75B6",
                hidden_white=in_answer_key,
            ) + inline_md_to_runs(bullet_match.group(2).strip(), hidden_white=in_answer_key)
            blocks.append(
                make_paragraph(
                    runs,
                    indent_left=indent_val,
                    space_before=20,
                    space_after=40 if in_answer_key else 80,
                )
            )
            i += 1
            continue

        # Regular paragraph
        blocks.append(
            make_paragraph(
                inline_md_to_runs(stripped, hidden_white=in_answer_key, print_friendly=print_friendly),
                space_after=40 if in_answer_key else (30 if print_friendly else None),
            )
        )
        i += 1

    body = "\n".join(blocks)
    margin = "720" if print_friendly else "1080"
    sect_pr = (
        "<w:sectPr>"
        '<w:pgSz w:w="12240" w:h="15840"/>'
        f'<w:pgMar w:top="{margin}" w:right="{margin}" w:bottom="{margin}" w:left="{margin}" '
        'w:header="540" w:footer="540" w:gutter="0"/>'
        "</w:sectPr>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">\n'
        f"  <w:body>\n{body}\n{sect_pr}\n  </w:body>\n"
        "</w:document>\n"
    )


def find_drive_tmp_dir(target: Path) -> Path | None:
    """Locate Google Drive for Desktop's .tmp.drivedownload folder for a path."""
    resolved = target.resolve()
    start = resolved if resolved.is_dir() else resolved.parent
    for parent in (start, *start.parents):
        candidate = parent / ".tmp.drivedownload"
        if candidate.is_dir():
            return candidate
        if parent == ROOT_DIR:
            break
    fallback = ROOT_DIR / "road_to_B1" / ".tmp.drivedownload"
    if fallback.is_dir() and resolved.is_relative_to(fallback.parent):
        return fallback
    return None


def active_drive_downloads(tmp_dir: Path) -> list[str]:
    """Return active staging entries inside .tmp.drivedownload (ignoring .DS_Store)."""
    try:
        return sorted(
            p.name
            for p in tmp_dir.iterdir()
            if p.name not in {".DS_Store", "Icon\r"}
        )
    except OSError:
        return []


def wait_for_drive_sync(target: Path, timeout: float = 15.0, poll: float = 0.5) -> bool:
    """Wait until Google Drive for Desktop finishes any active download in .tmp.drivedownload."""
    tmp_dir = find_drive_tmp_dir(target)
    if tmp_dir is None:
        return True

    active = active_drive_downloads(tmp_dir)
    if not active:
        return True

    if timeout <= 0:
        print(
            f"[sync] Warning: Google Drive download active ({len(active)} item(s) in {tmp_dir.name}).",
            file=sys.stderr,
        )
        return False

    print(
        f"[sync] Waiting up to {timeout:.0f}s for Google Drive download "
        f"({len(active)} item(s) in {tmp_dir.name})...",
        file=sys.stderr,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(poll)
        active = active_drive_downloads(tmp_dir)
        if not active:
            print("[sync] Google Drive download finished.", file=sys.stderr)
            return True

    print(
        f"[sync] Warning: Google Drive download still active after {timeout:.0f}s "
        f"({len(active)} item(s) in {tmp_dir.name}).",
        file=sys.stderr,
    )
    return False


def wait_until_file_stable(path: Path, window: float = 0.25, max_wait: float = 3.0) -> None:
    """If a file was modified within the last few seconds, ensure size/mtime stopped changing."""
    if not path.exists():
        return
    st = path.stat()
    if (time.time() - st.st_mtime) > 5.0:
        return
    deadline = time.monotonic() + max_wait
    prev = (st.st_size, st.st_mtime_ns)
    while time.monotonic() < deadline:
        time.sleep(window)
        if not path.exists():
            return
        cur_st = path.stat()
        cur = (cur_st.st_size, cur_st.st_mtime_ns)
        if cur == prev:
            return
        prev = cur


def format_age(mtime_sec: float) -> str:
    delta = max(0, int(time.time() - mtime_sec))
    if delta < 60:
        return f"{delta}s ago"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        hours = delta // 3600
        mins = (delta % 3600) // 60
        return f"{hours}h {mins}m ago"
    days = delta // 86400
    hours = (delta % 86400) // 3600
    return f"{days}d {hours}h ago"


def file_sha256_prefix(path: Path, length: int = 12) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:length]


def format_sync_meta(path: Path) -> str:
    st = path.stat()
    mtime_str = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    resolved = path.resolve()
    rel = resolved.relative_to(ROOT_DIR) if resolved.is_relative_to(ROOT_DIR) else path
    return (
        f"[sync] {rel} | mtime={mtime_str} ({format_age(st.st_mtime)}) "
        f"| mtime_ns={st.st_mtime_ns} | size={st.st_size}B"
    )


def verify_unchanged(path: Path, expected: str) -> tuple[bool, str]:
    """Check whether path still matches an expected mtime_ns, sha256 prefix, or 'absent'."""
    token = expected.strip()
    if token.lower() == "absent":
        if not path.exists():
            return True, ""
        st = path.stat()
        return False, f"expected file to be absent, but it exists (mtime_ns={st.st_mtime_ns})"

    if not path.exists():
        return False, f"expected mtime_ns/hash {token}, but file does not exist"

    st = path.stat()
    if token.startswith("sha256:"):
        want = token.split(":", 1)[1].lower()
        actual = file_sha256_prefix(path, length=max(len(want), 12))
        if actual.startswith(want):
            return True, ""
        return False, f"sha256 mismatch (expected {want}, current {actual[:12]})"

    if token.isdigit():
        if str(st.st_mtime_ns) == token:
            return True, ""
        mtime_str = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        return (
            False,
            f"file changed on disk (expected mtime_ns={token}, "
            f"current mtime_ns={st.st_mtime_ns} / {mtime_str})",
        )

    return False, f"invalid --if-unchanged token '{token}' (use mtime_ns, sha256:<hex>, or 'absent')"


def write_docx_from_md_text(
    md_text: str,
    out_path: Path,
    if_unchanged: str | None = None,
    *,
    print_friendly: bool = False,
) -> Path:
    doc_xml = markdown_to_document_xml(md_text, print_friendly=print_friendly)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if if_unchanged is not None:
        ok, reason = verify_unchanged(out_path, if_unchanged)
        if not ok:
            raise RuntimeError(f"Conflict check failed for {out_path}: {reason}")

    fd, tmp_name = tempfile.mkstemp(
        dir=out_path.parent,
        prefix=".docx_tools_",
        suffix=".tmp",
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
            zf.writestr("_rels/.rels", RELS_XML)
            zf.writestr("word/_rels/document.xml.rels", DOC_RELS_XML)
            zf.writestr("word/styles.xml", STYLES_XML_PRINT if print_friendly else STYLES_XML)
            zf.writestr("word/document.xml", doc_xml)

        if if_unchanged is not None:
            ok, reason = verify_unchanged(out_path, if_unchanged)
            if not ok:
                raise RuntimeError(f"Conflict check failed before replace for {out_path}: {reason}")

        os.replace(tmp_path, out_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return out_path


MAX_DOCX_XML_BYTES = 20 * 1024 * 1024


def read_docx(docx_path: Path) -> str:
    """Extract readable plain text (paragraphs and tables) from a .docx file."""
    with zipfile.ZipFile(docx_path, "r") as zf:
        info = zf.getinfo("word/document.xml")
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise ValueError(f"word/document.xml exceeds maximum allowed size ({MAX_DOCX_XML_BYTES} bytes)")
        with zf.open(info, "r") as fh:
            xml_bytes = fh.read(MAX_DOCX_XML_BYTES + 1)
        if len(xml_bytes) > MAX_DOCX_XML_BYTES:
            raise ValueError(f"word/document.xml exceeded decompressed size limit ({MAX_DOCX_XML_BYTES} bytes)")

    root = ET.fromstring(xml_bytes)
    body = root.find(f"{{{W_NS}}}body")
    if body is None:
        return ""

    out_lines: list[str] = []
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            texts = [t.text or "" for t in child.iter(f"{{{W_NS}}}t")]
            line = "".join(texts).strip()
            if line:
                out_lines.append(line)
        elif tag == "tbl":
            for tr in child.findall(f"{{{W_NS}}}tr"):
                cells = []
                for tc in tr.findall(f"{{{W_NS}}}tc"):
                    cell_txt = "".join(t.text or "" for t in tc.iter(f"{{{W_NS}}}t")).strip()
                    cells.append(cell_txt)
                out_lines.append(" | ".join(cells))
            out_lines.append("")
    return "\n".join(out_lines)


def cmd_write(args: argparse.Namespace) -> int:
    if args.input:
        md_text = Path(args.input).read_text(encoding="utf-8")
    else:
        md_text = sys.stdin.read()

    if not md_text.strip():
        print("Error: empty input.", file=sys.stderr)
        return 1

    out_path = Path(args.output)
    synced = wait_for_drive_sync(out_path, timeout=args.wait_timeout)
    if not synced and not args.force:
        print(
            "Error: aborted write because Google Drive download is still in progress "
            "(retry or pass --force).",
            file=sys.stderr,
        )
        return 2

    try:
        write_docx_from_md_text(
            md_text,
            out_path,
            if_unchanged=args.if_unchanged,
            print_friendly=bool(getattr(args, "print_friendly", False)),
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    resolved = out_path.resolve()
    rel = resolved.relative_to(ROOT_DIR) if resolved.is_relative_to(ROOT_DIR) else out_path
    st = out_path.stat()
    mtime_str = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    print(f"Wrote {rel} (mtime={mtime_str}, mtime_ns={st.st_mtime_ns})")
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    path = Path(args.file)
    wait_for_drive_sync(path, timeout=args.wait_timeout)
    if not path.exists():
        print(f"Error: {path} not found", file=sys.stderr)
        return 1
    wait_until_file_stable(path)
    if not args.quiet:
        print(format_sync_meta(path), file=sys.stderr)
    print(read_docx(path))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    target = Path(args.path)
    synced = wait_for_drive_sync(target, timeout=args.wait_timeout)
    tmp_dir = find_drive_tmp_dir(target)
    if tmp_dir is not None:
        active = active_drive_downloads(tmp_dir)
        status = "idle" if not active else f"active ({len(active)} download(s))"
        print(f"Drive staging ({tmp_dir}): {status}")
    else:
        print("Drive staging: no .tmp.drivedownload folder found")

    if not target.exists():
        print(f"Error: {target} not found", file=sys.stderr)
        return 1

    if target.is_dir():
        files = sorted(target.rglob("*.docx"), key=lambda p: p.stat().st_mtime, reverse=True)
        for f in files:
            print(format_sync_meta(f))
    else:
        print(format_sync_meta(target))
    return 0 if synced else 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write Google-Docs-friendly .docx files from Markdown text and read them back."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_write = sub.add_parser("write", help="Write a .docx file from stdin or --input Markdown.")
    p_write.add_argument("output", help="Destination .docx file path")
    p_write.add_argument("--input", "-i", help="Optional Markdown input file (defaults to stdin)")
    p_write.add_argument(
        "--if-unchanged",
        help="Abort write if target mtime_ns (or sha256:<hex> or 'absent') changed since last read",
    )
    p_write.add_argument(
        "--wait-timeout",
        type=float,
        default=15.0,
        help="Seconds to wait for active Google Drive downloads before writing (default: 15, 0 to skip)",
    )
    p_write.add_argument(
        "--force",
        action="store_true",
        help="Proceed with write even if Google Drive download wait times out",
    )
    p_write.add_argument(
        "--print-friendly",
        action="store_true",
        help="Low-ink black-and-white compact layout (0.5 in margins, no colored shading, proportional columns)",
    )
    p_write.set_defaults(func=cmd_write)

    p_read = sub.add_parser("read", help="Extract text from a .docx file for reading/review.")
    p_read.add_argument("file", help="Path to .docx file")
    p_read.add_argument(
        "--wait-timeout",
        type=float,
        default=15.0,
        help="Seconds to wait for active Google Drive downloads before reading (default: 15, 0 to skip)",
    )
    p_read.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress [sync] metadata line on stderr",
    )
    p_read.set_defaults(func=cmd_read)

    p_check = sub.add_parser("check", help="Check Google Drive staging status and .docx mtimes.")
    p_check.add_argument(
        "path",
        nargs="?",
        default="road_to_B1",
        help="File or directory to inspect (default: road_to_B1)",
    )
    p_check.add_argument(
        "--wait-timeout",
        type=float,
        default=0.0,
        help="Optional seconds to wait for active Google Drive downloads (default: 0)",
    )
    p_check.set_defaults(func=cmd_check)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
