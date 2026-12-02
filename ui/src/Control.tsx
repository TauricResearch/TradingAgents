import { useEffect, useRef, useState } from "react";
import { marked } from "marked";
import {
  getJSON, getRun, getRunLog, getReports, getReportContent, getReportTree, getReportFile, getReportFull,
  postRun, postResearch, postLogin, getLoginReady,
  type Status as StatusData, type RunStatus, type RunLog, type Report, type TreeNode,
} from "./api";
import { CONTROL_SECTIONS, highlight, useHashParams } from "./hashParams";

const REFRESH_MS = 30_000;
const RUN_POLL_MS = 2_000;
const LOG_POLL_MS = 1_000;
const CONFIRM_COMMANDS = new Set(["morning", "evening", "research"]);

const FILTERS = ["all", "morning", "evening", "ranking", "research"] as const;
type Filter = (typeof FILTERS)[number];
const LABELS: Record<string, string> = { all: "Tất cả", morning: "Morning", evening: "Evening", ranking: "Ranking", research: "Research" };
const badge = (type: string) => <span className={`report-badge report-badge-${type}`}>{type}</span>;

const IDLE_RUN: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };

// Scrolls the list to its selected row. Instant, and the page itself stays where it was.
function revealSelectedReport() {
  const row = document.querySelector(".control-reports .report-item-active");
  if (!row?.scrollIntoView) return;
  const { scrollX, scrollY } = window;
  row.scrollIntoView({ block: "nearest" });
  if (window.scrollX !== scrollX || window.scrollY !== scrollY) window.scrollTo(scrollX, scrollY);
}

function FileTree({ nodes, onSelect }: { nodes: TreeNode[]; onSelect?: (path: string) => void }) {
  return (
    <ul className="report-tree">
      {nodes.map((node) =>
        node.type === "dir" ? (
          <li key={node.path} className="tree-folder">
            <details open>
              <summary>{node.name}</summary>
              {node.children && <FileTree nodes={node.children} onSelect={onSelect} />}
            </details>
          </li>
        ) : (
          <li key={node.path} className="tree-file" onClick={() => onSelect?.(node.path)}>
            {node.name}
          </li>
        )
      )}
    </ul>
  );
}

