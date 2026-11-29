import { useEffect, useState } from "react";

export type Theme = "dark" | "light" | "system";

const LABELS: Record<Theme, string> = { dark: "Tối", light: "Sáng", system: "Theo hệ thống" };
const NEXT: Record<Theme, Theme> = { dark: "light", light: "system", system: "dark" };

/** The saved choice; none, an unknown value or no storage is dark. `index.html` applies the same
 * rule before React starts. */
export function readTheme(): Theme {
  try {
    const saved = localStorage.getItem("theme");
    return saved === "light" || saved === "system" ? saved : "dark";
  } catch {
    return "dark";
  }
}

function applyTheme(theme: Theme) {
  if (theme === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", theme);
}

export default function ThemeButton() {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => applyTheme(theme), [theme]);

  const cycle = () => {
    const next = NEXT[theme];
    try {
      localStorage.setItem("theme", next);
    } catch {
      // storage is blocked: the choice lasts until the page is reloaded
    }
    setTheme(next);
  };

  return (
    <button type="button" className="icon-btn" onClick={cycle}
      aria-label={`Giao diện: ${LABELS[theme]}. Bấm để chuyển sang ${LABELS[NEXT[theme]]}`}>
      ◐<span className="theme-word"> {LABELS[theme]}</span>
    </button>
  );
}
