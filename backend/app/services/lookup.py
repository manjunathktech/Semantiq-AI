"""Exact identifier lookup (roll number, enrollment number ...) over the FULL extracted text.

Vector similarity cannot reliably find an exact number, so for identifier questions we search the stored
page text of the user's own documents and only return rows that really contain the identifier.
Pure python + SQLAlchemy (no LLM / vector store imports) so it is unit-testable.
"""
import bisect, logging, re
from dataclasses import dataclass, field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from ..models import Document, DocumentPage
from .extract import MIN_PAGE_CHARS, is_header_row

log = logging.getLogger("Semantiq AI")

# ------------------------------------------------------------------ detecting identifiers
KEYWORDS = re.compile(r"\b(roll|enrol\w*|registration|regd|reg\.?\s?no|seat|hall\s?ticket|student\s?id|admit\s?card)\b", re.I)
TOKEN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_/\-]*[A-Za-z0-9])?")
DATE = re.compile(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}$")


@dataclass(frozen=True)
class Identifier:
    raw: str     # as the user typed it
    norm: str    # upper-case letters+digits only
    kind: str    # "enrollment number" | "roll number"

    def masked(self) -> str:        # never write full identifiers to the logs
        return "…" + self.norm[-4:]


def extract_identifiers(question: str) -> list[Identifier]:
    has_kw = bool(KEYWORDS.search(question))
    min_digits = 4 if has_kw else 7
    out, seen = [], set()
    for m in TOKEN.finditer(question):
        tok = m.group(0)
        if sum(c.isdigit() for c in tok) < min_digits or DATE.match(tok):
            continue
        norm = re.sub(r"[^A-Za-z0-9]", "", tok).upper()
        if len(norm) < 5 or norm in seen:
            continue
        seen.add(norm)
        out.append(Identifier(tok, norm, "enrollment number" if norm[0].isalpha() else "roll number"))
    return out


# --------------------------------------------------------------------- exact matching
_ZW = "\u200b-\u200d\u00ad\ufeff"
SEPARATORS = {            # tier -> separator allowed BETWEEN characters of the identifier
    1: "",                                            # exact, contiguous
    2: rf"[ \t\u00a0\-{_ZW}]?",                       # spacing / hyphen / zero-width differences
    3: rf"[ \t\r\n\u00a0\-{_ZW}]{{0,2}}",             # identifier wrapped over a line break
}
TIER_NAME = {1: "exact", 2: "normalized (spacing/hyphens ignored)", 3: "normalized (line break ignored)"}
_JOIN = "-_/."


def _regex(ident: Identifier, tier: int):
    sep = SEPARATORS[tier]
    return re.compile(sep.join(re.escape(c) for c in ident.norm), re.I)


def _boundary_ok(text: str, s: int, e: int, ident: Identifier) -> bool:
    """The match must be a whole token: not a piece of a longer number/code."""
    ascii_alnum = lambda c: c.isascii() and c.isalnum()
    if s > 0:
        p = text[s - 1]
        if ascii_alnum(p):
            return False
        if p in _JOIN and ident.norm[0].isdigit() and s > 1 and text[s - 2].isdigit():
            return False                         # e.g. 5-20260010194
    if e < len(text):
        n = text[e]
        if ascii_alnum(n):
            return False
        if n in _JOIN and ident.norm[-1].isdigit() and e + 1 < len(text) and text[e + 1].isdigit():
            return False                         # e.g. 20260010194-5 / 20260010194.5
    return True


def find_in_text(text: str, ident: Identifier, tier: int) -> list[tuple]:
    """-> [(line_start, line_end, matched_text)] for whole-token matches."""
    starts, pos = [], 0
    for ln in text.split("\n"):
        starts.append(pos); pos += len(ln) + 1
    hits = []
    for m in _regex(ident, tier).finditer(text):
        if _boundary_ok(text, m.start(), m.end(), ident):
            hits.append((bisect.bisect_right(starts, m.start()) - 1,
                         bisect.bisect_right(starts, max(m.start(), m.end() - 1)) - 1, m.group(0)))
    return hits


# ----------------------------------------------------------------------- records
@dataclass
class Record:
    document_id: str
    file_name: str
    page: int | None
    tier: int
    idents: set = field(default_factory=set)       # Identifier.norm values found in this row
    header: list = field(default_factory=list)     # nearest table header line(s)
    lines: list = field(default_factory=list)      # the matched row (+ wrapped continuation lines)
    matched_text: list = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


