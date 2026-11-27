import { useCallback, useState } from "react";

const KEY = "semantiq-theme";

const current = () =>
  document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";

function apply(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  document.documentElement.style.colorScheme = theme;
}

export function useTheme() {
  const [theme, setTheme] = useState(current);

  // Only an explicit click is saved, so a first-time visitor keeps following their OS setting.
  const toggle = useCallback(() => {
    const next = theme === "dark" ? "light" : "dark";
    apply(next);
    try { localStorage.setItem(KEY, next); } catch {}
    setTheme(next);
  }, [theme]);

  return { theme, toggle };
}