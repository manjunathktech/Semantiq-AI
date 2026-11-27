"""Text extraction that keeps table rows intact, with OCR fallback.

Kept free of heavy imports (llama_index, pinecone, groq) so it can be unit-tested on its own.
"""
import logging, os, re, statistics
from dataclasses import dataclass

log = logging.getLogger("Semantiq AI")

MIN_PAGE_CHARS = 25          # fewer characters than this on a page => treat the page as scanned/empty
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")   # NUL etc. (Postgres rejects \x00)

HEADER_WORDS = {
    "name", "roll", "enrollment", "enrolment", "enroll", "marks", "mark", "result", "status", "total", "grade",
    "sr", "sno", "serial", "subject", "percentage", "percent", "sgpa", "cgpa", "division", "remarks", "father",
    "candidate", "seat", "obtained", "max", "regd", "registration", "course", "branch", "semester", "gender", "dob",
}


def clean(text: str) -> str:
    return _CTRL.sub("", (text or "").replace("\r\n", "\n").replace("\r", "\n"))


def is_header_row(line: str) -> bool:
    """A table header row: several distinct column-title words and almost no digits."""
    words = set(re.findall(r"[a-z]+", line.lower())) & HEADER_WORDS
    digits = sum(c.isdigit() for c in line)
    return len(words) >= 2 and digits <= max(2, len(line) // 10)


@dataclass
class Extraction:
    pages: list            # [(page_number|None, text)]
    method: str
    page_count: int
    ocr_pages: int = 0

    @property
    def chars(self) -> int:
        return sum(len(t) for _, t in self.pages)


# --------------------------------------------------------------------------- PDF
def _rows_from_words(words) -> list[str]:
    """Rebuild visual rows from word boxes so a table row stays on ONE line:
    'name | roll | enrollment | marks | result'. Cells are separated by ' | ' when the gap is wide."""
    ws = [w for w in words if str(w[4]).strip()]
    if not ws:
        return []
    heights = [w[3] - w[1] for w in ws if w[3] - w[1] > 0]
    med = statistics.median(heights) if heights else 10.0
    tol = med * 0.55
    centre = lambda w: (w[1] + w[3]) / 2
    ws.sort(key=lambda w: (centre(w), w[0]))
    rows, cur = [], [ws[0]]
    cy = centre(ws[0])
    for w in ws[1:]:
        if abs(centre(w) - cy) <= tol:
            cur.append(w); cy = sum(centre(x) for x in cur) / len(cur)
        else:
            rows.append(cur); cur = [w]; cy = centre(w)
    rows.append(cur)
    out = []
    for r in rows:
        r.sort(key=lambda w: w[0])
        parts = [str(r[0][4])]
        for prev, w in zip(r, r[1:]):
            parts.append(" | " if w[0] - prev[2] > med * 1.0 else " ")
            parts.append(str(w[4]))
        out.append("".join(parts))
    return out


def _page_text(page, textpage=None) -> str:
    words = page.get_text("words", textpage=textpage) if textpage is not None else page.get_text("words")
    return clean("\n".join(_rows_from_words(words)))


def _ocr_page(page) -> str:
    """Local OCR through PyMuPDF + Tesseract. Raises if Tesseract is not installed."""
    tp = page.get_textpage_ocr(language=os.getenv("OCR_LANG", "eng"), dpi=300, full=True)
    return _page_text(page, tp)


def _extract_pdf(path: str, name: str) -> Extraction:
    import pymupdf
    doc = pymupdf.open(path)
    try:
        if doc.needs_pass:
            raise ValueError("This PDF is password-protected. Remove the password and upload it again.")
        n = doc.page_count
        pages = [[i + 1, _page_text(doc[i])] for i in range(n)]
        low = [i for i, (_, t) in enumerate(pages) if len(t.strip()) < MIN_PAGE_CHARS]
        log.info("PDF text layer: file=%s pages=%d pages_with_text=%d pages_needing_ocr=%d chars=%d",
                 name, n, n - len(low), len(low), sum(len(t) for _, t in pages))

        ocr_done = 0
        if low:
            try:
                for i in low:
                    pages[i][1] = _ocr_page(doc[i])
                    ocr_done += bool(pages[i][1].strip())
                log.info("Local OCR (Tesseract): file=%s pages_ocr=%d/%d", name, ocr_done, len(low))
            except Exception as e:   # Tesseract missing or failed
                log.warning("Local OCR unavailable for %s: %s", name, str(e)[:200])

        still_low = [i for i, (_, t) in enumerate(pages) if len(t.strip()) < MIN_PAGE_CHARS]
        method = "pdf-text" if not low else ("pdf-text+ocr" if ocr_done else "pdf-text")
        result = Extraction([(p, t) for p, t in pages], method, n, ocr_done)

        if still_low and n and len(still_low) == n:          # nothing readable at all -> try cloud OCR
            alt = _llamaparse_fallback(path, name)
            if alt and alt.chars > result.chars:
                result = alt
    finally:
        doc.close()

    if result.chars < MIN_PAGE_CHARS:
        raise ValueError("No text could be extracted from this PDF. It looks scanned: install Tesseract OCR "
                         "(see README) or set LLAMA_PARSE_API_KEY, then upload it again.")
    unreadable = sum(1 for _, t in result.pages if len(t.strip()) < MIN_PAGE_CHARS)
    if unreadable:
        log.warning("file=%s: %d of %d pages have little/no readable text (scanned pages without OCR?)",
                    name, unreadable, result.page_count)
    return result


def _llamaparse_fallback(path: str, name: str):
    from ..config import settings
    if not settings.LLAMA_PARSE_API_KEY:
        return None
    try:
        from .rag import parse
        pages = [(_as_int(p), clean(t)) for p, t in parse(path)]
        log.info("LlamaParse OCR fallback: file=%s sections=%d", name, len(pages))
        return Extraction(pages, "llamaparse", len(pages), ocr_pages=len(pages))
    except Exception as e:
        log.warning("LlamaParse fallback failed for %s: %s", name, str(e)[:200])
        return None


# ------------------------------------------------------------------ other formats
def _as_int(p):
    try:
        return int(p)
    except (TypeError, ValueError):
        return None


def _extract_generic(path: str, ext: str, name: str) -> Extraction:
    if ext in ("txt", "csv"):
        raw = open(path, "rb").read()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        pages = [(None, clean(text))]
        method = ext
    else:                                    # docx / pptx / images -> existing parser (LlamaParse or local reader)
        from .rag import parse
        pages = [(_as_int(p), clean(t)) for p, t in parse(path)]
        method = "parser"
    res = Extraction(pages, method, len(pages))
    if res.chars < 1 or not any(t.strip() for _, t in pages):
        raise ValueError("No text could be extracted from this file")
    return res


def extract_document(path: str, file_type: str, name: str = "") -> Extraction:
    ext = file_type.lower().lstrip(".")
    name = name or os.path.basename(path)
    res = _extract_pdf(path, name) if ext == "pdf" else _extract_generic(path, ext, name)
    log.info("Extraction done: file=%s method=%s pages=%d chars=%d ocr_pages=%d",
             name, res.method, res.page_count, res.chars, res.ocr_pages)
    return res


# --------------------------------------------------------------------- chunking
def _split_long(line: str, n: int) -> list[str]:
    out = []
    while len(line) > n:
        cut = line.rfind(" ", 0, n)
        cut = cut if cut > n * 0.5 else n
        out.append(line[:cut]); line = line[cut:].lstrip()
    if line:
        out.append(line)
    return out


def chunk_pages(pages, max_chars: int = 1100, overlap_lines: int = 2) -> list[tuple]:
    """Row-aware chunking: never cuts a table row in half, repeats the table header in every chunk."""
    out, last_header = [], None
    for page, text in pages:
        lines = [l for l in text.split("\n") if l.strip()]
        if not lines:
            continue
        header = next((l for l in lines if is_header_row(l)), None)
        if header:
            last_header = header
        header = header or last_header
        buf, size = [], 0
        def emit(b):
            body = list(b)
            if header and header not in body:
                body.insert(0, "Table header: " + header)
            out.append((page, "\n".join(body)))
        for ln in (p for l in lines for p in _split_long(l, max_chars)):
            if buf and size + len(ln) + 1 > max_chars:
                emit(buf)
                buf = buf[-overlap_lines:] if overlap_lines else []
                size = sum(len(x) + 1 for x in buf)
            buf.append(ln); size += len(ln) + 1
        if buf:
            emit(buf)
    return out