_LONG_ID = re.compile(r"[A-Za-z]{0,5}\d{6,}")


def _cells(line: str) -> int:
    return line.count(" | ")


def _record_lines(lines: list[str], ls: int, le: int) -> tuple[int, int]:
    """Expand the matched row with wrapped continuation lines (e.g. a name that wraps), but never into
    another student's row (other long identifier / same column layout / header)."""
    shape = max(_cells(lines[i]) for i in range(ls, le + 1))
    def is_cont(i):
        l = lines[i]
        if not l.strip() or is_header_row(l) or _LONG_ID.search(l):
            return False
        return not (shape >= 2 and _cells(l) == shape)
    s, e = ls, le
    if s > 0 and is_cont(s - 1):
        s -= 1
    for _ in range(2):
        if e + 1 < len(lines) and is_cont(e + 1):
            e += 1
        else:
            break
    return s, e


def _find_header(pages: list, pi: int, li: int) -> list[str]:
    """Nearest header row above the match: same page first, then earlier pages."""
    for p in range(pi, -1, -1):
        lines = pages[p][1].split("\n")
        for i in range((li - 1) if p == pi else len(lines) - 1, -1, -1):
            if is_header_row(lines[i]):
                hdr = [lines[i]]
                if i > 0 and is_header_row(lines[i - 1]):
                    hdr.insert(0, lines[i - 1])
                return hdr
    return []


# ---------------------------------------------------------------------- storing text
def store_pages(db: Session, user_id: str, document_id: str, pages: list) -> None:
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
    for seq, (page, text) in enumerate(pages):
        db.add(DocumentPage(document_id=document_id, user_id=user_id, seq=seq, page_number=page, text=text))
    db.commit()


def delete_pages(db: Session, document_id: str) -> None:
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
    db.commit()


# ---------------------------------------------------------------------- the search
@dataclass
class LookupResult:
    status: str                       # found | not_found | unavailable | no_documents
    identifiers: list
    records: list = field(default_factory=list)
    docs_searched: int = 0
    pages_searched: int = 0
    unreadable_pages: int = 0
    legacy_docs: list = field(default_factory=list)   # Ready documents indexed before exact search existed
    note: str = ""


def search(db: Session, user_id: str, question: str, document_ids: list | None = None) -> LookupResult | None:
    """None => not an identifier question (caller uses normal RAG)."""
    idents = extract_identifiers(question)
    if not idents:
        return None

    stmt = select(Document).where(Document.user_id == user_id, Document.status == "Ready")
    if document_ids:
        stmt = stmt.where(Document.id.in_(document_ids))
    docs = db.scalars(stmt.order_by(Document.created_at)).all()
    res = LookupResult("not_found", idents, docs_searched=0)
    if not docs:
        res.status = "no_documents"
        return res

    corpus = []   # (doc, [(page_number, text)])
    for d in docs:
        rows = db.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id, DocumentPage.user_id == user_id)
                          .order_by(DocumentPage.seq)).all()
        if not rows:
            res.legacy_docs.append(d.file_name); continue
        corpus.append((d, [(r.page_number, r.text) for r in rows]))
    res.docs_searched = len(corpus)
    res.pages_searched = sum(len(p) for _, p in corpus)
    res.unreadable_pages = sum(1 for _, ps in corpus for _, t in ps if len(t.strip()) < MIN_PAGE_CHARS)
    log.info("Exact lookup: %d identifier(s), docs_searched=%d pages_searched=%d legacy_docs=%d",
             len(idents), res.docs_searched, res.pages_searched, len(res.legacy_docs))
    if not corpus:
        res.status = "unavailable"
        return res

    hits = []          # (doc, page_index, ls, le, ident, tier, matched_text)
    for ident in idents:
        found = False
        for tier in (1, 2, 3):
            for d, pages in corpus:
                for pi, (_, text) in enumerate(pages):
                    for ls, le, mt in find_in_text(text, ident, tier):
                        hits.append((d, pi, ls, le, ident, tier, mt)); found = True
            if found:
                break
        log.info("Identifier %s (%s) found in extracted text: %s%s", ident.masked(), ident.kind, found,
                 f" [{TIER_NAME[tier]}]" if found else "")

    pages_by_doc = {d.id: pages for d, pages in corpus}
    records: dict = {}
    for d, pi, ls, le, ident, tier, mt in hits:
        lines = pages_by_doc[d.id][pi][1].split("\n")
        s, e = _record_lines(lines, ls, le)
        key = next((k for k in records if k[0] == d.id and k[1] == pi and not (e < k[2] or s > k[3])), None)
        if key is None:
            key = (d.id, pi, s, e)
            records[key] = Record(d.id, d.file_name, pages_by_doc[d.id][pi][0], tier,
                                  header=_find_header(pages_by_doc[d.id], pi, s), lines=lines[s:e + 1])
        rec = records[key]
        rec.idents.add(ident.norm); rec.matched_text.append(mt); rec.tier = max(rec.tier, tier)

    recs = list(records.values())
    if len(idents) > 1:
        both = [r for r in recs if len(r.idents) == len(idents)]
        if both:
            recs = both
        elif recs:
            res.note = "The identifiers you gave were found in DIFFERENT rows, so they do not belong to one verified record."
    res.records = recs[:5]
    res.status = "found" if res.records else "not_found"
    return res


