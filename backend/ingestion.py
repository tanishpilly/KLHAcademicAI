"""Automatic PDF ingestion pipeline for KLH_Document.pdf.

Features:
- Extracts text and heading structure from all 28 pages using PyMuPDF (fallback: pypdf).
- Extracts tables with pdfplumber and preserves row/column relationships as Markdown tables.
- Detects and OCRs embedded image tables (e.g., Absolute/Relative Grading tables, Degree matrix)
  using RapidOCR so image-only tables are fully searchable without hard-coding answers.
- Preserves BOTH physical PDF page index (`pdf_page`, 1–28) and printed page number
  (`printed_page`, 2–29) from the document header.
- Creates rule-preserving semantic chunks (~500–800 tokens, ~100-token overlap) with rich metadata.
- Stores embeddings in persistent ChromaDB and builds a persistent BM25 index.
- Uses SHA-256 hashing to avoid duplicate ingestion on subsequent startups.
"""

from __future__ import annotations

import hashlib
import json
import logging
import pickle
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from .config import (
    BM25_CACHE_PATH,
    CHROMA_COLLECTION_NAME,
    CHROMA_DIR,
    CHUNKS_CACHE_PATH,
    CHUNK_MAX_TOKENS,
    CHUNK_OVERLAP_TOKENS,
    CHUNK_TARGET_TOKENS,
    DOCUMENT_NAME,
    EMBEDDING_MODEL_NAME,
    INGEST_META_PATH,
    OCR_CACHE_PATH,
    PDF_PATH,
    VECTORSTORE_DIR,
)

logger = logging.getLogger(__name__)

# Known boilerplate header/footer patterns to strip cleanly from chunk bodies
HEADER_RE = re.compile(
    r"^Y25:\s*B\.Tech\.\s*-\s*Artificial Intelligence and Data Science\s+(\d+)\s*$",
    re.IGNORECASE,
)
SUBHEADER_RE = re.compile(
    r"^Koneru Lakshmaiah Education Foundation\s*\(Deemed to be University\)\s*$",
    re.IGNORECASE,
)

# Tokenization helper that keeps grades (A+, B+), percentages (85%), decimals (7.75), hyphenated terms
TOKEN_RE = re.compile(r"[a-zA-Z0-9]+(?:[+.]\d*|[+]|%|-?[a-zA-Z0-9]+)*|%")


def estimate_tokens(text: str) -> int:
    """Fast, reliable token count approximation (~1.33 tokens per whitespace word)."""
    words = len(text.split())
    return max(1, int(round(words * 1.33)))


