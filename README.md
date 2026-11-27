# Semantiq Ai— chat with your documents using AI

React (Vite) + FastAPI + LlamaIndex + Pinecone + Groq + LlamaParse, with a **Supabase Postgres** database.

```
Semantiq Ai/
├── backend/   FastAPI API (auth, documents, chat, RAG)
└── frontend/  React app (login, sidebar, chat, sources, documents, settings)
```

## Isolation (multi-user safety)
Every DB query filters by the logged-in user's ID; accessing another user's document or chat returns 403.
Vectors live in Pinecone namespace `user_<id>` and queries also filter on `user_id` metadata.

## Setup (Windows) — do one step at a time

### Step 1 — Supabase database
1. supabase.com → New project → set a database password (save it).
2. Project Settings → Database → Connection string → **Session pooler** → copy the URI.
3. Tables are created automatically when the backend first starts.

### Step 2 — Other keys
- Pinecone: create an API key at pinecone.io (index `rag-index` is auto-created; 384 dims for bge-small).
- Groq: key at console.groq.com. LlamaParse: key at cloud.llamaindex.ai (optional; falls back to a local parser).
- Google: console.cloud.google.com → APIs & Services → Credentials → OAuth client ID (Web).
  Authorized redirect URI: `http://localhost:5173/api/auth/google/callback`.

### Step 3 — Backend (PowerShell, in `Semantiq AI\backend`)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
Edit `.env`: DATABASE_URL, GOOGLE_CLIENT_ID / SECRET / REDIRECT_URI, GROQ_API_KEY, PINECONE_API_KEY,
LLAMA_PARSE_API_KEY, and JWT_SECRET (generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
```
uvicorn app.main:app --reload --port 8000
```

### Step 4 — Frontend (second PowerShell, in `Semantiq Ai\frontend`)
```
npm install
npm run dev
```
Open http://localhost:5173 (always use this address, not :8000).

## Multi-user test
1. Normal window: register `a@gmail.com`, Add Folder with a PDF, ask a question.
2. Private/incognito window: register `b@gmail.com`. Documents and history must be empty; asking about A's file finds nothing.
3. Log out of A, log in again: A's documents and chats are still there.

## Production notes
Set `COOKIE_SECURE=true`, serve over HTTPS, set `FRONTEND_URL` to your domain, update the Google redirect URI,
and build the frontend with `npm run build` (serve `dist/` and proxy `/api` to the backend).
In Supabase, keep the DB password secret; enable RLS on the tables if you ever expose them through Supabase's own API.

## Troubleshooting
- `password authentication failed`: wrong DB password in DATABASE_URL (URL-encode special characters like `@` as `%40`).
- Google `redirect_uri_mismatch`: the Google console URI must exactly match GOOGLE_REDIRECT_URI.
- First upload is slow: the embedding model downloads once.

## Known limitations
Forgot-password email is not implemented; uploads are processed in one request (large folders take a while); no Alembic migrations yet.
