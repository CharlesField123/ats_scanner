#!/usr/bin/env python3
"""
Python wrapper for the ATS Scanner server.
Sends a resume file and job description to the local server,
then writes the optimized resume as a formatted .docx file.

Usage:
    python optimize_resume.py resume.pdf --jd-file job.txt
    python optimize_resume.py resume.pdf --jd "We need a Python engineer..."
    python optimize_resume.py resume.pdf             # interactive paste mode

Inline formatting honoured in AI output
---------------------------------------
  **bold**       → bold run
  *italic*       → italic run
  _italic_       → italic run
  __underline__  → underlined run
  https://...    → clickable hyperlink (blue, underlined)
"""

import re
import sys
import argparse
import os
from pathlib import Path

import requests
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

SERVER_URL = "http://localhost:3001/api/optimize-iterative"

# ── Heuristics ────────────────────────────────────────────────────────────────

SECTION_HEADERS = {
    "EXPERIENCE", "WORK EXPERIENCE", "PROFESSIONAL EXPERIENCE",
    "EDUCATION", "SKILLS", "TECHNICAL SKILLS", "SUMMARY", "OBJECTIVE",
    "CERTIFICATIONS", "PROJECTS", "AWARDS", "PUBLICATIONS",
    "VOLUNTEER", "LANGUAGES", "INTERESTS", "REFERENCES",
}

BULLET_RE  = re.compile(r"^[\-\u2022\u2023\u25e6\*]\s+(.+)")
NUMBER_RE  = re.compile(r"^\d+\.\s+(.+)")
DATE_RE    = re.compile(r"\b(\d{4}|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", re.I)
CONTACT_RE = re.compile(r"@|linkedin\.com|github\.com|\+?[\d\s\-\(\)]{7,}|http")

# Inline token regex — order matters: longer/more-specific patterns first
INLINE_RE = re.compile(
    r"(?P<ul>__(?P<ul_text>.+?)__)"
    r"|\*\*(?P<bold>.+?)\*\*"
    r"|\*(?P<em>.+?)\*"
    r"|_(?P<em2>.+?)_"
    r"|(?P<url>https?://\S+)"
)


def is_main_header(line: str) -> bool:
    return line.strip().rstrip(":").upper() in SECTION_HEADERS


def is_sub_header(line: str) -> bool:
    """All-caps short line NOT in primary SECTION_HEADERS (acts as a sub-section label)."""
    s = line.strip()
    if s.rstrip(":").upper() in SECTION_HEADERS:
        return False
    return bool(re.match(r"^[A-Z][A-Z\s/&]{2,30}$", s)) and not any(c.isdigit() for c in s)


def is_contact_line(line: str) -> bool:
    return bool(CONTACT_RE.search(line))


# ── Low-level DOCX helpers ────────────────────────────────────────────────────

def add_horizontal_rule(paragraph):
    """Bottom border acting as a section divider."""
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "4F81BD")
    pBdr.append(bottom)
    pPr.append(pBdr)


def set_run_color(run, hex_color: str):
    b = bytes.fromhex(hex_color)
    run.font.color.rgb = RGBColor(b[0], b[1], b[2])


def set_right_tab_stop(paragraph, position_inches: float = 6.5):
    """Add a right-aligned tab stop to *paragraph* (unit: twips = 1/1440 inch)."""
    pPr = paragraph._p.get_or_add_pPr()
    tabs_el = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "right")
    tab.set(qn("w:pos"), str(int(position_inches * 1440)))
    tabs_el.append(tab)
    pPr.append(tabs_el)


def add_hyperlink(paragraph, text: str, url: str,
                  font_name: str = "Calibri", font_size: float = 10.5):
    """Insert a clickable hyperlink run into *paragraph* via OOXML."""
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)

    rPr = OxmlElement("w:rPr")
    color_el = OxmlElement("w:color")
    color_el.set(qn("w:val"), "0563C1")
    rPr.append(color_el)
    u_el = OxmlElement("w:u")
    u_el.set(qn("w:val"), "single")
    rPr.append(u_el)
    sz_el = OxmlElement("w:sz")
    sz_el.set(qn("w:val"), str(int(font_size * 2)))
    rPr.append(sz_el)
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rPr.append(rFonts)

    run_el = OxmlElement("w:r")
    run_el.append(rPr)
    t_el = OxmlElement("w:t")
    t_el.text = text
    run_el.append(t_el)
    hyperlink.append(run_el)
    paragraph._p.append(hyperlink)


