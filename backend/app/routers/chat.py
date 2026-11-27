import json, logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..database import get_db, SessionLocal
from ..models import Conversation, Message, User
from ..security import current_user
from ..services import lookup, rag

log = logging.getLogger("Semantiq AI")
router = APIRouter(prefix="/api/conversations", tags=["chat"])

def owned(db, user, cid) -> Conversation:
    c = db.get(Conversation, cid)
    if not c: raise HTTPException(404, "Conversation not found")
    if c.user_id != user.id: raise HTTPException(403, "Not allowed")
    return c

def conv_json(c): return {"id": c.id, "title": c.title, "created_at": c.created_at.isoformat(),
                          "updated_at": c.updated_at.isoformat()}

@router.get("")
def list_conversations(q: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc())
    if q:
        like = f"%{q}%"
        hit = select(Message.conversation_id).where(Message.content.ilike(like))
        stmt = stmt.where(Conversation.title.ilike(like) | Conversation.id.in_(hit))
    return [conv_json(c) for c in db.scalars(stmt).all()]

@router.post("")
def create(user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = Conversation(user_id=user.id); db.add(c); db.commit()
    return conv_json(c)

@router.get("/{cid}/messages")
def messages(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, user, cid)
    return [{"id": m.id, "role": m.role, "content": m.content, "sources": m.sources,
             "created_at": m.created_at.isoformat()} for m in c.messages]

@router.delete("/{cid}")
def delete(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(owned(db, user, cid)); db.commit()
    return {"ok": True}

class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    document_ids: list[str] | None = None      # optional: restrict the search to specific documents

@router.post("/{cid}/ask")
def ask(cid: str, data: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, user, cid)
    history = [{"role": m.role, "content": m.content} for m in c.messages[-6:]]
    if c.title == "New chat":
        c.title = data.question[:60]
    db.add(Message(conversation_id=c.id, role="user", content=data.question)); db.commit()
    user_id, conv_id, question, doc_ids = user.id, c.id, data.question, data.document_ids

    def gen():
        line = lambda t, d: json.dumps({"type": t, "data": d}) + "\n"
        answer, sources = "", []
        try:
            # 1) Identifier questions (roll / enrollment no.) -> exact search over the full extracted text.
            with SessionLocal() as s:
                lk = lookup.search(s, user_id, question, doc_ids)
            if lk is not None:
                answer, sources = lookup.format_answer(lk, rag.extract_fields)
                log.info("Exact lookup result returned to chat endpoint: status=%s records=%d", lk.status, len(lk.records))
                yield line("token", answer)
                yield line("sources", sources)
                return
            # 2) Everything else -> normal vector RAG.
            sources = rag.retrieve(user_id, question)
            for tok in rag.stream_answer(question, sources, history):
                answer += tok
                yield line("token", tok)
            yield line("sources", sources)
        except Exception:
            log.exception("chat failed")
            yield line("error", "Something went wrong. Please try again.")
        finally:
            if answer:
                with SessionLocal() as s:
                    s.add(Message(conversation_id=conv_id, role="assistant", content=answer, sources=sources))
                    cc = s.get(Conversation, conv_id)
                    if cc: cc.updated_at = datetime.now(timezone.utc)
                    s.commit()
    return StreamingResponse(gen(), media_type="application/x-ndjson")
