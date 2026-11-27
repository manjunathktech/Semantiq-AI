import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { api, streamAsk } from "../api";
import AttachMenu from "../components/AttachMenu";
import DocumentProcessingBook from "../components/DocumentProcessingBook";
import ThemeToggle from "../components/ThemeToggle";
import "../composer.css";

const group = d => { const days = Math.floor((new Date().setHours(0,0,0,0) - new Date(d).setHours(0,0,0,0)) / 864e5); return days <= 0 ? "Today" : days === 1 ? "Yesterday" : "Older"; };
const EXT = [".pdf", ".docx", ".txt", ".csv", ".pptx"];
const IMG = [".png", ".jpg", ".jpeg", ".webp"];
const fmt = b => b > 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.ceil(b / 1024) + " KB";

export default function Dashboard({ user, onLogout }) {
  const [convs, setConvs] = useState([]), [q, setQ] = useState(""), [cid, setCid] = useState(null);
  const [msgs, setMsgs] = useState([]), [input, setInput] = useState(""), [busy, setBusy] = useState(false);
  const [folders, setFolders] = useState([]), [panel, setPanel] = useState(null), [src, setSrc] = useState(null);
  const [menu, setMenu] = useState(false), [nav, setNav] = useState(false), [toast, setToast] = useState("");
  const [drag, setDrag] = useState(false);
  const [proc, setProc] = useState(null); // null | { state: "working" | "error", names, files, error }
  const abort = useRef(null), end = useRef(null), picker = useRef(null), ta = useRef(null), uploading = useRef(false);
  const hasDocs = folders.some(f => f.documents.length);

  const loadConvs = (s = q) => api("/conversations" + (s ? "?q=" + encodeURIComponent(s) : "")).then(setConvs).catch(() => {});
  const loadDocs = () => api("/documents").then(d => setFolders(d.folders)).catch(() => {});
  useEffect(() => { loadDocs(); }, []);
  useEffect(() => { const t = setTimeout(() => loadConvs(q), 250); return () => clearTimeout(t); }, [q]);
  useEffect(() => { const t = ta.current; if (t) { t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 160) + "px"; } }, [input]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  async function openConv(id) { setCid(id); setNav(false); setPanel(null); setMsgs(await api(`/conversations/${id}/messages`).catch(() => [])); }
  const newChat = () => { setCid(null); setMsgs([]); setPanel(null); setNav(false); };

  async function send(text) {
    text = (text ?? input).trim(); if (!text || busy) return;
    setInput(""); setBusy(true);
    let id = cid;
    try {
      if (!id) { id = (await api("/conversations", { method: "POST" })).id; setCid(id); }
      setMsgs(m => [...m, { role: "user", content: text }, { role: "assistant", content: "", sources: null, pending: true }]);
      abort.current = new AbortController();
      const patch = fn => setMsgs(m => { const c = [...m]; c[c.length - 1] = fn(c[c.length - 1]); return c; });
      await streamAsk(id, text, ev => {
        if (ev.type === "token") patch(l => ({ ...l, content: l.content + ev.data }));
        if (ev.type === "sources") patch(l => ({ ...l, sources: ev.data, pending: false }));
        if (ev.type === "error") patch(l => ({ ...l, content: ev.data, pending: false }));
      }, abort.current.signal);
    } catch (e) { if (e.name !== "AbortError") setToast("Something went wrong. Please try again."); }
    setMsgs(m => m.map(x => ({ ...x, pending: false }))); setBusy(false); loadConvs();
  }

  // Validates the chosen files, then starts the real upload.
  function addDocs(list) {
    if (uploading.current) return;
    const files = [...list].filter(f => [...EXT, ...IMG].includes("." + f.name.split(".").pop().toLowerCase()));
    if (!files.length) { setToast("Please choose a PDF, DOCX, TXT, CSV, PPTX or image file."); return; }
    setPanel(null); setNav(false);
    runUpload(files);
  }

  // The overlay is shown for exactly as long as this request is pending.
  // It is closed only when the backend responds (success) or shows an error with Retry.
  async function runUpload(files) {
    if (uploading.current) return;
    uploading.current = true;
    const names = files.map(f => f.name);
    setProc({ state: "working", names, files });
    const fd = new FormData(); fd.append("name", "My Documents"); files.forEach(f => fd.append("files", f));
    try {
      const res = await api("/folders", { method: "POST", form: fd });
      const ok = res.documents.filter(d => d.status === "Ready");
      const failed = res.documents.filter(d => d.status === "Failed");
      if (ok.length) {
        setMsgs(m => [...m, { role: "assistant", kind: "upload", uid: "up" + Date.now(), names, state: "done", ok, failed, skipped: res.skipped, chunks: ok.reduce((a, d) => a + d.chunk_count, 0) }]);
        setProc(null);
      } else {
        setProc({ state: "error", names, files, error: failed[0]?.error || "None of the files could be read." });
      }
      loadDocs();
    } catch (e) {
      setProc({ state: "error", names, files, error: e.message || "The upload failed. Please try again." });
    } finally {
      uploading.current = false;
    }
  }

  // "Close" on the error card: keep a record of the failure in the chat, as before.
  function closeFailed() {
    if (proc?.state === "error") setMsgs(m => [...m, { role: "assistant", kind: "upload", uid: "up" + Date.now(), names: proc.names, state: "error", error: proc.error }]);
    setProc(null);
  }

  const onPick = e => { addDocs(e.target.files); e.target.value = ""; };
  const onDrop = e => { e.preventDefault(); setDrag(false); if (!busy && e.dataTransfer.files.length) addDocs(e.dataTransfer.files); };
  const regenerate = () => { const last = [...msgs].reverse().find(m => m.role === "user"); if (last) send(last.content); };

  async function logout() { await api("/auth/logout", { method: "POST" }).catch(() => {}); onLogout(); }
  async function del(id, e) { e.stopPropagation(); await api("/conversations/" + id, { method: "DELETE" }); if (id === cid) newChat(); loadConvs(); }

  const grouped = ["Today", "Yesterday", "Older"].map(g => [g, convs.filter(c => group(c.updated_at) === g)]).filter(([, l]) => l.length);

  return (
    <div className="app">
      <aside className={"sidebar" + (nav ? " open" : "")}>
        <div className="logo" style={{ fontSize: "1.5rem", fontWeight: 700 }}>📖 Semantiq AI</div>
        <input className="search" placeholder="🔎 Search chats" value={q} onChange={e => setQ(e.target.value)} aria-label="Search chats" />
        <button className="primary" onClick={newChat}>＋ New Chat</button>
        <button className="secondary" onClick={() => setPanel("docs")}>📚 Documents</button>
        <nav className="history">
          {grouped.length === 0 && <p className="muted small">{q ? "No matching chats" : "No chats yet"}</p>}
          {grouped.map(([g, list]) => <div key={g}><h4>{g}</h4>
            {list.map(c => <div key={c.id} className={"conv" + (c.id === cid ? " active" : "")} onClick={() => openConv(c.id)}>
              <span>{c.title}</span><button className="ghost" onClick={e => del(c.id, e)} aria-label="Delete chat">✕</button></div>)}</div>)}
        </nav>
        <ThemeToggle />
        <div className="profile" onClick={() => setMenu(!menu)}>
          {user.picture ? <img src={user.picture} alt="" referrerPolicy="no-referrer" /> : <div className="avatar">{(user.name || user.email)[0].toUpperCase()}</div>}
          <div><b>{user.name || "User"}</b><div className="muted small">{user.email}</div></div>
          {menu && <div className="menu" onClick={e => e.stopPropagation()}>
            <button onClick={() => { setPanel("docs"); setMenu(false); }}>Documents</button>
            <button onClick={() => { setPanel("settings"); setMenu(false); }}>Settings</button>
            <button onClick={logout}>Logout</button></div>}
        </div>
      </aside>
      <main className="main" onDragOver={e => { e.preventDefault(); if (!drag) setDrag(true); }} onDragLeave={e => { if (e.currentTarget === e.target) setDrag(false); }} onDrop={onDrop}>
        <input ref={picker} hidden type="file" multiple accept={EXT.join(",")} onChange={onPick} />
        {drag && <div className="dropzone-overlay"><div>📄 Drop your documents to add them</div></div>}
        <header><button className="ghost burger" onClick={() => setNav(!nav)} aria-label="Menu">☰</button><span>{convs.find(c => c.id === cid)?.title || "New chat"}</span></header>
        {panel === "docs" && <Docs folders={folders} reload={loadDocs} setToast={setToast} />}
        {panel === "settings" && <Settings user={user} onLogout={onLogout} setToast={setToast} />}
        {!panel && <>
          <div className="chat">
            {msgs.length === 0 && <div className="empty"><h2>Welcome to Semantiq AI</h2>
              {hasDocs ? <p className="muted">Your documents are indexed and ready. Ask a question below.</p>
                : <><p className="muted">Add a document and I'll read it so you can chat with it.</p>
                  <button className="drop" onClick={() => picker.current?.click()}><span className="drop-ic">⬆</span><b>Add documents</b>
                    <span className="muted small">PDF, DOCX, TXT, CSV or PPTX · or drag &amp; drop here</span></button></>}</div>}
            {msgs.map((m, i) => m.kind === "upload" ? <div key={i} className="msg assistant"><UploadCard m={m} ask={send} /></div> : <div key={i} className={"msg " + m.role}>
              <div className="bubble">
                {m.pending && !m.content ? <span className="muted">Searching documents… Generating answer…</span> : m.role === "user" ? m.content : <ReactMarkdown>{m.content}</ReactMarkdown>}
                {m.role === "assistant" && m.content && !m.pending && <div className="actions">
                  <button className="ghost" onClick={() => navigator.clipboard.writeText(m.content)}>Copy</button>
                  {i === msgs.length - 1 && <button className="ghost" onClick={regenerate}>Regenerate</button>}</div>}
              </div>
              {m.sources?.length > 0 && <div className="sources"><h5>📚 Sources</h5>
                {m.sources.map((s, j) => <button key={j} className="source" onClick={() => setSrc(s)}>
                  <b>📄 {s.file_name}</b>{s.page && <span> · Page {s.page}</span>}<p>“{s.snippet.slice(0, 120)}…”</p></button>)}</div>}
            </div>)}
            <div ref={end} />
          </div>
          <div className="dc-composer">
            <div className="dc-bar">
              <AttachMenu disabled={busy} attention={!hasDocs} onFiles={addDocs} />
              <textarea ref={ta} className="dc-input" rows={1} value={input} disabled={!hasDocs}
                placeholder={hasDocs ? "Ask anything about your documents..." : "Add a document to start chatting…"} onChange={e => setInput(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
              {busy
                ? <button type="button" className="dc-send stop" onClick={() => abort.current?.abort()} aria-label="Stop"><svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><rect x="4" y="4" width="16" height="16" rx="3" /></svg></button>
                : <button type="button" className="dc-send" onClick={() => send()} disabled={!input.trim() || !hasDocs} aria-label="Send"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 19V5M5 12l7-7 7 7" /></svg></button>}
            </div>
          </div></>}
      </main>
      {src && <div className="modal" onClick={() => setSrc(null)}><div className="card" onClick={e => e.stopPropagation()}>
        <h3>📄 {src.file_name}</h3><p className="muted">{src.page ? "Page " + src.page : "Page not available for this file type"}</p>
        <blockquote>{src.snippet}</blockquote><button className="primary" onClick={() => setSrc(null)}>Close</button></div></div>}
      {toast && <div className="toast" onClick={() => setToast("")}>{toast}</div>}
      {proc && <DocumentProcessingBook state={proc.state} fileNames={proc.names} errorMessage={proc.error}
        onRetry={() => runUpload(proc.files)} onClose={closeFailed} />}
    </div>
  );
}

const SUGGEST = ["Summarize my documents", "What are the key points?", "List the important dates and numbers"];

function UploadCard({ m, ask }) {
  if (m.state === "error") return <div className="bubble upload"><div className="up-title">⚠️ I couldn't read that document</div>
    <div className="error">{m.error}</div><div className="muted small">Try another file, or check that it isn't empty or password-protected.</div></div>;
  const n = m.ok.length, one = m.ok[0].file_name;
  return <div className="bubble upload">
    <div className="up-title ready"><span className="check">✓</span> I'm ready!</div>
    <p>I've finished reading {n === 1 ? <b>{one}</b> : <b>{n} documents</b>} — {m.chunks.toLocaleString()} searchable sections. Ask me anything about {n === 1 ? "it" : "them"}.</p>
    {n > 1 && <div className="muted small">{m.ok.map(d => d.file_name).join(" · ")}</div>}
    {m.failed.map(d => <div className="error small" key={d.id}>{d.file_name}: {d.error}</div>)}
    {m.skipped.map((s, i) => <div className="muted small" key={i}>Skipped {s.file}: {s.reason}</div>)}
    <div className="chips">{SUGGEST.map(t => <button key={t} className="chip" onClick={() => ask(t)}>{t}</button>)}</div></div>;
}

function Docs({ folders, reload, setToast }) {
  const [s, setS] = useState("");
  async function rename(d) { const n = prompt("Rename document", d.file_name); if (n) { await api("/documents/" + d.id, { method: "PATCH", body: { file_name: n } }).catch(e => setToast(e.message)); reload(); } }
  async function remove(d) { if (!confirm(`Delete ${d.file_name}? This also removes its search data.`)) return; await api("/documents/" + d.id, { method: "DELETE" }).catch(e => setToast(e.message)); reload(); }
  return <div className="panel"><h2>My Documents</h2><input className="search" placeholder="Search documents" value={s} onChange={e => setS(e.target.value)} />
    {folders.length === 0 && <p className="muted">No documents yet.</p>}
    {folders.map(f => <div key={f.id}><h3>📁 {f.name}</h3>
      {f.documents.filter(d => d.file_name.toLowerCase().includes(s.toLowerCase())).map(d => <div className="doc" key={d.id}>
        <div><b>📄 {d.file_name}</b><div className="muted small">{d.file_type.toUpperCase()} · {fmt(d.size_bytes)} · {new Date(d.created_at).toLocaleDateString()} · {d.chunk_count} chunks</div>
          {d.error && <div className="error small">{d.error}</div>}</div>
        <span className={"badge " + d.status}>{d.status}</span>
        <button className="ghost" onClick={() => rename(d)}>Rename</button><button className="ghost" onClick={() => remove(d)}>Delete</button></div>)}</div>)}
  </div>;
}

function Settings({ user, onLogout, setToast }) {
  const [cur, setCur] = useState(""), [nw, setNw] = useState("");
  async function change() { try { await api("/auth/change-password", { method: "POST", body: { current_password: cur, new_password: nw } }); setToast("Password updated"); setCur(""); setNw(""); } catch (e) { setToast(e.message); } }
  async function removeAcct() { if (prompt('Type DELETE to permanently delete your account, documents and chats') === "DELETE") { await api("/auth/account", { method: "DELETE" }); onLogout(); } }
  return <div className="panel"><h2>Settings</h2><h3>Profile</h3><p>{user.name}<br /><span className="muted">{user.email}</span></p>
    <h3>Security</h3>{user.has_password ? <div className="col"><input type="password" placeholder="Current password" value={cur} onChange={e => setCur(e.target.value)} />
      <input type="password" placeholder="New password" value={nw} onChange={e => setNw(e.target.value)} /><button className="primary" onClick={change}>Change password</button></div>
      : <p className="muted">You signed in with Google, so there is no password to change.</p>}
    <h3>Danger zone</h3><button className="danger" onClick={removeAcct}>Delete account</button></div>;
}