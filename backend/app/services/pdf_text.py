"""Full-text extraction for exact search: per-page text, tables, and OCR for scanned pages.

Stdlib + pdfplumber/pypdf/pypdfium2/pytesseract (the last two only imported when OCR is needed).
Deliberately independent from app.config so it is easy to unit-test.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

log = logging.getLogger("Semantiq AI.extract")


@dataclass
class OcrOptions:
    enabled: bool = True
    dpi: int = 300
    lang: str = "eng"
    tesseract_cmd: str = ""      # e.g. C:\Program Files\Tesseract-OCR\tesseract.exe
    min_chars: int = 25          # pages with fewer letters/digits than this are treated as scanned
    min_chars_with_images: int = 200


@dataclass
class PageText:
    number: int
    text: str
    tables: list = field(default_factory=list)
    method: str = "text"         # "text" | "ocr" | "empty"


@dataclass
class ExtractResult:
    pages: list[PageText]
    engine: str = ""
    ocr_pages: int = 0
    empty_pages: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def char_count(self) -> int:
        return sum(len(p.text) for p in self.pages)


_CID = re.compile(r"\(cid:\d+\)")


def _alnum(s: str) -> int:
    return sum(c.isalnum() for c in s)


def needs_ocr(text: str, has_images: bool, opts: OcrOptions) -> bool:
    t = text or ""
    n = _alnum(t)
    if n < opts.min_chars:
        return True
    if has_images and n < opts.min_chars_with_images:
        return True
    # Fonts without a usable ToUnicode map extract as "(cid:123)" or U+FFFD garbage.
    garbage = sum(len(m) for m in _CID.findall(t)) + t.count("\ufffd")
    return garbage / max(len(t), 1) > 0.2


class _Ocr:
    """Lazy OCR engine: PDFium rasterises pages (pip-only, no poppler), Tesseract reads them."""

    def __init__(self, path: str, opts: OcrOptions):
        self.path, self.opts = path, opts
        self._pdf = None
        self.available: bool | None = None
        self.reason = ""

    def _init(self):
        try:
            import pypdfium2 as pdfium
            import pytesseract
            if self.opts.tesseract_cmd:
                pytesseract.pytesseract.tesseract_cmd = self.opts.tesseract_cmd
            pytesseract.get_tesseract_version()
            self._pdf = pdfium.PdfDocument(self.path)
            self._pyt = pytesseract
            self.available = True
        except Exception as e:  # missing package or missing tesseract binary
            self.available, self.reason = False, f"{type(e).__name__}: {e}"
            log.warning("OCR unavailable (%s). Install Tesseract and set TESSERACT_CMD if needed.", self.reason)

    def page_text(self, index: int) -> str:
        if self.available is None:
            self._init()
        if not self.available:
            return ""
        try:
            img = self._pdf[index].render(scale=self.opts.dpi / 72).to_pil()
            return self._pyt.image_to_string(img, lang=self.opts.lang, config="--psm 6") or ""
        except Exception:
            log.exception("OCR failed on page %d", index + 1)
            return ""

    def close(self):
        try:
            if self._pdf is not None:
                self._pdf.close()
        except Exception:
            pass


def _extract_with_pdfplumber(path: str):
    import pdfplumber
    out = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            try:
                text = page.extract_text() or ""
            except Exception:
                log.exception("text extraction failed on page %s", page.page_number)
                text = ""
            try:
                tables = page.extract_tables() or []
            except Exception:
                tables = []
            out.append((page.page_number, text, tables, bool(page.images)))
            try:
                page.flush_cache()
            except Exception:
                pass
    return out


def _extract_with_pypdf(path: str):
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        reader.decrypt("")
    out = []
    for i, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        try:
            has_img = len(page.images) > 0
        except Exception:
            has_img = False
        out.append((i, text, [], has_img))
    return out


def extract_pdf(path: str, opts: OcrOptions | None = None) -> ExtractResult:
    """Extract per-page text and tables; OCR pages that have no usable text layer."""
    opts = opts or OcrOptions()
    engine = "pdfplumber"
    try:
        raw = _extract_with_pdfplumber(path)
    except Exception:
        log.exception("pdfplumber failed; falling back to pypdf")
        engine = "pypdf"
        raw = _extract_with_pypdf(path)

    res = ExtractResult(pages=[], engine=engine)
    ocr = _Ocr(path, opts) if opts.enabled else None
    try:
        for number, text, tables, has_images in raw:
            method = "text"
            if needs_ocr(text, has_images, opts):
                if ocr is not None:
                    ocr_text = ocr.page_text(number - 1)
                    if _alnum(ocr_text) > _alnum(text):
                        text, tables, method = ocr_text, [], "ocr"
                        res.ocr_pages += 1
                if method != "ocr" and _alnum(text) < opts.min_chars:
                    method = "empty"
                    res.empty_pages += 1
            res.pages.append(PageText(number, text, tables, method))
    finally:
        if ocr is not None:
            ocr.close()
    if ocr is not None and ocr.available is False and res.empty_pages:
        res.warnings.append(f"OCR unavailable: {ocr.reason}")
    log.info("PDF extraction: engine=%s pages=%d chars=%d text_ok=%s ocr_pages=%d empty_pages=%d",
             engine, res.page_count, res.char_count, res.char_count > 0, res.ocr_pages, res.empty_pages)
    return res


def from_plain_pages(pages: list[tuple]) -> ExtractResult:
    """Wrap (page_label|None, text) pairs from non-PDF parsers (docx, pptx, txt, csv)."""
    out = []
    for i, (label, text) in enumerate(pages, 1):
        try:
            number = int(label) if label not in (None, "") else i
        except (TypeError, ValueError):
            number = i
        out.append(PageText(number, text or "", [], "text" if (text or "").strip() else "empty"))
    res = ExtractResult(pages=out, engine="parser", empty_pages=sum(p.method == "empty" for p in out))
    log.info("Document extraction: pages=%d chars=%d", res.page_count, res.char_count)
    return res


def chunk_lines(text: str, max_chars: int = 1200, overlap_lines: int = 2) -> list[str]:
    """Chunk on line boundaries so a table row (name + roll + marks) is never split mid-row."""
    lines = [l for l in (text or "").split("\n") if l.strip()]
    chunks, cur, size = [], [], 0
    for line in lines:
        if cur and size + len(line) + 1 > max_chars:
            chunks.append("\n".join(cur))
            cur = cur[-overlap_lines:] if overlap_lines else []
            size = sum(len(l) + 1 for l in cur)
        cur.append(line[:max_chars])
        size += len(line) + 1
    if cur:
        chunks.append("\n".join(cur))
    return chunks