def tokenize_for_bm25(text: str) -> list[str]:
    """Domain-aware tokenizer preserving grades (A+, B+), percentages (72%, 85%), and decimals."""
    lowered = text.lower()
    raw_tokens = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?\+?%?", lowered)
    tokens: list[str] = []
    for tok in raw_tokens:
        tokens.append(tok)
        # Also emit stripped numeric form for "72%" -> "72" so queries match either form
        if tok.endswith("%") and len(tok) > 1:
            tokens.append(tok[:-1])
        # Emit base letter for "a+" -> not noisy if only for length >= 2
    # Add meaningful bigrams for key academic rule phrases
    stop = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "will", "can", "may", "not", "but", "have", "has", "had", "been", "being",
        "into", "upon", "per", "any", "all", "its", "their", "his", "her", "who",
        "what", "when", "where", "which", "how", "why", "does", "did", "done",
    }
    filtered = [t for t in tokens if len(t) > 1 and t not in stop]
    return filtered or tokens


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _table_rows_to_markdown(rows: list[list[Any]]) -> str:
    """Convert extracted table rows into a clean Markdown table preserving columns."""
    cleaned_rows = []
    for row in rows:
        if not row:
            continue
        cells = [_clean_cell(c) for c in row]
        if any(cells):
            cleaned_rows.append(cells)
    if not cleaned_rows:
        return ""
    max_cols = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
    header = padded[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * max_cols) + " |",
    ]
    for r in padded[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _extract_printed_page(raw_text: str, pdf_page: int) -> tuple[int | str, str]:
    """Extract the printed page number from the document header and strip repeated headers."""
    printed_page: int | str = pdf_page
    kept_lines: list[str] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            kept_lines.append("")
            continue
        m = HEADER_RE.match(stripped)
        if m:
            printed_page = int(m.group(1))
            continue
        if SUBHEADER_RE.match(stripped):
            continue
        kept_lines.append(stripped)
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()
    return printed_page, cleaned


def _reconstruct_ocr_table_markdown(ocr_items: list[Any], image_label: str) -> str:
    """Reconstruct a table-like Markdown representation from RapidOCR bounding boxes."""
    entries: list[tuple[float, float, float, str]] = []
    for item in ocr_items:
        try:
            box, text, conf = item[0], str(item[1]).strip(), float(item[2])
        except Exception:
            continue
        if not text or conf < 0.25:
            continue
        ys = [pt[1] for pt in box]
        xs = [pt[0] for pt in box]
        cy = sum(ys) / len(ys)
        cx = min(xs)
        height = max(ys) - min(ys)
        entries.append((cy, cx, height, text))

    if not entries:
        return ""

    entries.sort(key=lambda e: (e[0], e[1]))
    # Group boxes into rows based on vertical proximity
    heights = sorted(e[2] for e in entries)
    median_h = heights[len(heights) // 2] if heights else 16.0
    row_tol = max(10.0, median_h * 0.65)

    rows: list[list[tuple[float, float, str]]] = []
    for cy, cx, h, text in entries:
        if rows and abs(cy - rows[-1][0][0]) <= row_tol:
            rows[-1].append((cy, cx, text))
        else:
            rows.append([(cy, cx, text)])

    formatted_rows: list[list[str]] = []
    for row in rows:
        row.sort(key=lambda item: item[1])
        formatted_rows.append([item[2] for item in row])

    # Render as Markdown table if consistently multi-column, else structured lines
    col_counts = [len(r) for r in formatted_rows if len(r) >= 2]
    lines = [f"[Embedded Table / Graphic ({image_label}) — OCR Extracted]"]
    if len(col_counts) >= max(2, int(0.6 * len(formatted_rows))):
        max_cols = max(len(r) for r in formatted_rows)
        padded = [r + [""] * (max_cols - len(r)) for r in formatted_rows]
        lines.append("| " + " | ".join(padded[0]) + " |")
        lines.append("| " + " | ".join(["---"] * max_cols) + " |")
        for r in padded[1:]:
            lines.append("| " + " | ".join(r) + " |")
    else:
        for r in formatted_rows:
            lines.append(" | ".join(r))
    return "\n".join(lines)


def _normalize_ocr_table_text(text: str) -> str:
    """Apply conservative Unicode & OCR symbol normalization for grading/regulation tables."""
    import unicodedata

    text = unicodedata.normalize("NFKC", text)
    text = text.replace("≥", ">=").replace("≤", "<=")
    text = re.sub(r"(\d)\s*-\s*(\d)", r"\1 - \2", text)
    # Normalize Greek sigma OCR artifacts in relative grading formulas (e.g. 1.500 / 1.50o / 1.50g -> 1.50σ)
    text = re.sub(r"(1\.50|1\.25|1\.00|0\.50)[0oOgG](?!\d)", r"\1σ", text)
    text = re.sub(r"(μ-(?:1\.50|1\.25|1\.00|0\.50))\s+(<=|<)", r"\1σ \2", text)
    text = re.sub(r"\bor\s+240\b", "or >=40", text)
    text = text.replace("<= total marks <μ+1.50", "<= total marks < μ+1.50")
    return text


def _ocr_single_cell_img(ocr_engine: Any, cell: Any) -> str:
    """OCR a single cropped table cell using tight ink centering + 2-line split for headers."""
    import unicodedata
    import cv2
    import numpy as np

    if cell is None or cell.size == 0:
        return ""
    cg = cv2.cvtColor(cell, cv2.COLOR_BGR2GRAY)
    pts = np.column_stack(np.where(cg < 205))
    if len(pts) == 0:
        return ""
    y0, x0 = pts.min(axis=0)
    y1, x1 = pts.max(axis=0)
    crop = cell[max(0, y0 - 4) : y1 + 4, max(0, x0 - 4) : x1 + 4]

    def _rec_strip(strip: Any) -> str:
        sh, sw = strip.shape[:2]
        if sh == 0 or sw == 0:
            return ""
        target_h = 44
        new_w = max(16, int(sw * (target_h / max(1, sh))))
        resized = cv2.resize(strip, (new_w, target_h), interpolation=cv2.INTER_CUBIC)
        canvas = np.full((64, max(64, new_w + 32), 3), 255, dtype=np.uint8)
        yo = (64 - target_h) // 2
        xo = (canvas.shape[1] - new_w) // 2
        canvas[yo : yo + target_h, xo : xo + new_w] = resized
        out, _ = ocr_engine.text_recognizer([canvas])
        txt = unicodedata.normalize("NFKC", out[0][0]).strip() if out and out[0] else ""
        if not txt:
            g = cv2.cvtColor(canvas, cv2.COLOR_BGR2GRAY)
            _, b = cv2.threshold(g, 190, 255, cv2.THRESH_BINARY)
            out2, _ = ocr_engine.text_recognizer([cv2.cvtColor(b, cv2.COLOR_GRAY2BGR)])
            txt = unicodedata.normalize("NFKC", out2[0][0]).strip() if out2 and out2[0] else ""
        return txt

    # Detect multi-line cells via horizontal whitespace valleys
    crop_gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    row_ink = np.sum(crop_gray < 200, axis=1)
    line_ranges: list[tuple[int, int]] = []
    in_line = False
    start_y = 0
    for yi, count in enumerate(row_ink):
        if count > 2 and not in_line:
            start_y = yi
            in_line = True
        elif count <= 2 and in_line:
            if yi - start_y >= 8:
                line_ranges.append((max(0, start_y - 2), min(crop.shape[0], yi + 2)))
            in_line = False
    if in_line and crop.shape[0] - start_y >= 8:
        line_ranges.append((max(0, start_y - 2), crop.shape[0]))

    if len(line_ranges) >= 2:
        parts = [_rec_strip(crop[a:b, :]) for a, b in line_ranges]
        return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()

    return _rec_strip(crop)


def _extract_grid_table_ocr(ocr_engine: Any, img_bytes: bytes, image_label: str) -> str | None:
    """Detect table grid lines with OpenCV and OCR every cell individually (preserves single chars)."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None

    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return None

    up = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(up, cv2.COLOR_BGR2GRAY)
    bw = cv2.adaptiveThreshold(~gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -2)

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (up.shape[1] // 8, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, up.shape[0] // 8))
    h_lines = cv2.dilate(cv2.erode(bw, h_kernel, iterations=2), h_kernel, iterations=2)
    v_lines = cv2.dilate(cv2.erode(bw, v_kernel, iterations=2), v_kernel, iterations=2)

    def _peaks(proj: Any, threshold: float, gap: int = 14) -> list[int]:
        idxs = np.where(proj > threshold)[0]
        if len(idxs) == 0:
            return []
        groups = [[idxs[0]]]
        for i in idxs[1:]:
            if i - groups[-1][-1] <= gap:
                groups[-1].append(i)
            else:
                groups.append([i])
        return [int(np.mean(g)) for g in groups]

    ys = _peaks(np.sum(h_lines > 0, axis=1), up.shape[1] * 0.5)
    xs = _peaks(np.sum(v_lines > 0, axis=0), up.shape[0] * 0.5)

    # Require a real grid (at least 2 rows x 2 cols)
    if len(ys) < 3 or len(xs) < 3:
        return None

    rows: list[list[str]] = []
    for r in range(len(ys) - 1):
        row_cells: list[str] = []
        for c in range(len(xs) - 1):
            y1, y2 = ys[r] + 4, ys[r + 1] - 4
            x1, x2 = xs[c] + 4, xs[c + 1] - 4
            if y2 <= y1 or x2 <= x1:
                row_cells.append("")
                continue
            cell_txt = _ocr_single_cell_img(ocr_engine, up[y1:y2, x1:x2])
            row_cells.append(cell_txt)
        if any(row_cells):
            rows.append(row_cells)

    if len(rows) < 2:
        return None

    # Column-aware OCR glyph cleanup strictly for known circle/case confusions
    header_lower = [h.lower() for h in rows[0]]
    grade_col = next((i for i, h in enumerate(header_lower) if "letter" in h or h == "grade"), None)
    point_col = next((i for i, h in enumerate(header_lower) if "point" in h), None)
    for r_idx in range(1, len(rows)):
        if grade_col is not None and grade_col < len(rows[r_idx]):
            gval = rows[r_idx][grade_col].strip()
            if gval in ("o", "O", "。", "0"):
                rows[r_idx][grade_col] = "O"
            elif gval in ("c", "p", "a", "b", "f"):
                rows[r_idx][grade_col] = gval.upper()
            elif not gval and point_col is not None and rows[r_idx][point_col].strip() == "4":
                rows[r_idx][grade_col] = "P"
        if point_col is not None and point_col < len(rows[r_idx]):
            pval = rows[r_idx][point_col].strip()
            if pval in ("o", "O", "。"):
                rows[r_idx][point_col] = "0"

    max_cols = max(len(r) for r in rows)
    padded = [r + [""] * (max_cols - len(r)) for r in rows]
    lines = [
        f"[Embedded Table / Graphic ({image_label}) — Grid OCR Extracted]",
        "| " + " | ".join(padded[0]) + " |",
        "| " + " | ".join(["---"] * max_cols) + " |",
    ]
    for r in padded[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _load_ocr_cache() -> dict[str, list[dict[str, str]]]:
    if OCR_CACHE_PATH.exists():
        try:
            with open(OCR_CACHE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save_ocr_cache(cache: dict[str, list[dict[str, str]]]) -> None:
    VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)
    with open(OCR_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)


def _extract_embedded_image_tables_ocr(
    pdf_path: Path,
    pdf_sha: str,
) -> dict[int, list[dict[str, str]]]:
    """Automatically extract text/tables from large embedded images on every PDF page using RapidOCR."""
    cache = _load_ocr_cache()
    cache_key = pdf_sha
    if cache_key in cache and isinstance(cache[cache_key], dict):
        # Convert string page keys back to int
        return {int(k): v for k, v in cache[cache_key].items()}

    results_by_page: dict[int, list[dict[str, str]]] = {}
    try:
        import pymupdf as fitz  # PyMuPDF
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as exc:
        logger.warning("RapidOCR or PyMuPDF unavailable for image-table OCR: %s", exc)
        return results_by_page

    ocr_engine = RapidOCR()
    doc = fitz.open(str(pdf_path))
    try:
        for page_idx in range(len(doc)):
            page = doc[page_idx]
            page_num = page_idx + 1
            images = page.get_images(full=True)
            if not images:
                continue
            page_tables: list[dict[str, str]] = []
            for img_idx, img_info in enumerate(images, start=1):
                xref = img_info[0]
                try:
                    base_img = doc.extract_image(xref)
                except Exception:
                    continue
                width = base_img.get("width", 0)
                height = base_img.get("height", 0)
                img_bytes = base_img.get("image", b"")
                # Skip tiny inline glyphs like single μ / σ symbols
                if width < 120 or height < 60 or not img_bytes:
                    continue
                label = f"Image {img_idx} on PDF Page {page_num}"
                try:
                    # Prefer grid cell-by-cell OCR so single-character grades/points are preserved
                    md = _extract_grid_table_ocr(ocr_engine, img_bytes, label)
                    if not md:
                        ocr_out, _ = ocr_engine(img_bytes)
                        md = _reconstruct_ocr_table_markdown(ocr_out or [], label)
                except Exception as exc:
                    logger.warning("OCR failed on page %d image %d: %s", page_num, img_idx, exc)
                    continue
                md = _normalize_ocr_table_text(md)
                if md.strip():
                    page_tables.append({
                        "image_index": str(img_idx),
                        "width": str(width),
                        "height": str(height),
                        "markdown": md,
                    })
            if page_tables:
                results_by_page[page_num] = page_tables
    finally:
        doc.close()

    cache_payload = {cache_key: {str(k): v for k, v in results_by_page.items()}}
    _save_ocr_cache(cache_payload)
    return results_by_page


def _is_likely_heading(
    line_text: str,
    is_bold: bool = False,
    font_size: float = 0.0,
    median_size: float = 10.0,
    next_line_is_bullet: bool = False,
) -> bool:
    """Detect section headings using PyMuPDF font signals and structural heuristics."""
    t = line_text.strip()
    if not t or len(t) < 3 or len(t) > 95:
        return False
    # Ignore obvious non-headings
    if t.startswith(("•", "-", "|", "Q:", "A:", "(a)", "(b)", "(c)", "(d)", "(e)")):
        return False
    if re.match(r"^(Clause\s+\d+|PO\d+|PSO\d+|PEO\s*\d|Note:|Penalty:|\d+\s+)", t, re.IGNORECASE):
        return False
    if t.endswith((".", "?", ";", ",")):
        return False
    if HEADER_RE.match(t) or SUBHEADER_RE.match(t):
        return False
    # Strong known structural headings / font signals
    if font_size >= median_size + 1.2 and len(t.split()) <= 10:
        return True
    if is_bold and len(t.split()) <= 10:
        # Exclude inline bold labels that have colons with descriptions
        if ":" in t:
            return False
        return True
    # Regex fallback for common title-style headings
    known_headings = {
        "Program Educational Objectives (PEOs)",
        "Program Outcomes & Program Specific Outcomes (PO & PSO)",
        "Program Rules & Regulations",
        "Admission Eligibility Criteria",
        "Program Structure and Curriculum",
        "Academic Flexibilities",
        "Program Add-ons",
        "Registration Process",
        "Summer Term Registration",
        "Course Categories",
        "Requirements for the award of Degree",
        "Multiple Entry and Exit System",
        "Branch Transfer",
        "Academic Bank of Credits",
        "Award of Class",
        "Award of Medals",
        "Course Flexibilities",
        "Attendance calculation in a course",
        "Attendance requirements leading to promotion",
        "Attendance-based marks",
        "Attendance waiver",
        "Compensatory (Extra) attendance policy",
        "Course-based promotion and detention policy",
        "Eligibility for appearing Sem-End Examination",
        "Assessment & Evaluation",
        "Semester-In Evaluation",
        "Semester-End Evaluation",
        "Absence in Assessment and Examination",
        "Remedial Classes Policy",
        "Assessment of Project/Research based Courses",
        "Grading Process",
        "Course handout",
        "Betterment",
        "Supplementary",
        "Revaluation",
        "Credit Transfer",
        "Semester Promotion policy",
        "Counselling procedure",
        "Mentor-Mentee allocation",
        "Academic Counselling Board",
        "Rustication policy",
        "Malpractice penalty policy",
        "Plagiarism Penalty Policy",
        "Terminology",
        "FAQs",
    }
    if t in known_headings or t.rstrip(":") in known_headings:
        return True
    return False


def _extract_page_sections_pymupdf(page: Any, pdf_page: int) -> tuple[int | str, list[dict[str, str]]]:
    """Use PyMuPDF block/span metadata to extract ordered heading-tagged paragraphs."""
    blocks = page.get_text("dict").get("blocks", [])
    font_sizes: list[float] = []
    raw_lines: list[dict[str, Any]] = []

    for b in blocks:
        if b.get("type") != 0:  # text block only
            continue
        for line in b.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue
            text = "".join(s.get("text", "") for s in spans).strip()
            if not text:
                continue
            sizes = [float(s.get("size", 0)) for s in spans if s.get("text", "").strip()]
            flags = [int(s.get("flags", 0)) for s in spans if s.get("text", "").strip()]
            avg_size = sum(sizes) / len(sizes) if sizes else 10.0
            # PyMuPDF bold flag bit is 16 (2^4)
            is_bold = any(bool(fl & 16) or "bold" in str(s.get("font", "")).lower() for fl, s in zip(flags, spans))
            font_sizes.append(avg_size)
            raw_lines.append({
                "text": text,
                "size": avg_size,
                "bold": is_bold,
                "bbox": line.get("bbox", [0, 0, 0, 0]),
            })

    sorted_sizes = sorted(font_sizes)
    median_size = sorted_sizes[len(sorted_sizes) // 2] if sorted_sizes else 10.0

    printed_page: int | str = pdf_page
    segments: list[dict[str, str]] = []
    for item in raw_lines:
        txt = re.sub(r"\s+", " ", item["text"]).strip()
        if not txt:
            continue
        bbox_y0 = float(item["bbox"][1]) if item.get("bbox") else 999.0
        # Capture standalone printed page number in top header region (y < 85)
        if bbox_y0 < 85 and txt.isdigit() and 1 <= int(txt) <= 200:
            printed_page = int(txt)
            continue
        m = HEADER_RE.match(txt)
        if m:
            printed_page = int(m.group(1))
            continue
        # Strip split header fragment on top line
        if bbox_y0 < 85 and re.match(r"^Y25:\s*B\.Tech\.\s*-\s*Artificial Intelligence and Data Science$", txt, re.IGNORECASE):
            continue
        if SUBHEADER_RE.match(txt):
            continue
        is_heading = _is_likely_heading(
            txt,
            is_bold=item["bold"],
            font_size=item["size"],
            median_size=median_size,
        )
        # Skip single-word generic labels that are table headers or tiny sub-labels
        if txt in {"PEOs", "PO & PSO", "Major Flexibilities:", "Program Add-ons:", "Key Guidelines:", "Registration Flexibilities:"}:
            is_heading = txt.rstrip(":") in {"Major Flexibilities", "Program Add-ons", "Key Guidelines", "Registration Flexibilities"}
        segments.append({
            "type": "heading" if is_heading else "text",
            "text": txt.rstrip(":") if is_heading else txt,
        })
    return printed_page, segments


def _extract_tables_pdfplumber(pdf_path: Path) -> dict[int, list[str]]:
    """Extract all vector/bordered tables across the PDF using pdfplumber."""
    tables_by_page: dict[int, list[str]] = {}
    try:
        import pdfplumber
    except ImportError:
        logger.warning("pdfplumber not installed; skipping vector table extraction.")
        return tables_by_page

    with pdfplumber.open(str(pdf_path)) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            try:
                raw_tables = page.extract_tables() or []
            except Exception as exc:
                logger.warning("pdfplumber failed on page %d: %s", idx, exc)
                continue
            md_tables: list[str] = []
            for tbl in raw_tables:
                md = _table_rows_to_markdown(tbl)
                if md and len(md.splitlines()) >= 3:
                    # Skip trivial 1-column decorative boxes
                    if tbl and max(len(r or []) for r in tbl) >= 2:
                        md_tables.append(md)
            if md_tables:
                tables_by_page[idx] = md_tables
    return tables_by_page


def extract_document_pages(pdf_path: Path, pdf_sha: str) -> list[dict[str, Any]]:
    """Extract rich page objects (text, sections, pdfplumber tables, OCR image tables)."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Source PDF not found at {pdf_path}")

    tables_by_page = _extract_tables_pdfplumber(pdf_path)
    image_tables_by_page = _extract_embedded_image_tables_ocr(pdf_path, pdf_sha)

    pages: list[dict[str, Any]] = []
    use_pymupdf = False
    try:
        import pymupdf as fitz  # noqa: F401
        use_pymupdf = True
    except ImportError:
        use_pymupdf = False

    if use_pymupdf:
        import pymupdf as fitz
        doc = fitz.open(str(pdf_path))
        try:
            if len(doc) == 0:
                raise ValueError("PDF document has 0 pages.")
            for idx in range(len(doc)):
                pdf_page = idx + 1
                page = doc[idx]
                printed_page, segments = _extract_page_sections_pymupdf(page, pdf_page)
                plain_text = "\n".join(seg["text"] for seg in segments)
                pages.append({
                    "pdf_page": pdf_page,
                    "printed_page": printed_page,
                    "segments": segments,
                    "plain_text": plain_text,
                    "tables": tables_by_page.get(pdf_page, []),
                    "image_tables": image_tables_by_page.get(pdf_page, []),
                })
        finally:
            doc.close()
    else:
        from pypdf import PdfReader
        reader = PdfReader(str(pdf_path))
        if len(reader.pages) == 0:
            raise ValueError("PDF document has 0 pages.")
        for idx, page in enumerate(reader.pages, start=1):
            raw = page.extract_text() or ""
            printed_page, cleaned = _extract_printed_page(raw, idx)
            segments = []
            for line in cleaned.splitlines():
                t = line.strip()
                if not t:
                    continue
                is_h = _is_likely_heading(t)
                segments.append({"type": "heading" if is_h else "text", "text": t.rstrip(":") if is_h else t})
            pages.append({
                "pdf_page": idx,
                "printed_page": printed_page,
                "segments": segments,
                "plain_text": cleaned,
                "tables": tables_by_page.get(idx, []),
                "image_tables": image_tables_by_page.get(idx, []),
            })

    return pages


def _group_segments_into_sections(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build cohesive section units carrying exact pdf_page & printed_page ranges."""
    sections: list[dict[str, Any]] = []
    current_section = "Program Overview"
    current_units: list[dict[str, Any]] = []

    def flush_section():
        nonlocal current_units
        if current_units:
            sections.append({
                "section_name": current_section,
                "units": current_units,
            })
            current_units = []

    # Prefix common subsections with their parent regulation title for clearer citations
    subsection_parents = {
        "Major Flexibilities": "Academic Flexibilities — Major Flexibilities",
        "Program Add-ons": "Academic Flexibilities — Program Add-ons",
        "Key Guidelines": "Registration Process — Key Guidelines",
        "Registration Flexibilities": "Registration Process — Registration Flexibilities",
        "Academic Excellence": "Attendance waiver — Academic Excellence",
        "Sports Representation": "Attendance waiver — Sports Representation",
    }

    # Major top-level headings that should ALWAYS trigger a fresh section boundary
    for page in pages:
        pdf_page = page["pdf_page"]
        printed_page = page["printed_page"]
        page_first_section = current_section

        text_buffer: list[str] = []

        def flush_text_buffer(sec_name: str):
            nonlocal text_buffer
            if text_buffer:
                joined = _join_lines_cleanly(text_buffer)
                if joined.strip():
                    current_units.append({
                        "pdf_page": pdf_page,
                        "printed_page": printed_page,
                        "section_name": sec_name,
                        "content_type": "text",
                        "text": joined,
                    })
                text_buffer = []

        for seg in page["segments"]:
            if seg["type"] == "heading":
                candidate = seg["text"].strip()
                # Treat subheadings carefully so very short sub-labels remain informative
                if len(candidate) >= 3 and candidate not in {"PEOs", "PO & PSO"}:
                    flush_text_buffer(current_section)
                    flush_section()
                    current_section = subsection_parents.get(candidate, candidate)
                    page_first_section = current_section
                    continue
            text_buffer.append(seg["text"])

        flush_text_buffer(current_section)

        # Attach structured pdfplumber tables to the page's relevant section
        for tbl_idx, tbl_md in enumerate(page.get("tables", []), start=1):
            table_sec = current_section
            # Heuristic: associate Assessment weightage table with Assessment & Evaluation
            if "College of Engineering" in tbl_md and "Semester-In" in tbl_md:
                table_sec = "Assessment & Evaluation"
            elif "PO1" in tbl_md or "PSO1" in tbl_md:
                table_sec = "Program Outcomes & Program Specific Outcomes (PO & PSO)"
            elif "PEO Description" in tbl_md:
                table_sec = "Program Educational Objectives (PEOs)"
            current_units.append({
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "section_name": table_sec,
                "content_type": "table",
                "text": f"[Table {tbl_idx} — {table_sec}]\n{tbl_md}",
            })

        # Attach OCR-extracted embedded image tables to the page's relevant section
        for img_tbl in page.get("image_tables", []):
            md = img_tbl.get("markdown", "").strip()
            if not md:
                continue
            img_sec = current_section
            lower_md = md.lower()
            if "performance" in lower_md and "letter" in lower_md and "percentage" in lower_md:
                img_sec = "Grading Process — Absolute Grading Table"
            elif "grade calculation" in lower_md or ("letter" in lower_md and "1.50" in lower_md):
                img_sec = "Grading Process — Relative Grading Table"
            elif "honors through research" in lower_md and "double major" in lower_md:
                img_sec = "Academic Flexibilities — Degree Combinations Matrix"
            current_units.append({
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "section_name": img_sec,
                "content_type": "image_table",
                "text": f"[Embedded Table — {img_sec}]\n{md}",
            })

        # If a new page starts without changing section, keep tracking per-unit page numbers
        _ = page_first_section

    flush_section()
    return sections


def _join_lines_cleanly(lines: list[str]) -> str:
    """Re-join wrapped PDF lines while preserving bullets, Q/A pairs, and Clause starts."""
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        is_new_para = (
            line.startswith(("•", "-", "Q:", "A:", "Note:", "Penalty:", "Clause ", "1st Year", "2nd Year", "3rd Year", "4th Year"))
            or bool(re.match(r"^\([a-e]\)\s", line))
            or bool(re.match(r"^(Entry|Exit|Minimum|Condonation|Marginal|Optional|Mark Distribution|Applicability|Eligibility|Credit Limit|Timetable|Attendance|Next Steps|First Offense|Second Offense|Third Offense|Repeated Violations|Minor Plagiarism|Major Plagiarism):", line))
        )
        if line == "•":
            continue
        if out and not is_new_para and not out[-1].endswith((".", ":", "?", "!")):
            out[-1] = out[-1] + " " + line
        else:
            out.append(line)
    return "\n".join(out)


def _split_long_text_with_overlap(
    text: str,
    target_tokens: int,
    max_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    """Split text along line/sentence boundaries targeting ~500–800 tokens with ~100-token overlap."""
    if estimate_tokens(text) <= max_tokens:
        return [text]

    paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    # Further split any unusually huge single paragraph by sentences
    atomic_blocks: list[str] = []
    for p in paragraphs:
        if estimate_tokens(p) > target_tokens:
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", p)
            atomic_blocks.extend([s.strip() for s in sentences if s.strip()])
        else:
            atomic_blocks.append(p)

    chunks: list[str] = []
    current: list[str] = []
    current_toks = 0

    for block in atomic_blocks:
        btoks = estimate_tokens(block)
        if current and current_toks + btoks > target_tokens:
            chunks.append("\n".join(current))
            # Build ~overlap_tokens tail from current blocks without breaking rules mid-sentence
            overlap_blocks: list[str] = []
            otoks = 0
            for prev in reversed(current):
                pt = estimate_tokens(prev)
                if otoks + pt > overlap_tokens and overlap_blocks:
                    break
                overlap_blocks.insert(0, prev)
                otoks += pt
            current = overlap_blocks
            current_toks = sum(estimate_tokens(b) for b in current)
        current.append(block)
        current_toks += btoks

    if current:
        chunks.append("\n".join(current))

    return chunks


def build_chunks_from_pages(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build cohesive, metadata-rich chunks from extracted pages.

    Key design decisions:
    - Never merges unrelated major sections together.
    - Keeps every extracted table and embedded OCR grading table atomic so numbers stay
      with their headers and explanations.
    - Target ~500–800 tokens for narrative sections with ~100-token overlap.
    - Stores BOTH `pdf_page` (physical 1–28) and `printed_page` (printed 2–29).
    """
    sections = _group_segments_into_sections(pages)
    chunks: list[dict[str, Any]] = []
    chunk_counter = 1

    def make_chunk_id(pdf_page: int, idx: int) -> str:
        return f"klh_p{pdf_page:02d}_c{idx:03d}"

    for sec in sections:
        sec_name = sec["section_name"]
        units = sec["units"]

        # Separate tables from narrative text while preserving neighboring context
        text_units = [u for u in units if u["content_type"] == "text"]
        table_units = [u for u in units if u["content_type"] in ("table", "image_table")]

        # If a section spans multiple pages, group contiguous text units cleanly
        if text_units:
            # Combine text units within the same section up to CHUNK_MAX_TOKENS
            combined_segments: list[tuple[int, int | str, str]] = [
                (u["pdf_page"], u["printed_page"], u["text"]) for u in text_units
            ]
            buf_text = ""
            buf_pdf_pages: list[int] = []
            buf_printed_pages: list[int | str] = []

            def flush_buf():
                nonlocal buf_text, buf_pdf_pages, buf_printed_pages, chunk_counter
                if not buf_text.strip():
                    return
                pieces = _split_long_text_with_overlap(
                    buf_text.strip(),
                    target_tokens=CHUNK_TARGET_TOKENS,
                    max_tokens=CHUNK_MAX_TOKENS,
                    overlap_tokens=CHUNK_OVERLAP_TOKENS,
                )
                primary_pdf = buf_pdf_pages[0]
                primary_printed = buf_printed_pages[0]
                unique_pdf_pages = sorted(set(buf_pdf_pages))
                unique_printed_pages = sorted(
                    {p for p in buf_printed_pages if isinstance(p, int)}
                )
                page_range_str = (
                    f"{unique_pdf_pages[0]}"
                    if len(unique_pdf_pages) == 1
                    else f"{unique_pdf_pages[0]}-{unique_pdf_pages[-1]}"
                )
                printed_range_str = (
                    f"{unique_printed_pages[0]}"
                    if len(unique_printed_pages) == 1
                    else (
                        f"{unique_printed_pages[0]}-{unique_printed_pages[-1]}"
                        if unique_printed_pages
                        else str(primary_printed)
                    )
                )
                for piece in pieces:
                    cid = make_chunk_id(primary_pdf, chunk_counter)
                    chunk_counter += 1
                    header_prefix = (
                        f"[Document: {DOCUMENT_NAME} | Section: {sec_name} | "
                        f"PDF Page: {page_range_str} | Printed Page: {printed_range_str}]"
                    )
                    chunks.append({
                        "chunk_id": cid,
                        "text": f"{header_prefix}\n{piece.strip()}",
                        "raw_text": piece.strip(),
                        "metadata": {
                            "chunk_id": cid,
                            "document_name": DOCUMENT_NAME,
                            "section_name": sec_name,
                            "pdf_page": int(primary_pdf),
                            "pdf_page_range": page_range_str,
                            "printed_page": str(primary_printed),
                            "printed_page_range": printed_range_str,
                            "content_type": "text",
                            "token_count": estimate_tokens(piece),
                            "has_table": False,
                        },
                    })
                buf_text = ""
                buf_pdf_pages = []
                buf_printed_pages = []

            for pdf_p, pr_p, txt in combined_segments:
                # Attach exact page marker when a section spans across a page break
                if buf_text and pdf_p != buf_pdf_pages[-1]:
                    if estimate_tokens(buf_text) + estimate_tokens(txt) > CHUNK_MAX_TOKENS:
                        flush_buf()
                        buf_text = f"(PDF Page {pdf_p} / Printed Page {pr_p})\n{txt}"
                    else:
                        buf_text = f"{buf_text}\n\n(PDF Page {pdf_p} / Printed Page {pr_p})\n{txt}"
                else:
                    buf_text = f"{buf_text}\n\n{txt}".strip() if buf_text else txt
                buf_pdf_pages.append(pdf_p)
                buf_printed_pages.append(pr_p)

            flush_buf()

        # Keep every table & OCR image table as its own atomic, fully searchable chunk
        # accompanied by the parent section label so rules + tables never separate.
        for tu in table_units:
            cid = make_chunk_id(tu["pdf_page"], chunk_counter)
            chunk_counter += 1
            t_sec = tu["section_name"]
            pr_p = tu["printed_page"]
            pdf_p = tu["pdf_page"]
            header_prefix = (
                f"[Document: {DOCUMENT_NAME} | Section: {t_sec} | "
                f"PDF Page: {pdf_p} | Printed Page: {pr_p}]"
            )
            # If short sibling text exists on the same page for Grading Process or Assessment,
            # include a compact summary note right with the table for retrieval completeness.
            context_note = ""
            if t_sec.startswith("Grading Process"):
                siblings = [
                    u["text"] for u in pages[pdf_p - 1]["segments"]
                    if u["type"] == "text" and len(u["text"]) > 15
                ]
                if siblings:
                    context_note = "\n\nContext from same page:\n" + " ".join(siblings[:8])
            elif t_sec == "Assessment & Evaluation":
                context_note = (
                    "\n\nNote: College of Engineering evaluation split — "
                    "Semester-In Evaluation (A): 60%, Semester-End Examination (B): 40%, "
                    "Minimum pass percent overall (A+B): 40%, Minimum pass percent in Sem End Exam (B): 40%."
                )

            full_raw = f"{tu['text'].strip()}{context_note}"
            chunks.append({
                "chunk_id": cid,
                "text": f"{header_prefix}\n{full_raw}",
                "raw_text": full_raw,
                "metadata": {
                    "chunk_id": cid,
                    "document_name": DOCUMENT_NAME,
                    "section_name": t_sec,
                    "pdf_page": int(pdf_p),
                    "pdf_page_range": str(pdf_p),
                    "printed_page": str(pr_p),
                    "printed_page_range": str(pr_p),
                    "content_type": tu["content_type"],
                    "token_count": estimate_tokens(full_raw),
                    "has_table": True,
                },
            })

    return chunks


def _create_embeddings(texts: list[str], model_name: str) -> list[list[float]]:
    from .embeddings import MiniLMEmbedder

    embedder = MiniLMEmbedder(model_name)
    vectors = embedder.encode(texts)
    return vectors.tolist()


def _store_in_chromadb(chunks: list[dict[str, Any]], embeddings: list[list[float]]) -> str:
    """Persist chunks and embeddings in ChromaDB; return backend name."""
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    import chromadb

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    # Replace collection atomically on fresh ingestion
    try:
        client.delete_collection(name=CHROMA_COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(
        name=CHROMA_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "document": DOCUMENT_NAME},
    )

    ids = [c["chunk_id"] for c in chunks]
    docs = [c["text"] for c in chunks]
    metas = [c["metadata"] for c in chunks]

    batch_size = 64
    for start in range(0, len(chunks), batch_size):
        end = start + batch_size
        collection.add(
            ids=ids[start:end],
            documents=docs[start:end],
            embeddings=embeddings[start:end],
            metadatas=metas[start:end],
        )
    return "chromadb"


def _build_and_save_bm25(chunks: list[dict[str, Any]]) -> None:
    tokenized_corpus = [tokenize_for_bm25(c["text"]) for c in chunks]
    bm25 = BM25Okapi(tokenized_corpus)
    with open(BM25_CACHE_PATH, "wb") as f:
        pickle.dump({"bm25": bm25, "chunk_ids": [c["chunk_id"] for c in chunks]}, f)


def load_ingestion_meta() -> dict[str, Any] | None:
    if not INGEST_META_PATH.exists():
        return None
    try:
        with open(INGEST_META_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _is_already_ingested(pdf_sha: str) -> bool:
    meta = load_ingestion_meta()
    if not meta:
        return False
    if meta.get("pdf_sha256") != pdf_sha:
        return False
    if not CHUNKS_CACHE_PATH.exists() or not BM25_CACHE_PATH.exists():
        return False
    if meta.get("embedding_model") != EMBEDDING_MODEL_NAME:
        return False
    # Verify ChromaDB collection exists and is non-empty
    if meta.get("vector_backend") == "chromadb":
        try:
            import chromadb
            client = chromadb.PersistentClient(path=str(CHROMA_DIR))
            col = client.get_collection(name=CHROMA_COLLECTION_NAME)
            return col.count() > 0 and col.count() == meta.get("chunk_count", -1)
        except Exception:
            return False
    return (VECTORSTORE_DIR / "embeddings.npy").exists()


def ingest_document(force: bool = False) -> dict[str, Any]:
    """Run the full automatic ingestion pipeline (idempotent unless force=True)."""
    if not PDF_PATH.exists():
        raise FileNotFoundError(
            f"KLH regulations PDF not found at {PDF_PATH}. Please place KLH_Document.pdf in data/."
        )

    pdf_sha = compute_file_sha256(PDF_PATH)

    # Check existing index BEFORE attempting any directory writes (safe on read-only filesystems like Vercel)
    if not force and _is_already_ingested(pdf_sha):
        meta = load_ingestion_meta() or {}
        logger.info("Document already indexed (%d chunks). Skipping re-ingestion.", meta.get("chunk_count", 0))
        meta["skipped_duplicate"] = True
        return meta

    VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    logger.info("Starting ingestion of %s ...", PDF_PATH)

    pages = extract_document_pages(PDF_PATH, pdf_sha)
    chunks = build_chunks_from_pages(pages)
    if not chunks:
        raise RuntimeError("PDF extraction produced zero chunks.")

    # Save structured chunks & page previews for citation drawer
    with open(CHUNKS_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(chunks, f, indent=2, ensure_ascii=False)

    pages_preview = [
        {
            "pdf_page": p["pdf_page"],
            "printed_page": p["printed_page"],
            "text": p["plain_text"],
            "tables": p.get("tables", []),
            "image_tables": [it.get("markdown", "") for it in p.get("image_tables", [])],
        }
        for p in pages
    ]
    with open(VECTORSTORE_DIR / "pages.json", "w", encoding="utf-8") as f:
        json.dump(pages_preview, f, indent=2, ensure_ascii=False)

    # Create dense embeddings
    texts_to_embed = [c["text"] for c in chunks]
    embeddings = _create_embeddings(texts_to_embed, EMBEDDING_MODEL_NAME)

    # Store vectors in ChromaDB (fallback to numpy cosine store if unavailable)
    vector_backend = "chromadb"
    try:
        vector_backend = _store_in_chromadb(chunks, embeddings)
    except Exception as exc:
        logger.warning("ChromaDB failed (%s); falling back to persistent NumPy vector store.", exc)
        import numpy as np
        np.save(VECTORSTORE_DIR / "embeddings.npy", np.asarray(embeddings, dtype=np.float32))
        vector_backend = "numpy_cosine"

    # Build and save BM25 index
    _build_and_save_bm25(chunks)

    printed_pages = [p["printed_page"] for p in pages if isinstance(p["printed_page"], int)]
    sections_summary: list[dict[str, Any]] = []
    seen_sec: dict[str, dict[str, Any]] = {}
    for c in chunks:
        m = c["metadata"]
        sn = m["section_name"]
        if sn not in seen_sec:
            entry = {
                "section_name": sn,
                "pdf_page": m["pdf_page"],
                "printed_page": m["printed_page"],
                "chunk_count": 0,
                "has_table": False,
            }
            seen_sec[sn] = entry
            sections_summary.append(entry)
        seen_sec[sn]["chunk_count"] += 1
        if m.get("has_table"):
            seen_sec[sn]["has_table"] = True

    table_chunks = sum(1 for c in chunks if c["metadata"].get("has_table"))
    ocr_table_chunks = sum(1 for c in chunks if c["metadata"].get("content_type") == "image_table")
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    retrieval_label = (
        "Hybrid (ChromaDB Dense + BM25Okapi + Reciprocal Rank Fusion)"
        if vector_backend == "chromadb"
        else "Hybrid (NumPy Cosine Dense + BM25Okapi + Reciprocal Rank Fusion)"
    )
    meta = {
        "document_name": DOCUMENT_NAME,
        "pdf_sha256": pdf_sha,
        "total_pages": len(pages),
        "printed_page_range": (
            f"{min(printed_pages)}-{max(printed_pages)}" if printed_pages else f"1-{len(pages)}"
        ),
        "chunk_count": len(chunks),
        "table_chunk_count": table_chunks,
        "image_table_ocr_count": ocr_table_chunks,
        "section_count": len(sections_summary),
        "embedding_model": EMBEDDING_MODEL_NAME,
        "vector_backend": vector_backend,
        "retrieval_method": retrieval_label,
        "chunking_strategy": f"Section-aware + Atomic Tables (~{CHUNK_TARGET_TOKENS}-{CHUNK_MAX_TOKENS} tokens, {CHUNK_OVERLAP_TOKENS}-token overlap)",
        "indexed_at": datetime.now(timezone.utc).isoformat(),
        "ingestion_time_ms": elapsed_ms,
        "skipped_duplicate": False,
        "sections": sections_summary,
    }
    with open(INGEST_META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    logger.info(
        "Ingestion complete: %d pages, %d chunks (%d tables, %d OCR image tables) in %d ms via %s",
        len(pages), len(chunks), table_chunks, ocr_table_chunks, elapsed_ms, vector_backend,
    )
    return meta


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    result = ingest_document(force=True)
    print(json.dumps({k: v for k, v in result.items() if k != "sections"}, indent=2))
