import logging, os
from functools import lru_cache
from llama_index.core import SimpleDirectoryReader
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from pinecone import Pinecone, ServerlessSpec
from groq import Groq
from ..config import settings
from .extract import chunk_pages

log = logging.getLogger("Semantiq AI")
IMAGES = (".png", ".jpg", ".jpeg", ".webp")
ALLOWED = {".pdf", ".docx", ".txt", ".csv", ".pptx", *IMAGES}

def namespace(user_id: str) -> str:
    return f"user_{user_id}"

@lru_cache
def embedder():
    return HuggingFaceEmbedding(model_name=settings.EMBEDDING_MODEL)

@lru_cache
def index():
    pc = Pinecone(api_key=settings.PINECONE_API_KEY)
    name = settings.PINECONE_INDEX_NAME
    if name not in pc.list_indexes().names():
        dim = len(embedder().get_text_embedding("dim"))
        pc.create_index(name, dimension=dim, metric="cosine",
                        spec=ServerlessSpec(cloud="aws", region="us-east-1"))
    return pc.Index(name)

def parse(path: str):
    """Returns list of (page_number|None, text). Page numbers only if the parser supplies them."""
    if path.lower().endswith(IMAGES) and not settings.LLAMA_PARSE_API_KEY:
        raise ValueError("Reading photos needs LLAMA_PARSE_API_KEY (OCR). Add it to backend/.env and restart.")
    if settings.LLAMA_PARSE_API_KEY and path.lower().endswith((".pdf", ".docx", ".pptx", *IMAGES)):
        from llama_parse import LlamaParse
        docs = LlamaParse(api_key=settings.LLAMA_PARSE_API_KEY, result_type="markdown").load_data(path)
    else:
        docs = SimpleDirectoryReader(input_files=[path]).load_data()
    out = []
    for i, d in enumerate(docs):
        page = d.metadata.get("page_label") or d.metadata.get("page_number")
        out.append((page, d.text))
    return out

def ingest(user_id: str, doc_id: str, file_name: str, file_type: str, path: str, pages=None) -> int:
    """Chunk (row-aware) and embed. `pages` = text already extracted by services.extract; parsed here if omitted."""
    if pages is None:
        pages = parse(path)
    items = chunk_pages(pages)
    log.info("Chunking: file=%s pages=%d chunks=%d", file_name, len(pages), len(items))
    if not items:
        raise ValueError("No text could be extracted from this file")
    vecs = embedder().get_text_embedding_batch([c for _, c in items])
    records = [{"id": f"{doc_id}:{i}", "values": v, "metadata": {
        "user_id": user_id, "document_id": doc_id, "file_name": file_name, "file_path": file_name,
        "page_number": str(page) if page else "", "chunk_id": f"{doc_id}:{i}",
        "document_type": file_type, "text": chunk[:2000]}}
        for i, ((page, chunk), v) in enumerate(zip(items, vecs))]
    for s in range(0, len(records), 100):
        index().upsert(vectors=records[s:s + 100], namespace=namespace(user_id))
    return len(records)

def delete_doc_vectors(user_id: str, doc_id: str, n: int):
    ids = [f"{doc_id}:{i}" for i in range(n)]
    for s in range(0, len(ids), 500):
        index().delete(ids=ids[s:s + 500], namespace=namespace(user_id))

def delete_user_vectors(user_id: str):
    try:
        index().delete(delete_all=True, namespace=namespace(user_id))
    except Exception:
        log.exception("vector purge failed")

def retrieve(user_id: str, question: str, k: int = 5):
    q = embedder().get_query_embedding(question)
    res = index().query(vector=q, top_k=k, namespace=namespace(user_id),
                        filter={"user_id": {"$eq": user_id}}, include_metadata=True)
    return [{"file_name": m.metadata["file_name"], "page": m.metadata.get("page_number") or None,
             "document_id": m.metadata["document_id"], "snippet": m.metadata["text"], "score": m.score}
            for m in res.matches]

def stream_answer(question: str, sources: list, history: list):
    ctx = "\n\n".join(f"[{i+1}] ({s['file_name']}) {s['snippet']}" for i, s in enumerate(sources))
    system = ("You answer using ONLY the provided document context. If the answer is not in the context, say so. "
              "Do not cite sources inline; they are shown separately.\n\nContext:\n" + (ctx or "(no documents)"))
    msgs = [{"role": "system", "content": system}] + history + [{"role": "user", "content": question}]
    stream = Groq(api_key=settings.GROQ_API_KEY).chat.completions.create(
        model=settings.MODEL, messages=msgs, stream=True)
    for ev in stream:
        t = ev.choices[0].delta.content
        if t:
            yield t


def extract_fields(header: str, record: str):
    """Ask the LLM to split ONE verified record into label/value pairs. The caller keeps only values that
    appear verbatim in the record, so nothing can be invented."""
    import json, re
    prompt = ("Below is ONE row copied from a document (cells separated by ' | ') and, if available, its table header.\n"
              "Return ONLY JSON: {\"fields\":[{\"label\":...,\"value\":...}]}. Each value must be copied EXACTLY from the row, "
              "character for character. Use the header text as label when available. Skip anything not present. Do not add or guess.\n\n"
              f"Header:\n{header or '(none)'}\n\nRow:\n{record}")
    out = Groq(api_key=settings.GROQ_API_KEY).chat.completions.create(
        model=settings.MODEL, temperature=0, messages=[{"role": "user", "content": prompt}]).choices[0].message.content or ""
    m = re.search(r"\{.*\}", out, re.S)
    return json.loads(m.group(0)).get("fields", []) if m else []
