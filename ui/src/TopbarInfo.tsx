import { useEffect, useState, type ReactNode } from "react";
import { fetchOffice, type OfficeData } from "./api";

const REFRESH_MS = 60_000;

/** The top bar's LLM and host labels from `/api/office`, around whatever sits between them. */
export default function TopbarInfo({ children }: { children?: ReactNode }) {
  const [office, setOffice] = useState<OfficeData | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => fetchOffice()
      .then((d) => { if (alive) setOffice(d); })
      .catch(() => { if (alive) setOffice(null); });
    load();
    const id = setInterval(() => { if (document.visibilityState === "visible") load(); }, REFRESH_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const llm = office?.llm;
  const title = llm ? `Mô hình LLM — sâu: ${llm.deep ?? "—"}, nhanh: ${llm.quick ?? "—"}` : "Chưa đọc được cấu hình LLM";
  return (
    <>
      <span className="pill" title={title} aria-label={title}>LLM: {llm?.provider ?? "—"}</span>
      {children}
      {office?.host && <span className="muted host">{office.host}</span>}
    </>
  );
}