def _plain_run(paragraph, text: str, font_name: str, font_size: float,
               bold: bool, italic: bool, color_hex):
    if not text:
        return
    run = paragraph.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.name = font_name
    run.font.size = Pt(font_size)
    if color_hex:
        set_run_color(run, color_hex)


def add_runs(paragraph, text: str,
             font_name: str = "Calibri",
             font_size: float = 10.5,
             base_bold: bool = False,
             base_italic: bool = False,
             color_hex=None):
    """
    Add runs to *paragraph* honouring inline markdown:
      **bold**  *italic*  _italic_  __underline__  https://url
    """
    pos = 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            _plain_run(paragraph, text[pos:m.start()],
                       font_name, font_size, base_bold, base_italic, color_hex)

        if m.group("ul"):
            run = paragraph.add_run(m.group("ul_text"))
            run.underline = True
            run.bold = base_bold
            run.italic = base_italic
            run.font.name = font_name
            run.font.size = Pt(font_size)
            if color_hex:
                set_run_color(run, color_hex)

        elif m.group("bold"):
            run = paragraph.add_run(m.group("bold"))
            run.bold = True
            run.italic = base_italic
            run.font.name = font_name
            run.font.size = Pt(font_size)
            if color_hex:
                set_run_color(run, color_hex)

        elif m.group("em") or m.group("em2"):
            inner = m.group("em") or m.group("em2")
            run = paragraph.add_run(inner)
            run.italic = True
            run.bold = base_bold
            run.font.name = font_name
            run.font.size = Pt(font_size)
            if color_hex:
                set_run_color(run, color_hex)

        elif m.group("url"):
            add_hyperlink(paragraph, m.group("url"), m.group("url"),
                          font_name, font_size)

        pos = m.end()

    if pos < len(text):
        _plain_run(paragraph, text[pos:],
                   font_name, font_size, base_bold, base_italic, color_hex)


# ── Parser ────────────────────────────────────────────────────────────────────

def split_server_response(raw: str):
    """Splits the server's plain-text output into resume body and audit log."""
    divider = "======"
    parts = raw.split(divider)

    resume_text: str = ""
    log_parts: list[str] = []
    in_log = False
    sections: list[str] = [p.strip() for p in parts if p.strip()]

    for section in sections:
        if "OPTIMIZATION LOG" in section:
            in_log = True
            continue
        if "GOD MODE" in section:
            continue
        if in_log:
            log_parts.append(section)
        elif not resume_text:
            resume_text = section

    return resume_text.strip(), "\n".join(log_parts).strip()


# ── DOCX builder ──────────────────────────────────────────────────────────────

def _add_job_line(doc, line: str):
    """
    Job title / company line.
    If it contains ' | ' and the last segment is a date range,
    the date is right-aligned via a tab stop.
    Everything is rendered bold; inline markdown (**…** etc.) is honoured.
    """
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)

    parts = [seg.strip() for seg in line.split(" | ")]
    if len(parts) >= 2 and DATE_RE.search(parts[-1]) and len(parts[-1]) < 35:
        date_part = parts[-1]
        left_part = " | ".join(parts[:-1])
        set_right_tab_stop(p)
        add_runs(p, left_part + "\t", font_size=10.5, base_bold=True)
        add_runs(p, date_part, font_size=10.5, base_bold=True)
    else:
        add_runs(p, line, font_size=10.5, base_bold=True)


