import { useEffect, useRef, useState } from "react";

const DOCS = ".pdf,.docx,.txt,.csv,.pptx";
const Ic = ({ children }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{children}</svg>
);
const IconClip = () => <Ic><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" /></Ic>;
const IconFolder = () => <Ic><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" /></Ic>;
const IconImage = () => <Ic><rect x="3" y="3" width="18" height="18" rx="2" /><circle cx="9" cy="9" r="2" /><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21" /></Ic>;
const IconCamera = () => <Ic><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z" /><circle cx="12" cy="13" r="3" /></Ic>;

/** "+" button with a Claude/ChatGPT-style popup: files, folder, photos, camera. */
export default function AttachMenu({ disabled, attention, onFiles }) {
  const [open, setOpen] = useState(false), [cam, setCam] = useState(false);
  const wrap = useRef(null), files = useRef(null), folder = useRef(null), photos = useRef(null);

  useEffect(() => {
    if (!open) return;
    const away = e => { if (!wrap.current?.contains(e.target)) setOpen(false); };
    const esc = e => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  const pick = ref => { setOpen(false); ref.current?.click(); };
  const got = e => { if (e.target.files?.length) onFiles(e.target.files); e.target.value = ""; };

  return (
    <div className="dc-attach" ref={wrap}>
      <button type="button" className={"dc-plus" + (open ? " open" : "") + (attention ? " attention" : "")} disabled={disabled}
        onClick={() => setOpen(o => !o)} aria-haspopup="menu" aria-expanded={open} aria-label="Add documents or photos" title="Add documents or photos">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>
      </button>

      {open && (
        <div className="dc-menu" role="menu">
          <button type="button" role="menuitem" onClick={() => pick(files)}><IconClip /> Add files</button>
          <button type="button" role="menuitem" onClick={() => pick(folder)}><IconFolder /> Add folder</button>
          <button type="button" role="menuitem" onClick={() => pick(photos)}><IconImage /> Photos</button>
          <button type="button" role="menuitem" onClick={() => { setOpen(false); setCam(true); }}><IconCamera /> Take a photo</button>
        </div>
      )}

      <input ref={files} hidden type="file" multiple accept={DOCS} onChange={got} />
      <input ref={folder} hidden type="file" multiple webkitdirectory="" directory="" onChange={got} />
      <input ref={photos} hidden type="file" multiple accept="image/*" onChange={got} />

      {cam && <Camera onClose={() => setCam(false)} onCapture={f => { setCam(false); onFiles([f]); }} />}
    </div>
  );
}

function Camera({ onCapture, onClose }) {
  const video = useRef(null), stream = useRef(null), [err, setErr] = useState(""), [live, setLive] = useState(false);

  useEffect(() => {
    let dead = false;
    if (!navigator.mediaDevices?.getUserMedia) { setErr("Camera isn't available in this browser. Use Photos instead."); return; }
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } })
      .then(s => {
        if (dead) { s.getTracks().forEach(t => t.stop()); return; }
        stream.current = s; video.current.srcObject = s; setLive(true);
      })
      .catch(() => setErr("Couldn't open the camera. Allow camera access in your browser, or use Photos instead."));
    return () => { dead = true; stream.current?.getTracks().forEach(t => t.stop()); };
  }, []);

  function snap() {
    const v = video.current, c = document.createElement("canvas");
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext("2d").drawImage(v, 0, 0);
    c.toBlob(b => b && onCapture(new File([b], `photo-${Date.now()}.jpg`, { type: "image/jpeg" })), "image/jpeg", 0.92);
  }

  return (
    <div className="dc-cam" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="dc-cam-box">
        {err ? <div className="dc-cam-err">{err}</div> : <video ref={video} autoPlay playsInline muted />}
        <div className="dc-cam-bar">
          <button type="button" className="dc-cam-cancel" onClick={onClose}>Cancel</button>
          {live && <button type="button" className="dc-shutter" onClick={snap} aria-label="Take photo" />}
          <span style={{ width: 56 }} />
        </div>
      </div>
    </div>
  );
}
