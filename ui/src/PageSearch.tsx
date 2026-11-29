import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { NAV } from "./nav";

export type Suggestion = { href: string; label: string; hint: string };

/** Lower case without Vietnamese marks, so "dieu" finds "Điều khiển". */
const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/đ/g, "d");

const PAGES: Suggestion[] = NAV.flatMap((g) => g.items.map((i) => ({ ...i, hint: g.title })));

export function suggest(query: string): Suggestion[] {
  const text = query.trim();
  if (!text) return [];
  const found = PAGES.filter((p) => fold(p.label).includes(fold(text)));
  if (/^[A-Za-z0-9]{2,5}$/.test(text)) {
    const symbol = text.toUpperCase();
    found.push({ href: `#/chart/${symbol}`, label: `Chart ${symbol}`, hint: "Biểu đồ" });
  }
  return found;
}

/** The top bar's page search (ARIA 1.2 combobox); Ctrl+K / ⌘K reaches it from anywhere. */
export default function PageSearch({ onShortcut }: { onShortcut?: () => void }) {
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const shortcut = useRef(onShortcut);
  shortcut.current = onShortcut;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      shortcut.current?.();
      input.current?.focus();
      input.current?.select();
      setShown(true);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const results = suggest(query);
  const open = shown && query.trim() !== "";

  const go = (s: Suggestion) => {
    window.location.hash = s.href;
    setQuery("");
    setShown(false);
    input.current?.blur();
  };

  const onKeyDown = (e: ReactKeyboardEvent) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Escape") {
      e.preventDefault();
      setQuery("");
      setShown(false);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (open && results[active]) go(results[active]);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setShown(true);
      const step = e.key === "ArrowDown" ? 1 : -1;
      if (results.length) setActive((active + step + results.length) % results.length);
    }
  };

  return (
    <div className="search">
      <span className="search-icon" aria-hidden="true">🔍</span>
      <input ref={input} type="search" role="combobox" aria-label="Tìm trang" placeholder="Tìm trang… (Ctrl+K)"
        autoComplete="off" aria-autocomplete="list" aria-expanded={open} aria-controls="search-list"
        aria-activedescendant={open && results[active] ? `search-opt-${active}` : undefined}
        value={query}
        onChange={(e) => { setQuery(e.target.value); setShown(true); setActive(0); }}
        onFocus={() => setShown(true)} onBlur={() => setShown(false)} onKeyDown={onKeyDown} />
      <ul id="search-list" role="listbox" aria-label="Gợi ý trang" className="search-list" hidden={!open}>
        {open && results.map((s, i) => (
          // keep the focus in the input, or its blur closes the list before the click lands
          <li key={s.href} id={`search-opt-${i}`} role="option" aria-selected={i === active}
            onMouseDown={(e) => e.preventDefault()} onClick={() => go(s)}>
            <span>{s.label}</span> <span className="muted">{s.hint}</span>
          </li>
        ))}
        {open && !results.length && (
          <li className="search-empty" role="option" aria-selected={false} aria-disabled="true">Không tìm thấy</li>
        )}
      </ul>
      <span className="sr-only" aria-live="polite">
        {open ? (results.length ? `${results.length} gợi ý` : "Không tìm thấy") : ""}
      </span>
    </div>
  );
}
