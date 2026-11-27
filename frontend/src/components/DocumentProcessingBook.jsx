import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import "./DocumentProcessingBook.css";

// three.js is only downloaded the first time an upload starts.
const BookScene = lazy(() => import("./BookScene"));

const MESSAGE_COUNT = 4;

function hasWebGL() {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

function Fallback() {
  return (
    <div className="dpb-fallback" aria-hidden="true">
      <span className="dpb-fallback-ring" />
      <span className="dpb-fallback-icon">📖</span>
    </div>
  );
}

class SceneBoundary extends Component {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(err) {
    console.warn("3D book unavailable, showing fallback:", err);
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/**
 * Full-screen processing overlay.
 *   state: "working" | "error"
 * It never closes itself: the parent unmounts it when the real request ends.
 */
export default function DocumentProcessingBook({ state = "working", fileNames = [], errorMessage = "", onRetry, onClose }) {
  const [idx, setIdx] = useState(0);
  const [slow, setSlow] = useState(false);
  const dialogRef = useRef(null);
  const retryRef = useRef(null);

  const reduced = useMemo(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false, []);
  const webgl = useMemo(hasWebGL, []);

  const working = state === "working";
  const multi = fileNames.length > 1;
  const noun = multi ? "documents" : "document";
  const allPdf = fileNames.length > 0 && fileNames.every((n) => /\.pdf$/i.test(n));
  // General messages only. They rotate for reassurance and do NOT represent confirmed backend stages.
  const messages = [
    `Preparing your ${noun}…`,
    allPdf ? (multi ? "Reading your PDFs…" : "Reading your PDF…") : `Reading your ${noun}…`,
    "Analyzing document content…",
    `Getting your ${noun} ready for chat…`,
  ];
  const label = fileNames.length > 2 ? `${fileNames[0]} +${fileNames.length - 1} more` : fileNames.join(", ");

  useEffect(() => {
    if (!working) return;
    setIdx(0);
    setSlow(false);
    const a = setInterval(() => setIdx((i) => (i + 1) % MESSAGE_COUNT), 4500);
    const b = setTimeout(() => setSlow(true), 25000); // text only; never closes anything
    return () => {
      clearInterval(a);
      clearTimeout(b);
    };
  }, [working]);

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, []);

  useEffect(() => {
    if (state === "error") retryRef.current?.focus();
    else dialogRef.current?.focus();
  }, [state]);

  useEffect(() => {
    if (state !== "error") return;
    const h = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [state, onClose]);

  return createPortal(
    <div className="dpb-overlay" role="dialog" aria-modal="true" aria-labelledby="dpb-title" tabIndex={-1} ref={dialogRef}>
      {working ? (
        <div className="dpb-stage">
          <div className="dpb-canvas">
            {webgl ? (
              <SceneBoundary fallback={<Fallback />}>
                <Suspense fallback={<Fallback />}>
                  <BookScene reducedMotion={reduced} />
                </Suspense>
              </SceneBoundary>
            ) : (
              <Fallback />
            )}
          </div>

          <h2 id="dpb-title" className="dpb-title">Processing your {noun}</h2>
          <p className="dpb-status" aria-live="polite">
            <span key={idx} className="dpb-status-text">{messages[idx]}</span>
          </p>
          <div className="dpb-bar" role="progressbar" aria-label="Processing in progress">
            <span />
          </div>
          {label && <p className="dpb-files" title={fileNames.join(", ")}>{label}</p>}
          <p className="dpb-hint">
            {slow
              ? "Still working. Larger files can take a few minutes. Please keep this page open."
              : "This can take a moment. Please keep this page open."}
          </p>
        </div>
      ) : (
        <div className="dpb-card" role="alert">
          <div className="dpb-error-icon" aria-hidden="true">⚠️</div>
          <h2 id="dpb-title" className="dpb-title">We couldn't process your {noun}</h2>
          <p className="dpb-error-text">{errorMessage || "Something went wrong while processing your file."}</p>
          {label && <p className="dpb-files">{label}</p>}
          <p className="dpb-hint">You can try again, or close this and choose a different file.</p>
          <div className="dpb-actions">
            <button ref={retryRef} type="button" className="dpb-btn dpb-btn-primary" onClick={onRetry}>Try again</button>
            <button type="button" className="dpb-btn dpb-btn-secondary" onClick={onClose}>Close</button>
          </div>
        </div>
      )}
    </div>,
    document.body
  );
}