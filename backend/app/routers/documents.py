import logging, os, re, tempfile
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..database import get_db
from ..models import Document, Folder, User
from ..security import current_user
from ..services import extract, lookup, rag

log = logging.getLogger("Semantiq AI")
router = APIRouter(prefix="/api", tags=["documents"])

def safe_name(n: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(n.replace("\\", "/")))[:200] or "file"

def doc_json(d: Document):
    return {"id": d.id, "folder_id": d.folder_id, "file_name": d.file_name, "file_type": d.file_type,
            "size_bytes": d.size_bytes, "status": d.status, "error": d.error,
            "chunk_count": d.chunk_count, "created_at": d.created_at.isoformat()}

def process(db: Session, user: User, doc: Document, data: bytes):
    suffix = os.path.splitext(doc.file_name)[1]
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
            f.write(data); tmp = f.name
        res = extract.extract_document(tmp, doc.file_type, doc.file_name)      # full text, rows kept intact, OCR if scanned
        lookup.store_pages(db, user.id, doc.id, res.pages)                      # for exact roll-number / ID search
        doc.chunk_count = rag.ingest(user.id, doc.id, doc.file_name, doc.file_type, tmp, pages=res.pages)
        doc.status, doc.error = "Ready", None
        log.info("Document ready: file=%s pages=%d chars=%d chunks=%d", doc.file_name, len(res.pages), res.chars, doc.chunk_count)
    except Exception as e:
        log.exception("ingest failed")
        db.rollback()
        try: lookup.delete_pages(db, doc.id)
        except Exception: db.rollback()
        doc.status, doc.error = "Failed", str(e)[:300]
    finally:
        if tmp and os.path.exists(tmp): os.remove(tmp)
    db.commit()

@router.post("/folders")
async def add_folder(name: str = Form(...), files: list[UploadFile] = File(...),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    fname_ = safe_name(name)[:100]
    folder = db.scalar(select(Folder).where(Folder.user_id == user.id, Folder.name == fname_))
    if not folder:
        folder = Folder(user_id=user.id, name=fname_)
        db.add(folder); db.flush()
    docs, skipped = [], []
    for f in files:
        fname = safe_name(f.filename or "file")
        ext = os.path.splitext(fname)[1].lower()
        data = await f.read()
        if ext not in rag.ALLOWED:
            skipped.append({"file": fname, "reason": "Unsupported type"}); continue
        if len(data) > settings.MAX_FILE_MB * 1024 * 1024:
            skipped.append({"file": fname, "reason": f"Over {settings.MAX_FILE_MB} MB"}); continue
        d = Document(user_id=user.id, folder_id=folder.id, file_name=fname, file_type=ext[1:], size_bytes=len(data))
        db.add(d); db.commit()
        process(db, user, d, data)
        docs.append(d)
    return {"folder": {"id": folder.id, "name": folder.name},
            "documents": [doc_json(d) for d in docs], "skipped": skipped,
            "total_chunks": sum(d.chunk_count for d in docs)}

@router.get("/documents")
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    folders = db.scalars(select(Folder).where(Folder.user_id == user.id).order_by(Folder.created_at.desc())).all()
    docs = db.scalars(select(Document).where(Document.user_id == user.id)).all()
    return {"folders": [{"id": f.id, "name": f.name,
                         "documents": [doc_json(d) for d in docs if d.folder_id == f.id]} for f in folders]}

class RenameIn(BaseModel):
    file_name: str

def owned_doc(db, user, doc_id) -> Document:
    d = db.scalar(select(Document).where(Document.id == doc_id))
    if not d: raise HTTPException(404, "Document not found")
    if d.user_id != user.id: raise HTTPException(403, "Not allowed")
    return d

@router.patch("/documents/{doc_id}")
def rename(doc_id: str, data: RenameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, user, doc_id)
    d.file_name = safe_name(data.file_name); db.commit()
    return doc_json(d)

@router.delete("/documents/{doc_id}")
def delete(doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, user, doc_id)
    try:
        rag.delete_doc_vectors(user.id, d.id, d.chunk_count)
    except Exception:
        log.exception("vector delete failed")
        raise HTTPException(502, "Could not remove document vectors. Please try again.")
    lookup.delete_pages(db, d.id)
    db.delete(d); db.commit()
    return {"ok": True}
