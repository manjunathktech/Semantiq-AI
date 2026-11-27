import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from .config import settings
from .database import Base, engine
from . import models  # noqa
from .routers import auth, chat, documents

logging.basicConfig(level=logging.INFO)
Base.metadata.create_all(engine)  # simple bootstrap; swap for Alembic when schema evolves

app = FastAPI(title="Semantiq AI", description="Chat with your documents", version="1.0.0")
app.add_middleware(SessionMiddleware, secret_key=settings.JWT_SECRET, same_site="lax",
                   https_only=settings.COOKIE_SECURE, max_age=600)  # only used for OAuth state
app.add_middleware(CORSMiddleware, allow_origins=[settings.FRONTEND_URL], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router); app.include_router(documents.router); app.include_router(chat.router)

@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logging.getLogger("Sematiq AI").exception("Unhandled error")
    return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)

@app.get("/api/health")
def health(): return {"ok": True}