def build_docx(resume_text: str, log_text: str, output_path: str):
    doc = Document()

    # Page margins
    for section in doc.sections:
        section.top_margin    = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin   = Inches(1.0)
        section.right_margin  = Inches(1.0)

    lines = resume_text.splitlines()
    first_content_line = True
    second_line = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        bullet_match = BULLET_RE.match(line)
        number_match = NUMBER_RE.match(line)

        # ── Name (very first non-empty line) ──
        if first_content_line:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(line)
            run.bold = True
            run.font.size = Pt(18)
            run.font.name = "Calibri"
            set_run_color(run, "1F3864")
            first_content_line = False
            second_line = True
            continue  # name — no inline markdown expected

        # ── Contact / tagline (second line) ──
        if second_line:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(p, line, font_size=10, color_hex="595959")
            second_line = False
            continue

        # ── Contact info lines anywhere ──
        if is_contact_line(line):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(p, line, font_size=10, color_hex="595959")
            continue

        # ── Primary section headers (EXPERIENCE, EDUCATION, …) ──
        if is_main_header(line):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after  = Pt(2)
            run = p.add_run(line.strip().rstrip(":").upper())
            run.bold = True
            run.font.size = Pt(11)
            run.font.name = "Calibri"
            set_run_color(run, "1F3864")
            add_horizontal_rule(p)
            continue

        # ── Sub-section headers (all-caps short lines not in primary set) ──
        if is_sub_header(line):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after  = Pt(1)
            run = p.add_run(line.strip().rstrip(":").upper())
            run.bold = True
            run.font.size = Pt(10.5)
            run.font.name = "Calibri"
            set_run_color(run, "2E5496")  # slightly lighter blue
            continue

        # ── Bullet points ──
        if bullet_match:
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.space_after = Pt(2)
            add_runs(p, bullet_match.group(1), font_size=10.5)
            continue

        # ── Numbered lists ──
        if number_match:
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.space_after = Pt(2)
            add_runs(p, number_match.group(1), font_size=10.5)
            continue

        # ── Job title / company lines (contain a | or date, short) ──
        if "|" in line or (DATE_RE.search(line) and len(line) < 100):
            _add_job_line(doc, line)
            continue

        # ── Default body text ──
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        add_runs(p, line, font_size=10.5)

    doc.save(output_path)
    print(f"Saved: {output_path}")


# ── Server call ───────────────────────────────────────────────────────────────

def fetch_optimized_resume(resume_path: str, job_description: str) -> str:
    with open(resume_path, "rb") as f:
        mime = "application/pdf" if resume_path.lower().endswith(".pdf") else "text/plain"
        files = {"resume": (os.path.basename(resume_path), f, mime)}
        data  = {"jobDescription": job_description}
        print("Sending to ATS optimizer... (this may take a minute or two)")
        response = requests.post(SERVER_URL, files=files, data=data, timeout=300)

    if response.status_code != 200:
        raise RuntimeError(f"Server error {response.status_code}: {response.text}")

    return response.text


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Optimize a resume for ATS and export a formatted .docx file."
    )
    parser.add_argument("resume", help="Path to resume (.pdf or .txt)")
    jd_group = parser.add_mutually_exclusive_group()
    jd_group.add_argument("--jd",      metavar="TEXT", help="Job description as a string")
    jd_group.add_argument("--jd-file", metavar="FILE", help="Path to job description text file")
    parser.add_argument(
        "--output", metavar="FILE",
        help="Output .docx path (default: <resume_stem>_optimized.docx)"
    )
    args = parser.parse_args()

    # Resolve job description
    if args.jd:
        job_description = args.jd
    elif args.jd_file:
        with open(args.jd_file, "r", encoding="utf-8") as f:
            job_description = f.read()
    else:
        print("Paste the job description below. Enter a blank line twice when done:\n")
        lines = []
        while True:
            line = input()
            if line == "" and lines and lines[-1] == "":
                break
            lines.append(line)
        job_description = "\n".join(lines).strip()

    if not job_description:
        print("Error: Job description cannot be empty.", file=sys.stderr)
        sys.exit(1)

    # Resolve output path
    if args.output:
        output_path = args.output
    else:
        stem = Path(args.resume).stem
        output_path = str(Path(args.resume).parent / f"{stem}_optimized.docx")

    raw_response = fetch_optimized_resume(args.resume, job_description)
    resume_text, log_text = split_server_response(raw_response)
    build_docx(resume_text, log_text, output_path)


if __name__ == "__main__":
    main()
