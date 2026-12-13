import { useEffect, useId, useRef, useState } from "react";
import type { CompanySuggestion, Observation } from "../src/contracts/web.js";

export function CompanySearch({
  value,
  market,
  exchange,
  onChange,
}: {
  value: string;
  market: "india" | "global";
  exchange: "XNSE" | "XBOM";
  onChange: (value: string) => void;
}) {
  const id = useId();
  const [matches, setMatches] = useState<CompanySuggestion[]>([]);
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState(-1);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    if (selected >= 0)
      document.getElementById(`${id}-option-${selected}`)?.scrollIntoView({ block: "nearest" });
  }, [selected, id]);
  useEffect(() => {
    setMatches([]);
    setSelected(-1);
    setMessage("");
    setBusy(false);
    if (!open || value.trim().length < 2) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ query: value.trim(), market, exchange });
        const response = await fetch(`/api/equities/search?${params}`, { signal: controller.signal });
        const result = (await response.json()) as Observation<CompanySuggestion[]> & {
          error?: { message: string };
        };
        if (controller.signal.aborted) return;
        if (!response.ok || result.error)
          throw new Error(result.error?.message ?? "Company suggestions are unavailable");
        setMatches(result.data ?? []);
        if (!result.data?.length) setMessage("No matching listings. Try another name or enter a ticker.");
      } catch (error) {
        if (!controller.signal.aborted)
          setMessage(error instanceof Error ? error.message : "Company suggestions are unavailable");
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value, market, exchange, open]);
  const choose = (match: CompanySuggestion) => {
    active.current?.abort();
    setOpen(false);
    setMatches([]);
    setSelected(-1);
    onChange(["XNSE", "XBOM"].includes(match.exchange) ? match.symbol : match.key);
  };
  return (
    <div className="symbol-field company-search">
      <label htmlFor={id}>Instrument</label>
      <input
        id={id}
        required
        maxLength={80}
        spellCheck={false}
        autoComplete="off"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open && matches.length > 0}
        aria-controls={`${id}-options`}
        aria-activedescendant={
          selected >= 0 && open && matches[selected] ? `${id}-option-${selected}` : undefined
        }
        value={value}
        placeholder="Company name or ticker"
        onChange={(event) => {
          onChange(event.target.value);
          setOpen(true);
          setSelected(-1);
          setMatches([]);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            setOpen(false);
            return;
          }
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
            if (!matches.length) return;
            setSelected((index) =>
              Math.max(0, Math.min(matches.length - 1, index + (event.key === "ArrowDown" ? 1 : -1))),
            );
          }
          if (event.key === "Enter" && open && selected >= 0 && matches[selected]) {
            event.preventDefault();
            choose(matches[selected]);
          }
        }}
      />
      {open && value.trim().length >= 2 && (
        <div className="company-dropdown">
          {(busy || message) && (
            <p className="company-search-status" role="status">
              {busy ? "Searching companies…" : message}
            </p>
          )}
          <div id={`${id}-options`} role="listbox" tabIndex={-1} aria-label="Company suggestions">
            {matches.map((match, index) => (
              <div
                key={match.key}
                id={`${id}-option-${index}`}
                role="option"
                tabIndex={-1}
                aria-selected={index === selected}
                onPointerDown={(event) => event.preventDefault()}
                onClick={() => choose(match)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    choose(match);
                  }
                }}
                onPointerMove={() => setSelected(index)}
              >
                <strong>{match.name}</strong>
                <span>
                  {match.symbol} ·{" "}
                  {match.exchange === "XNSE" ? "NSE" : match.exchange === "XBOM" ? "BSE" : match.exchange}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