export function ControlView({ status, run = IDLE_RUN, log, reports, hasApiKey, reportContent, reportTree, onRun, onResearch, onLogin, onSelectReport, onSelectFile, onViewFull, onFilter, filter = "all", targetSection, linkKey, selected = null }: {
  status: StatusData;
  run?: RunStatus;
  log?: RunLog;
  reports: Report[];
  hasApiKey: boolean;
  reportContent?: string;
  reportTree?: TreeNode[];
  onRun?: (cmd: string) => void;
  onResearch?: (ticker: string) => void;
  onLogin?: (otp: string) => void;
  onSelectReport?: (filename: string) => void;
  onSelectFile?: (path: string) => void;
  onViewFull?: () => void;
  onFilter?: (f: Filter) => void;
  filter?: Filter;
  selected?: string | null;
  /** The block a deep link points at; applied once per ``linkKey``. */
  targetSection?: string;
  linkKey?: string;
}) {
  const busy = run.status === "running" || run.status === "started";
  const logRef = useRef<HTMLDivElement>(null);
  const [ticker, setTicker] = useState("");
  const [otp, setOtp] = useState("");

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [log?.total]);

  const fire = (cmd: string) => {
    if (CONFIRM_COMMANDS.has(cmd) && !window.confirm("Lệnh này gọi model, tốn tiền. Chạy?")) return;
    onRun?.(cmd);
  };

  const fireResearch = () => {
    const t = ticker.trim();
    if (!t) return;
    if (!window.confirm(`Research ${t} — gọi model, tốn tiền. Chạy?`)) return;
    onResearch?.(t);
  };

  const filtered = filter === "all" ? reports : reports.filter((r) => r.type === filter);
  const html = reportContent ? marked.parse(reportContent, { async: false }) as string : "";
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = contentRef.current;
    if (!el) return;
    const handler = (e: MouseEvent) => {
      const a = (e.target as HTMLElement).closest("a");
      if (!a) return;
      const href = a.getAttribute("href");
      if (!href || href.startsWith("http") || href.startsWith("#")) return;
      e.preventDefault();
      onSelectFile?.(href);
    };
    el.addEventListener("click", handler);
    return () => el.removeEventListener("click", handler);
  });

  // The view only renders once there is data. Refreshes leave the deps alone, so a link highlights once.
  const rootRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const section = CONTROL_SECTIONS.find((s) => s === targetSection);
    if (!section) return;
    const el = rootRef.current?.querySelector<HTMLElement>(`[data-section="${section}"]`);
    if (el) return highlight(el); // the cleanup drops the highlight on a new link and on unmount
  }, [targetSection, linkKey]);

  return (
    <div ref={rootRef}>
      {(status.tcbs.expired || !status.tcbs.signed_in || (status.tcbs.signed_in && !status.tcbs.expires_at)) && (
        <div className="control-login banner bad" role="alert" data-section="login" aria-labelledby="control-login-msg">
          <span id="control-login-msg">⚠ {status.tcbs.expired ? "Đăng nhập TCBS đã hết hạn" : status.tcbs.signed_in ? "Phiên TCBS có vấn đề — đăng nhập lại" : "Chưa đăng nhập TCBS"}</span>
          {hasApiKey ? (
            <div className="control-login-form">
              <span className="muted">Smart OTP:</span>
              <input
                type="text"
                placeholder="······"
                maxLength={6}
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
                style={{ width: 100, fontFamily: "monospace", letterSpacing: 4, textAlign: "center" }}
              />
              <button onClick={() => { if (otp.length === 6) onLogin?.(otp); }}>Đăng nhập</button>
            </div>
          ) : (
            <span>Không tìm thấy API key. Chạy <code>tradingagents login tcbs</code> từ CLI trước.</span>
          )}
        </div>
      )}

      <div className="control-buttons" data-section="run" role="group" aria-label="Chạy lệnh">
        <button disabled={busy || !status.tcbs.signed_in || status.tcbs.expired} onClick={() => fire("morning")}>Morning</button>
        <button disabled={busy || !status.tcbs.signed_in || status.tcbs.expired} onClick={() => fire("evening")}>Evening</button>
        <button disabled={busy} onClick={() => fire("collect")}>Collect</button>
        <span className="separator" />
        <input
          type="text"
          placeholder="Mã, VD: TCB.VN"
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") fireResearch(); }}
          disabled={busy}
        />
        <button disabled={busy || !ticker.trim()} onClick={fireResearch}>Research</button>
        {busy && <span className="muted">Đang chạy {run.command}…</span>}
        {run.status === "done" && run.finished_at && <span className="muted">Xong lúc {run.finished_at}</span>}
        {run.status === "error" && <span className="down">Lỗi: {run.error}</span>}
      </div>

      <div className="control-main">
        {reportTree && (
          <div className="control-tree-sidebar">
            <button className="chip chip-full" onClick={onViewFull}>Xem tất cả</button>
            <FileTree nodes={reportTree} onSelect={onSelectFile} />
          </div>
        )}
        <div className="control-content">
          {(busy || (run.status !== "idle" && !html)) && log && log.lines.length > 0 ? (
            <div className="control-log" ref={logRef}><pre>{log.lines.join("\n")}{run.status === "done" ? `\n\n✅ ${run.command} xong lúc ${run.finished_at}` : run.status === "error" ? `\n\n❌ Lỗi: ${run.error}` : ""}</pre></div>
          ) : html ? (
            <div ref={contentRef} className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />
          ) : (
            <div className="muted" style={{ textAlign: "center", padding: 40 }}>
              {busy ? "Đang chạy…" : "Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu."}
            </div>
          )}
        </div>

        <section className="control-reports" data-section="reports" aria-label="Danh sách báo cáo">
          <div className="reports-filters">
            {FILTERS.map((f) => (
              <button key={f} className={`chip ${filter === f ? "chip-active" : ""}`} onClick={() => onFilter?.(f)}>
                {LABELS[f]}
              </button>
            ))}
          </div>
          <div className="reports-list">
            {filtered.length === 0 && <div className="muted">Không có báo cáo.</div>}
            {filtered.map((r) => (
              <div key={r.name} className={`report-item${r.name === selected ? " report-item-active" : ""}`}
                aria-current={r.name === selected ? "true" : undefined} onClick={() => onSelectReport?.(r.name)}>
                <div className="report-item-head">{badge(r.type)}<span className="report-item-date">{r.date}</span></div>
                <div className="report-item-name">{r.ticker ?? r.basket ?? r.name}</div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

export default function Control() {
  const [status, setStatus] = useState<StatusData | null>(null);
  const [run, setRun] = useState<RunStatus>(IDLE_RUN);
  const [log, setLog] = useState<RunLog>({ lines: [], total: 0 });
  const [reports, setReports] = useState<Report[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [content, setContent] = useState<string | null>(null);
  const [tree, setTree] = useState<TreeNode[] | undefined>(undefined);
  const [filter, setFilter] = useState<Filter>("all");
  const [hasApiKey, setHasApiKey] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reportsSettled, setReportsSettled] = useState(false);
  const [reveal, setReveal] = useState<{ name: string } | null>(null);
  const ready = status !== null;
  const { params, query } = useHashParams();
  const linkedReport = params.get("report");
  const linkedFilter = FILTERS.find((f) => f === params.get("filter"));
  const appliedReportQuery = useRef<string | null>(null);
  const openedByLink = useRef(false);
  const watchedRun = useRef(false);

  // The row exists only once the screen is up, which may be after the list arrives.
  useEffect(() => {
    if (reveal && ready) revealSelectedReport();
  }, [reveal, ready]);

  useEffect(() => {
    let alive = true;
    const load = () => getJSON<StatusData>("/api/status").then((d) => { if (alive) { setStatus(d); setError(null); } })
      .catch((e: Error) => { if (alive) setError(e.message); });
    load();
    const id = setInterval(() => { if (document.visibilityState === "visible") load(); }, REFRESH_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  useEffect(() => {
    getLoginReady().then((r) => setHasApiKey(r.has_api_key)).catch(() => {});
  }, []);

  useEffect(() => {
    getRun().then(setRun).catch(() => {});
    getReports()
      .then((r) => { setReports(r); setReportsSettled(true); })
      .catch(() => setReportsSettled(true));
  }, []);

  // Keyed on the raw query: a link applies once, and a later one without a filter keeps the current one.
  useEffect(() => {
    if (linkedFilter) setFilter(linkedFilter);
  }, [query, linkedFilter]);

  useEffect(() => {
    if (!reportsSettled || appliedReportQuery.current === query) return;
    appliedReportQuery.current = query;
    if (linkedReport && reports.some((r) => r.name === linkedReport)) {
      openedByLink.current = true;
      setSelected(linkedReport);
      setReveal({ name: linkedReport });
    }
  }, [query, linkedReport, reportsSettled, reports]);

  useEffect(() => {
    if (run.status !== "running" && run.status !== "started") return;
    const poll = setInterval(() => { getRun().then(setRun).catch(() => {}); }, RUN_POLL_MS);
    return () => clearInterval(poll);
  }, [run.status]);

  useEffect(() => {
    if (run.status !== "running" && run.status !== "started") return;
    const poll = setInterval(() => {
      getRunLog(log.total).then((r) => {
        if (r.lines.length > 0) setLog((prev) => ({ lines: [...prev.lines, ...r.lines], total: r.total }));
      }).catch(() => {});
    }, LOG_POLL_MS);
    return () => clearInterval(poll);
  }, [run.status, log.total]);

  useEffect(() => {
    if (run.status === "running" || run.status === "started") watchedRun.current = true;
    if (run.status === "done" && run.report) {
      // a run that had already finished when the screen opened must not replace the linked report
      if (watchedRun.current || !openedByLink.current) setSelected(run.report);
      getReports().then(setReports).catch(() => {});
    }
  }, [run.status, run.report]);

  useEffect(() => {
    if (!selected) { setContent(null); setTree(undefined); return; }
    setContent(null);
    setTree(undefined);
    // A link can replace a selection that is still loading; the late answer must not win.
    let current = true;
    const show = (r: { content: string }) => { if (current) setContent(r.content); };
    const report = reports.find((r) => r.name === selected);
    if (report?.is_dir) {
      getReportTree(selected).then((t) => { if (current) setTree(t); }).catch(() => {});
      getReportFull(selected).then(show).catch(() => {
        getReportContent(selected).then(show).catch(() => {});
      });
    } else {
      getReportContent(selected).then(show).catch(() => {});
    }
    return () => { current = false; };
  }, [selected, reports]);

  const onRun = (cmd: string) => {
    setLog({ lines: [], total: 0 });
    postRun(cmd)
      .then((r) => setRun({ ...r, status: "running", command: cmd, started_at: r.started_at }))
      .catch((e: Error) => setError(e.message));
  };

  const onResearch = (t: string) => {
    setLog({ lines: [], total: 0 });
    postResearch(t)
      .then((r) => setRun({ ...r, status: "running", command: "research", started_at: r.started_at }))
      .catch((e: Error) => setError(e.message));
  };

  const onLogin = (otp: string) => {
    postLogin(otp)
      .then(() => {
        getJSON<StatusData>("/api/status").then(setStatus).catch(() => {});
        setHasApiKey(true);
      })
      .catch((e: Error) => setError(e.message));
  };

  const onSelectFile = (path: string) => {
    if (!selected) return;
    getReportFile(selected, path).then((r) => setContent(r.content)).catch(() => {});
  };

  const onViewFull = () => {
    if (!selected) return;
    getReportFull(selected).then((r) => setContent(r.content)).catch(() => {});
  };

  if (!status) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return (
    <>
      {error && <div className="banner" role="status">{error}</div>}
      <ControlView
        status={status} run={run} log={log} reports={reports} hasApiKey={hasApiKey}
        reportContent={content ?? undefined} reportTree={tree}
        onRun={onRun} onResearch={onResearch} onLogin={onLogin}
        onSelectReport={setSelected} onSelectFile={onSelectFile} onViewFull={onViewFull} onFilter={setFilter} filter={filter} selected={selected}
        targetSection={params.get("section") ?? undefined} linkKey={query}
      />
    </>
  );
}