# --------------------------------------------------------------- building the answer
def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def fields_from_row(header: list, row: str) -> list | None:
    """Deterministic header->cell mapping when the column count matches exactly."""
    if len(header) != 1:
        return None
    h = [c.strip() for c in header[0].split(" | ")]
    r = [c.strip() for c in row.split(" | ")]
    if len(h) >= 2 and len(h) == len(r):
        return [{"label": a, "value": b} for a, b in zip(h, r) if b]
    return None


def verified(fields, record_text: str) -> list:
    """Keep only fields whose value appears VERBATIM in the record - nothing invented."""
    rec = _squash(record_text)
    out = []
    for f in fields or []:
        v = str(f.get("value", "")).strip()
        if v and _squash(v) in rec:
            out.append({"label": str(f.get("label", "")).strip() or "Field", "value": v})
    return out


def format_answer(res: LookupResult, extract_fields=None) -> tuple[str, list]:
    """-> (markdown answer, sources). Uses only text that exists in the stored document."""
    asked = " and ".join(f"{i.kind} {i.raw}" for i in res.identifiers)
    if res.status == "no_documents":
        return "You haven't added any documents yet. Add a document with the + button and I'll search it.", []
    if res.status == "unavailable":
        names = ", ".join(res.legacy_docs[:3])
        return (f"I can't run an exact search yet: {names} {'was' if len(res.legacy_docs) == 1 else 'were'} indexed "
                "before exact-ID search existed. Delete and re-upload the document, then ask again."), []
    if res.status == "not_found":
        msg = (f"I could not locate a matching record for {asked}. I searched the full extracted text of "
               f"{res.pages_searched} page(s) in {res.docs_searched} document(s) for an exact match, so this is not a guess.")
        if res.unreadable_pages:
            msg += (f" Note: {res.unreadable_pages} page(s) had little or no readable text (scanned pages?), "
                    "so the record could be on a page that could not be read. Enable OCR and re-upload to rule this out.")
        if res.legacy_docs:
            msg += f" Not searched (indexed before exact search existed, re-upload them): {', '.join(res.legacy_docs[:3])}."
        return msg, []

    parts, sources = [], []
    for n, r in enumerate(res.records, 1):
        title = f"**Match found** in *{r.file_name}*" + (f", page {r.page}" if r.page else "")
        if len(res.records) > 1:
            title = f"**Match {n} of {len(res.records)}** in *{r.file_name}*" + (f", page {r.page}" if r.page else "")
        block = [title + "."]
        fields = fields_from_row(r.header, r.text) if len(r.lines) == 1 else None
        if not fields and extract_fields:
            try:
                fields = verified(extract_fields("\n".join(r.header), r.text), r.text)
            except Exception:
                log.exception("field extraction failed; showing the raw record only")
        if fields:
            block.append("\n".join(f"- **{f['label']}:** {f['value']}" for f in fields))
        raw = "\n".join(r.header + r.lines)
        block.append("Record exactly as it appears in the document:\n```text\n" + raw + "\n```")
        if r.tier > 1:
            block.append(f"_Matched after ignoring spacing/line-break differences in the identifier ({TIER_NAME[r.tier]})._")
        parts.append("\n\n".join(block))
        sources.append({"file_name": r.file_name, "page": r.page, "document_id": r.document_id,
                        "snippet": raw[:2000], "score": 1.0})
    if res.note:
        parts.append("⚠️ " + res.note)
    return "\n\n---\n\n".join(parts), sources
