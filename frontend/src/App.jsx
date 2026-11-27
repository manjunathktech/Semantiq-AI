import { useEffect, useState } from "react";
import { api } from "./api";
import Auth from "./pages/Auth.jsx";
import Dashboard from "./pages/Dashboard.jsx";

export default function App() {
  const [user, setUser] = useState(undefined);
  const [theme, setTheme] = useState(() => localStorage.getItem("semantiq-theme") === "dark" ? "dark" : "light");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    localStorage.setItem("semantiq-theme", theme);
  }, [theme]);

  useEffect(() => { api("/auth/me").then(setUser).catch(() => setUser(null)); }, []);
  if (user === undefined) return <div className="center">Loading…</div>;
  return user
    ? <Dashboard user={user} onLogout={() => setUser(null)} theme={theme} onThemeChange={setTheme} />
    : <Auth onAuth={setUser} />;
}
