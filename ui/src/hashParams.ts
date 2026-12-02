/** Deep links: the params after "?" in the hash, and the highlight of the element a link points at. */
import { useEffect, useState } from "react";

export const CONTROL_SECTIONS = ["run", "login", "reports"] as const;
export const DASHBOARD_SECTIONS = ["holdings", "alerts", "market"] as const;

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";
const HIGHLIGHT_CLASS = "deep-target";
const HIGHLIGHT_MS = 2000;

/** Everything after the first "?" of the hash, still encoded; "" when there is none. */
function queryOf(hash: string): string {
  const at = hash.indexOf("?");
  return at < 0 ? "" : hash.slice(at + 1);
}

function parse(query: string): URLSearchParams {
  try {
    return new URLSearchParams(query);
  } catch {
    return new URLSearchParams();
  }
}

/** ``get`` returns the first value of a repeated key; malformed escapes never throw. */
export function hashParams(hash: string = window.location.hash): URLSearchParams {
  return parse(queryOf(hash));
}

/** The params of the current hash, kept up to date; ``query`` is the raw string, usable as an effect key. */
export function useHashParams(): { params: URLSearchParams; query: string } {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener("hashchange", on);
    on(); // the hash may have changed between the first render and this effect
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const query = queryOf(hash);
  return { params: parse(query), query };
}

let cancelCurrent: (() => void) | null = null;

/**
 * Scrolls to ``el``, focuses it and marks it for a moment; the focus stays afterwards.
 * Only one element is marked at a time. Returns a cancel function, to be called on unmount.
 */
export function highlight(el: HTMLElement): () => void {
  cancelCurrent?.();
  el.tabIndex = -1;
  const reduced = window.matchMedia?.(REDUCED_MOTION).matches ?? false;
  el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
  el.focus({ preventScroll: true });
  el.classList.add(HIGHLIGHT_CLASS);
  const cancel = () => {
    clearTimeout(timer);
    el.classList.remove(HIGHLIGHT_CLASS);
    // a stale cancel (an older target's unmount) must not forget the newer one
    if (cancelCurrent === cancel) cancelCurrent = null;
  };
  const timer = setTimeout(cancel, HIGHLIGHT_MS);
  cancelCurrent = cancel;
  return cancel;
}
