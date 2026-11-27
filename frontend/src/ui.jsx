// Shared UI bits: brand name, icon set, and the 3D document scene.
export const BRAND = "Semantiq AI"; // change this one line to rename the app (e.g. "Semantiq AI")

const P = {
  doc: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M9 13h6M9 17h4" /></>,
  folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
  layers: <><path d="m12 3 9 5-9 5-9-5z" /><path d="m3 13 9 5 9-5" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  send: <path d="M12 19V5M5 12l7-7 7 7" />,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  copy: <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h9" /></>,
  refresh: <path d="M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4" />,
  trash: <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />,
  edit: <path d="M4 20h4L19 9l-4-4L4 16z" />,
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></>,
  logout: <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />,
  sparkle: <path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" />,
  x: <path d="M6 6l12 12M18 6 6 18" />,
  check: <path d="m5 12 5 5 9-10" />,
  shield: <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" />,
  quote: <path d="M7 7h4v4H8c0 2 1 3 3 3M15 7h4v4h-3c0 2 1 3 3 3" />,
  upload: <path d="M12 16V4M7 9l5-5 5 5M4 20h16" />,
};

export const Icon = ({ n, size = 18 }) => (
  <svg className="ico" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{P[n]}</svg>
);

// Isometric stack of "pages" using pure CSS 3D transforms (no libraries).
const W = [92, 70, 84, 58, 76, 64];
export function DocScene({ small }) {
  return (
    <div className={"scene" + (small ? " sm" : "")} aria-hidden="true">
      <div className="glow" />
      <div className="stack">
        {[0, 1, 2, 3].map(i => (
          <div key={i} className="sheet" style={{ "--i": i }}>
            {i === 3 && <>
              <b className="sheet-title" />
              {W.map((w, k) => <i key={k} className={k === 2 ? "hl" : ""} style={{ width: w + "%" }} />)}
              <span className="stamp">PDF</span>
            </>}
          </div>
        ))}
      </div>
      <div className="chip3d"><Icon n="quote" size={14} /> Cited · Page 12</div>
    </div>
  );
}
