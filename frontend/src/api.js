export async function api(path, { method = "GET", body, form, signal } = {}) {
  const res = await fetch("/api" + path, {
    method, signal, credentials: "include",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: form || (body ? JSON.stringify(body) : undefined),
  });
  if (!res.ok) {
    let msg = "Something went wrong. Please try again.";
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; else if (Array.isArray(d.detail)) msg = d.detail[0].msg; } catch {}
    const e = new Error(msg); e.status = res.status; throw e;
  }
  return res.json();
}
export async function streamAsk(cid, question, onEvent, signal) {
  const res = await fetch(`/api/conversations/${cid}/ask`, { method: "POST", credentials: "include", signal,
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
  if (!res.ok) throw new Error("Something went wrong. Please try again.");
  const reader = res.body.getReader(), dec = new TextDecoder(); let buf = "";
  for (;;) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    let i; while ((i = buf.indexOf("\n")) >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); if (l.trim()) onEvent(JSON.parse(l)); }
  }
}
