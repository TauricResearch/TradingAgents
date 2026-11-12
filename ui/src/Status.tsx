import { useEffect, useState } from "react";
import { stamp } from "./format";
import { getJSON, getRun, postRun, type Status as Data, type RunStatus } from "./api";

const REFRESH_MS = 30_000;
const RUN_POLL_MS = 2_000;
const CONFIRM_COMMANDS = new Set(["morning", "evening"]);

/** "2026-11-07T09:00" -> "09:00 ngày 07/11". */
export const expiryLabel = (iso: string) => {
  const m = /^\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  return m ? `${m[3]}:${m[4]} ngày ${m[2]}/${m[1]}` : iso;
};

const countdown = (iso: string, now: number) => {
  const left = Math.floor((new Date(iso).getTime() - now) / 1000);
  if (Number.isNaN(left)) return "";
  if (left < 60) return " (dưới 1 phút)";
  const h = Math.floor(left / 3600), m = Math.floor((left % 3600) / 60);
  return h ? ` (còn ${h} giờ ${m} phút)` : ` (còn ${m} phút)`;
};

const IDLE_RUN: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null };

export function StatusView({ data, run = IDLE_RUN, onRun }: { data: Data; run?: RunStatus; onRun?: (cmd: string) => void }) {
  const s = data.scan;
  const busy = run.status === "running" || run.status === "started";

  const fire = (cmd: string) => {
    if (CONFIRM_COMMANDS.has(cmd)) {
      if (!window.confirm("Lệnh này gọi model, tốn tiền. Chạy?")) return;
    }
    onRun?.(cmd);
  };

  return (
    <div className="row">
      <div className="panel">
        <div className="label">Vòng quét</div>
        {!s.running ? "Không chạy" : <>
          {s.in_session ? "Đang trong phiên" : "Ngoài phiên"}{s.no_session && " · hôm nay không có phiên"}
          <div>Thành công cuối: {s.last_ok ?? "—"} · thử cuối: {s.last_try ?? "—"} · tới: {s.next_at ?? "—"}</div>
          {s.error && <div className="down">Lỗi ({s.failures} lần): {s.error}</div>}
          {s.book_error && <div className="down">Tài khoản: {s.book_error}</div>}
        </>}
      </div>
      <div className="panel">
        <div className="label">Đăng nhập TCBS</div>
        {data.tcbs.expired ? <>Phiên đăng nhập đã hết hạn: <code>tradingagents login tcbs</code></> : data.tcbs.signed_in ? <>Hết hạn lúc {data.tcbs.expires_at ? expiryLabel(data.tcbs.expires_at) : "—"}{data.tcbs.expires_at && countdown(data.tcbs.expires_at, Date.now())}</> : <>Chưa đăng nhập: <code>tradingagents login tcbs</code></>}
      </div>
      <div className="panel">
        <div className="label">DocGraph</div>
        {data.docgraph.configured ? <>Đã cấu hình: {data.docgraph.url}</> : "Chưa cấu hình"}
        <div className="muted">Không kiểm tra server có đang chạy.</div>
      </div>
      <div className="panel">
        <div className="label">Thu thập dữ liệu (collect)</div>
        {data.collect ? <>Ngày {stamp(data.collect.day)}, xong lúc {stamp(data.collect.at)}</> : "Chưa chạy"}
      </div>
      <div className="panel run-panel">
        <div className="label">Chạy lệnh</div>
        <div className="run-buttons">
          <button disabled={busy} onClick={() => fire("morning")}>Morning</button>
          <button disabled={busy} onClick={() => fire("evening")}>Evening</button>
          <button disabled={busy} onClick={() => fire("collect")}>Collect</button>
        </div>
        {busy && <div className="run-status">Đang chạy {run.command}… (bắt đầu {run.started_at})</div>}
        {run.status === "done" && run.finished_at && <div className="run-status">Xong lúc {run.finished_at}</div>}
        {run.status === "error" && <div className="run-status down">Lỗi: {run.error}</div>}
      </div>
    </div>
  );
}

export default function Status() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [run, setRun] = useState<RunStatus>(IDLE_RUN);

  useEffect(() => {
    let alive = true;
    const load = () => getJSON<Data>("/api/status").then((d) => { if (alive) { setData(d); setError(null); } })
      .catch((e: Error) => { if (alive) setError(e.message); });
    load();
    const every = window.setInterval(() => { if (document.visibilityState === "visible") load(); }, REFRESH_MS);
    return () => { alive = false; window.clearInterval(every); };
  }, []);

  useEffect(() => {
    let alive = true;
    getRun().then((r) => { if (alive) setRun(r); }).catch(() => {});
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (run.status !== "running" && run.status !== "started") return;
    const poll = window.setInterval(() => {
      getRun().then(setRun).catch(() => {});
    }, RUN_POLL_MS);
    return () => window.clearInterval(poll);
  }, [run.status]);

  const onRun = (cmd: string) => {
    postRun(cmd)
      .then((r) => setRun({ ...r, status: "running", command: cmd, started_at: r.started_at }))
      .catch((e: Error) => setError(e.message));
  };

  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <StatusView data={data} run={run} onRun={onRun} />;
}
