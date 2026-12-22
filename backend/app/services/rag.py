
import logging
from functools import lru_cache

from llama_index.core import SimpleDirectoryReader
from pinecone import Pinecone, ServerlessSpec
from groq import Groq

from ..config import settings
from .extract import chunk_pages

log = logging.getLogger("Semantiq AI")

IMAGES = (".png", ".jpg", ".jpeg", ".webp")
ALLOWED = {".pdf", ".docx", ".txt", ".csv", ".pptx", *IMAGES}

# Pinecone hosted embedding configuration
EMBEDDING_DIMENSION = 1024
EMBEDDING_BATCH_SIZE = 32


def namespace(user_id: str) -> str:
    return f"user_{user_id}"


@lru_cache
def pinecone_client():
    return Pinecone(api_key=settings.PINECONE_API_KEY)


def embed_texts(texts: list[str], input_type: str) -> list[list[float]]:
    """Generate embeddings using Pinecone hosted inference."""
    if not texts:
        return []

    pc = pinecone_client()
    vectors = []

    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start:start + EMBEDDING_BATCH_SIZE]

        response = pc.inference.embed(
            model=settings.EMBEDDING_MODEL,
            inputs=batch,
            parameters={
                "input_type": input_type,
                "truncate": "END"
            }
        )

        vectors.extend(item.values for item in response)

    return vectors


@lru_cache
def index():
    pc = pinecone_client()
    name = settings.PINECONE_INDEX_NAME

    if name not in pc.list_indexes().names():
        log.info("Creating Pinecone index: %s", name)

        pc.create_index(
            name=name,
            dimension=EMBEDDING_DIMENSION,
            metric="cosine",
            spec=ServerlessSpec(
                cloud="aws",
                region="us-east-1"
            )
        )

    return pc.Index(name)


def parse(path: str):
    """Extract document text and return page-number/text pairs."""

    if path.lower().endswith(IMAGES) and not settings.LLAMA_PARSE_API_KEY:
        raise ValueError(
            "Reading photos needs LLAMA_PARSE_API_KEY. "
            "Add it to the environment and restart."
        )

    if settings.LLAMA_PARSE_API_KEY and path.lower().endswith(
        (".pdf", ".docx", ".pptx", *IMAGES)
    ):
        from llama_parse import LlamaParse

        docs = LlamaParse(
            api_key=settings.LLAMA_PARSE_API_KEY,
            result_type="markdown"
        ).load_data(path)

    else:
        docs = SimpleDirectoryReader(
            input_files=[path]
        ).load_data()

    out = []

    for d in docs:
        page = d.metadata.get("page_label") or d.metadata.get("page_number")
        out.append((page, d.text))

    return out


def ingest(
    user_id: str,
    doc_id: str,
    file_name: str,
    file_type: str,
    path: str,
    pages=None
) -> int:

    if pages is None:
        pages = parse(path)

    items = chunk_pages(pages)

    log.info(
        "Chunking: file=%s pages=%d chunks=%d",
        file_name,
        len(pages),
        len(items)
    )

    if not items:
        raise ValueError("No text could be extracted from this file")

    texts = [chunk for _, chunk in items]

    # Hosted passage embeddings
    vecs = embed_texts(texts, input_type="passage")

    records = [
        {
            "id": f"{doc_id}:{i}",
            "values": vector,
            "metadata": {
                "user_id": user_id,
                "document_id": doc_id,
                "file_name": file_name,
                "file_path": file_name,
                "page_number": str(page) if page else "",
                "chunk_id": f"{doc_id}:{i}",
                "document_type": file_type,
                "text": chunk[:2000]
            }
        }
        for i, ((page, chunk), vector) in enumerate(zip(items, vecs))
    ]

    for start in range(0, len(records), 100):
        index().upsert(
            vectors=records[start:start + 100],
            namespace=namespace(user_id)
        )

    return len(records)


def delete_doc_vectors(user_id: str, doc_id: str, n: int):
    ids = [f"{doc_id}:{i}" for i in range(n)]

    for start in range(0, len(ids), 500):
        index().delete(
            ids=ids[start:start + 500],
            namespace=namespace(user_id)
        )


def delete_user_vectors(user_id: str):
    try:
        index().delete(
            delete_all=True,
            namespace=namespace(user_id)
        )
    except Exception:
        log.exception("Vector purge failed")


def retrieve(user_id: str, question: str, k: int = 5):
    # Hosted query embedding
    q = embed_texts(
        [question],
        input_type="query"
    )[0]

    res = index().query(
        vector=q,
        top_k=k,
        namespace=namespace(user_id),
        filter={"user_id": {"$eq": user_id}},
        include_metadata=True
    )

    return [
        {
            "file_name": m.metadata["file_name"],
            "page": m.metadata.get("page_number") or None,
            "document_id": m.metadata["document_id"],
            "snippet": m.metadata["text"],
            "score": m.score
        }
        for m in res.matches
    ]


def stream_answer(question: str, sources: list, history: list):
    ctx = "\n\n".join(
        f"[{i+1}] ({s['file_name']}) {s['snippet']}"
        for i, s in enumerate(sources)
    )

    system = (
        "You answer using ONLY the provided document context. "
        "If the answer is not in the context, say so. "
        "Do not cite sources inline; they are shown separately.\n\n"
        "Context:\n" + (ctx or "(no documents)")
    )

    msgs = (
        [{"role": "system", "content": system}]
        + history
        + [{"role": "user", "content": question}]
    )

    stream = Groq(
        api_key=settings.GROQ_API_KEY
    ).chat.completions.create(
        model=settings.MODEL,
        messages=msgs,
        stream=True
    )

    for ev in stream:
        t = ev.choices[0].delta.content
        if t:
            yield t


def extract_fields(header: str, record: str):
    """Extract verified label/value pairs from a document row."""

    import json
    import re

    prompt = (
        "Below is ONE row copied from a document "
        "(cells separated by ' | ') and, if available, its table header.\n"
        "Return ONLY JSON: "
        "{\"fields\":[{\"label\":...,\"value\":...}]}. "
        "Each value must be copied EXACTLY from the row. "
        "Use the header text as label when available. "
        "Skip anything not present. Do not add or guess.\n\n"
        f"Header:\n{header or '(none)'}\n\nRow:\n{record}"
    )

    out = Groq(
        api_key=settings.GROQ_API_KEY
    ).chat.completions.create(
        model=settings.MODEL,
        temperature=0,
        messages=[{"role": "user", "content": prompt}]
    ).choices[0].message.content or ""

    m = re.search(r"\{.*\}", out, re.S)

    return json.loads(m.group(0)).get("fields", []) if m else []

