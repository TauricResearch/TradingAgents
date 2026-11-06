"""A Telegram bot over the routines: ask in the chat, get the analyses and reports in the chat.

``tradingagents telegram`` runs it in the foreground on this machine, long-polling Telegram's Bot
API (nothing to host, no port opened). It stops answering when the machine sleeps or the process ends.

- **Only the allowed users.** ``TELEGRAM_ALLOWED_USERS`` lists numeric user ids, in a private chat.
  Anyone else gets no answer, except that with no list set the bot tells a sender their own id, and
  nothing more, so the list can be filled in.
- **It reads and reports; it cannot place an order.** No command reaches an order endpoint, and
  nothing a message says goes to a model: messages are matched to fixed commands only.
- **What costs is confirmed:** ``/rank`` and ``/analyze`` run only with ``ok`` after them.
- **One job at a time**, on a worker thread, so polling goes on and the chat can be told it is busy.
- **Commands waiting while it was off are dropped at start**, so an old ``/rank ok`` never fires.
- **The token stays out of logs.** A network error's text can carry the URL, and with it the
  token, so only the error's type is logged, and anything sent to the chat is scrubbed of it.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

API = "https://api.telegram.org"
POLL_SECONDS = 30
MESSAGE_CHARS = 4000         # Telegram's limit is 4096
_SYMBOL = re.compile(r"^[A-Z0-9]{3,10}$")
HELP = """Lệnh:
/scan - quét giá trong phiên so với kế hoạch
/plan - kế hoạch, các đợt, lệnh cần đặt
/morning - báo cáo trước phiên (gọi model nhẹ)
/evening - báo cáo sau phiên (sau 15:00, khoảng 2 phút)
/paper - tài khoản ảo
/summary - thật, ảo, VN30, lớp rủi ro
/capture - lưu lệnh khớp thật hôm nay
/collect - lưu nến và từng lệnh khớp (sau 15:00, khoảng 10 phút)
/report morning|evening|rank - gửi lại báo cáo gần nhất
/analyze TCB ok - phân tích đầy đủ một mã (tốn một lượt model)
/rank ok - lập lại kế hoạch VN30 (tốn nhiều model nhất)
Bot chỉ đọc và báo cáo, không đặt lệnh."""

# The menu Telegram shows when "/" is typed. Picking one sends it at once, without its arguments, so
# /rank and /analyze answer with what to send, and /report sends the morning's.
MENU = (
    ("scan", "Quét giá trong phiên so với kế hoạch"),
    ("plan", "Kế hoạch, các đợt, lệnh cần đặt"),
    ("morning", "Báo cáo trước phiên"),
    ("evening", "Báo cáo sau phiên (sau 15:00)"),
    ("paper", "Tài khoản ảo"),
    ("summary", "Thật, ảo so với VN30"),
    ("capture", "Lưu lệnh khớp thật hôm nay"),
    ("collect", "Lưu nến và từng lệnh khớp (sau 15:00)"),
    ("report", "Gửi lại báo cáo: /report morning, evening, rank"),
    ("analyze", "Phân tích đầy đủ một mã: /analyze TCB ok"),
    ("rank", "Lập lại kế hoạch VN30: /rank ok"),
    ("help", "Danh sách lệnh"),
)


def allowed_users(text: str | None = None) -> set[int]:
    text = os.environ.get("TELEGRAM_ALLOWED_USERS", "") if text is None else text
    return {int(x) for x in re.split(r"[,\s]+", text.strip()) if x.lstrip("-").isdigit()}


def split_message(text: str, limit: int = MESSAGE_CHARS) -> list[str]:
    """The text in pieces Telegram accepts, broken at line ends where it can."""
    pieces, current = [], ""
    for line in (text or "").splitlines() or [""]:
        while len(line) > limit:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) + 1 > limit:
            pieces.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    if current.strip() or not pieces:
        pieces.append(current or "(trống)")
    return pieces


# --- the replies ----------------------------------------------------------------------------------

def _pct(v) -> str:
    return "-" if v is None else f"{v:+.1%}"


def _money(v) -> str:
    return "-" if v is None else f"{v:,.0f}"


def plan_text(w, plan=None, decisions=None) -> str:
    """The plan and the orders, for a chat: lines, not tables."""
    from tradingagents import daily

    if w is None:
        return "Chưa có kế hoạch: chạy /rank ok."
    s = w.stance
    lines = [f"Kế hoạch {w.basket} từ {w.ranked_on} ({s.stance}): hôm nay giữ {w.exposure_pct:g}% vốn bằng cổ phiếu, tối đa {s.target_pct:g}%."]
    for t in w.triggers:
        name = "Giảm" if t.label == "cut" else f"Đợt {t.label}"
        state = (f"đạt {t.hit}" if t.hit else "tự kiểm tra" if not t.checkable
                 else f"cách {t.distance:+.1%}" if t.rule and t.last_close else "chưa đạt")
        lines.append(f"- {name} {t.change}: {t.rule.describe() if t.rule else t.trigger[:80]} ({state})")
    if plan is not None:
        by = {(d.proposal.symbol, d.proposal.side): d for d in decisions or []}
        lines += ["", f"Tài khoản {plan.capital:,.0f} VND, tiền mặt {plan.cash:,.0f}. Lệnh cần đặt:"]
        todo = [o for o in plan.orders if o.side]
        for o in todo:
            risk = daily.guard_text(by.get((o.symbol, o.side)))
            lines.append(f"- {daily.SIDE_VI[o.side]} {o.symbol} {o.shares + o.odd:,} cổ, giá gần nhất {_money(o.price)} "
                         f"({o.held_pct:.1f}% -> {o.target_pct:.1f}% vốn). Rủi ro: {risk}")
        if not todo:
            lines.append("- Không có.")
    return "\n".join(lines)


def scan_text(r) -> str:
    from tradingagents.scan import LEVEL_VI

    market = "; ".join(f"{k} {v['last']:,.2f} ({_pct(v['change'])})" for k, v in r.indices.items())
    w = r.width
    lines = [f"Quét {r.at}: {market}"]
    if w:
        lines.append(f"Rổ: {w['up']:.0%} tăng, {w['down']:.0%} giảm, khối ngoại {_pct(w['foreign_net'])} khối lượng")
    lines += [f"{'[MỚI] ' if a.new else ''}{LEVEL_VI[a.level]} - {a.symbol}: {a.message}" for a in r.alerts] or ["Không có gì cần chú ý."]
    if r.replan:
        lines += ["", "Có thể cần xếp hạng lại: " + "; ".join(r.replan)]
    if r.executions_added:
        lines.append(f"Đã lưu thêm {r.executions_added} lệnh khớp thật.")
    return "\n".join(lines)


def review_text(review) -> list[str]:
    from tradingagents.daily import HOLDING_VI

    if review is None:
        return []
    lines = ["", "Mã đang giữ: " + review.summary]
    for p in review.positions:
        levels = ", ".join(x for x in (f"cắt lỗ {p.stop:,.0f}" if p.stop else "", f"chốt lời {p.take_profit:,.0f}" if p.take_profit else "") if x)
        lines.append(f"- {p.symbol}: {HOLDING_VI[p.action]} ({p.conviction}/5){', ' + levels if levels else ''}. {p.reason}")
    return lines


def morning_text(m) -> str:
    from tradingagents.global_markets import change_text

    lines = []
    if m.world:
        lines.append("Thế giới: " + "; ".join(f"{r['name']} {change_text(r)}" for r in m.world))
    if m.yesterday.get("rerank"):
        lines.append("Tối qua báo nên xếp hạng lại: " + "; ".join(m.yesterday["rerank"]))
    lines += ["", plan_text(m.watch, m.plan, m.guarded)]
    lines += review_text(m.review)
    if m.alerts:
        lines += ["", "Tin cần đọc:"] + [f"- {'CAO' if a.severity == 'high' else 'vừa'} {a.symbol}: {a.headline}. {a.why}" for a in m.alerts]
    if m.deep_suggested:
        lines += ["", "Nên phân tích sâu: " + "; ".join(f"{c['symbol']} ({', '.join(c['why'])})" for c in m.deep_suggested)]
    return "\n".join(lines)


def evening_text(e) -> str:
    closes = ", ".join(f"{k} {v:,.2f}" for k, v in e.closes.items())
    b = e.breadth
    share = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    lines = [f"{e.basket} {e.day}: {closes}. Trên MA50 {share(b.get('above_ma50'))}, trên MA200 {share(b.get('above_ma200'))}."]
    if e.since:
        lines.append(f"Từ {e.since}: tài khoản {_pct(e.account_return)}, VN30 {_pct(e.index_return)} (chưa tách tiền nạp/rút).")
    if e.paper is not None:
        lines.append(f"Tài khoản ảo: {e.paper.equity:,.0f} VND ({e.paper.account_return:+.2%}), {len(e.paper.trades)} lệnh khớp hôm nay.")
    if e.carried:
        done = sum(1 for o in e.carried if o["done"] >= 0.99)
        lines.append(f"Lệnh sáng nay: {done}/{len(e.carried)} đã thực hiện.")
    lines += ["", plan_text(e.watch, e.plan, e.guarded)]
    lines += review_text(e.review)
    lines += ["", ("Nên xếp hạng lại: " + "; ".join(e.signals)) if e.signals else "Kế hoạch giữ nguyên, chưa cần xếp hạng lại."]
    if e.reports is not None:
        lines += ["", reports_text(e.reports)]
    return "\n".join(lines)


def reports_text(scan) -> str:
    from tradingagents import daily

    return daily.reports_markdown(scan).replace("**", "")


# --- the commands ---------------------------------------------------------------------------------

class Commands:
    """Each command returns ``(text, file or None)``. Only what reads and reports."""

    def __init__(self, config: dict, basket: str = "VN30", portfolio: str = "tcbs"):
        self.config, self.basket, self.portfolio = config, basket, portfolio
        self.notes: list[str] = []

    def book(self):
        from tradingagents.dataflows.vendors import tcbs
        from tradingagents.portfolio import load_portfolio

        try:
            return tcbs.portfolio() if self.portfolio == "tcbs" else load_portfolio(self.portfolio)
        except Exception as exc:  # noqa: BLE001 — the report goes on without the account
            self.notes.append(f"Không đọc được tài khoản: {exc}. Nếu token TCBS đã hết hạn, chạy `tradingagents login tcbs` trên máy.")
            return None

    def _matches(self):
        from tradingagents.dataflows.vendors import tcbs

        return tcbs.all_matches if self.portfolio == "tcbs" else None

    def scan(self, _args):
        from tradingagents import scan

        return scan_text(scan.run(self.config, self.basket, self.book(), capture=self._matches())), None

    def plan(self, _args):
        from tradingagents import daily, rank

        w = rank.watch(self.config, self.basket, date.today().isoformat())
        book = self.book()
        plan = rank.rebalance(w, book) if w is not None and book is not None else None
        decisions = daily.guard_real(self.config, self.basket, plan, w.today) if plan else None
        return plan_text(w, plan, decisions), None

    def morning(self, _args):
        from tradingagents import daily

        result = daily.morning(self.config, self.basket, self.book())
        _md, page = daily.write_report(self.config, "morning", result.basket, result.day, daily.morning_parts(result))
        return morning_text(result), page

    def evening(self, _args):
        from tradingagents import daily, rank

        if not rank.session_closed(date.today().isoformat()):
            return "Phiên chưa đóng cửa: chạy /evening sau 15:00.", None
        result = daily.evening(self.config, self.basket, self.book(), executions=self._matches())
        _md, page = daily.write_report(self.config, "evening", result.basket, result.day, daily.evening_parts(result))
        return evening_text(result), page

    def paper(self, _args):
        from tradingagents import daily, paper

        state = paper.load(self.config, self.basket)
        if state is None:
            return "Chưa có tài khoản ảo: chạy `tradingagents paper start` trên máy.", None
        lines = [daily.paper_evening_markdown(paper.summary(state))]
        lines += [f"- {s}: {q:,.0f} cổ, giá vốn {paper._cost(state, s):,.0f}" for s, q in sorted(paper._shares(state).items())]
        return "\n".join(lines), None

    def summary(self, _args):
        from tradingagents import warehouse

        warehouse.sync(self.config, self.basket)
        _c, rows = warehouse.query(self.config, """SELECT account, MAX(day), COUNT(*),
              (SELECT capital FROM v_equity v WHERE v.basket = e.basket AND v.account = e.account ORDER BY day DESC LIMIT 1),
              (SELECT return_since_start FROM v_equity v WHERE v.basket = e.basket AND v.account = e.account ORDER BY day DESC LIMIT 1),
              (SELECT vn30_since_start FROM v_equity v WHERE v.basket = e.basket AND v.account = e.account ORDER BY day DESC LIMIT 1)
            FROM equity_daily e WHERE basket = ? GROUP BY account""", (self.basket,))
        lines = [f"{a}: {_money(c)} VND, {_pct(r)} (VN30 {_pct(v)}), {n} buổi, tới {d}" for a, d, n, c, r, v in rows]
        _c, rows = warehouse.query(self.config, "SELECT account, status, COUNT(*) FROM guard_decisions WHERE basket = ? GROUP BY account, status", (self.basket,))
        lines += ["Lớp rủi ro: " + ", ".join(f"{a} {s} {n}" for a, s, n in rows)] if rows else []
        return "\n".join(lines) or "Chưa có dữ liệu.", None

    def capture(self, _args):
        from tradingagents import executions

        fetch = self._matches()
        if fetch is None:
            return "Chỉ dùng được với tài khoản TCBS.", None
        kept, added = executions.capture(self.config, self.basket, date.today().isoformat(), fetch)
        return f"{added} lệnh khớp mới, {len(kept)} lệnh đã lưu hôm nay.", None

    def collect(self, _args):
        from tradingagents import collect, rank
        from tradingagents.dataflows.vendors import tcbs

        codes = [r["symbol"] for r in tcbs.list_symbols(self.basket)]
        codes += [c for c in rank.held_codes(self.book()) if c not in codes]
        try:
            r = collect.run(self.config, codes)
        except ValueError:
            return "Phiên còn đang giao dịch: chạy /collect sau 15:00.", None
        text = (f"{r.symbols} mã, ngày {', '.join(sorted(r.days)) or '-'}: thêm {r.bars_added:,} nến, {r.tick_rows:,} lệnh khớp, "
                f"{r.requests:,} request. " + ", ".join(f"{k}: {len(v)}" for k, v in r.statuses.items()))
        return text + (f"\nĐã dừng: {r.stopped}. Chạy lại để làm tiếp." if r.stopped else ""), None

    def report(self, args):
        kind = (args[0].lower() if args else "morning")
        names = {"morning": f"DAILY-{self.basket}-morning_*", "evening": f"DAILY-{self.basket}-evening_*", "rank": f"{self.basket}_*"}
        if kind not in names:
            return "Dùng: /report morning, /report evening hoặc /report rank.", None
        pages = sorted((Path(self.config["results_dir"]).expanduser() / "reports").glob(f"{names[kind]}/complete_report.html"),
                       key=lambda p: p.stat().st_mtime)
        return (f"Báo cáo {kind} gần nhất.", pages[-1]) if pages else (f"Chưa có báo cáo {kind}.", None)

    def analyze(self, args):
        from tradingagents import daily

        code = args[0].upper().removesuffix(".VN") if args else ""
        if not _SYMBOL.fullmatch(code):
            return "Dùng: /analyze TCB ok", None
        if len(args) < 2 or args[1].lower() != "ok":
            return f"Lệnh này tốn một lượt phân tích đầy đủ, khoảng vài phút. Gửi /analyze {code} ok để chạy.", None
        run = daily.deep_analysis(self.config, code, date.today().isoformat(), self.book())
        folder = self.config.get("final_reports_dir")
        files = sorted(Path(folder).expanduser().glob(f"{code}.VN_*.md"), key=lambda p: p.stat().st_mtime) if folder else []
        return f"{code}: {run['rating']}\n\n{run['decision']}", (files[-1] if files else None)

    def rank(self, args):
        from tradingagents import rank

        if not args or args[0].lower() != "ok":
            return "Lệnh này lập lại kế hoạch và tốn nhiều model nhất, khoảng 20–40 phút. Gửi /rank ok để chạy.", None
        result = rank.run(self.basket, book=self.book(), config=self.config)
        s = result.stance
        lines = [f"Xếp hạng {result.basket} {result.as_of}."]
        if s is not None:
            lines.append(f"Giải ngân: {s.exposure_pct:g}% ngay, tối đa {s.target_pct:g}% ({s.stance}).")
        if result.decision is not None:
            picks = sorted(result.decision.picks, key=lambda p: p.rank)
            now = rank.allocate(picks, s)
            lines += [f"{p.rank}. {p.symbol} - {rank.ACTION_VI[p.action]}, "
                      f"{'ngay' if rank.buy_on(p) == 0 else f'đợt {rank.buy_on(p)}'}, {now[p.symbol]:.1f}% vốn, vùng {p.entry_zone}, cắt lỗ {p.stop}"
                      for p in picks]
            lines += ["", result.decision.summary]
        lines += [f"Chưa hoàn tất: {f}" for f in result.failures]
        return "\n".join(lines), result.html_path


# --- the bot --------------------------------------------------------------------------------------

class Bot:
    def __init__(self, token: str, commands: Commands, allowed: set[int], http: Callable | None = None, sleep: Callable = time.sleep):
        self.token, self.commands, self.allowed, self.sleep = token, commands, allowed, sleep
        self.http = http or self._post
        self.offset: int | None = None
        self.running: str | None = None
        self._lock = threading.Lock()
        self.table = {name: getattr(commands, name) for name in (
            "scan", "plan", "morning", "evening", "paper", "summary", "capture", "collect", "report", "analyze", "rank")}

    def _post(self, method: str, data: dict, files: dict | None = None, timeout: float = 60) -> dict:
        response = requests.post(f"{API}/bot{self.token}/{method}", data=data, files=files, timeout=timeout)
        return response.json()

    def _scrub(self, text: str) -> str:
        return str(text).replace(self.token, "***")

    def send(self, chat: int, text: str) -> None:
        for piece in split_message(self._scrub(text)):
            self._call("sendMessage", {"chat_id": chat, "text": piece})

    def send_file(self, chat: int, path) -> None:
        with open(path, "rb") as handle:
            self._call("sendDocument", {"chat_id": chat}, {"document": (self._file_name(Path(path)), handle)}, timeout=120)

    @staticmethod
    def _file_name(path: Path) -> str:
        # Every page is complete_report.html: name it after its run's folder.
        return f"{path.parent.name}.html" if path.name == "complete_report.html" else path.name

    def _call(self, method: str, data: dict, files: dict | None = None, timeout: float = 60) -> dict:
        try:
            body = self.http(method, data, files, timeout) if files else self.http(method, data)
        except requests.RequestException as exc:
            logger.warning("Telegram %s failed: %s", method, type(exc).__name__)       # its text can carry the token
            return {}
        if not body.get("ok"):
            logger.warning("Telegram %s refused: %s", method, self._scrub(body.get("description", "")))
        return body

    def set_menu(self) -> None:
        """Register the commands, so Telegram suggests them when "/" is typed."""
        self._call("setMyCommands", {"commands": json.dumps([{"command": c, "description": d} for c, d in MENU], ensure_ascii=False)})

    def drop_waiting(self) -> None:
        """Forget what was sent while the bot was off: an old command must not run now."""
        body = self._call("getUpdates", {"offset": -1, "timeout": 0})
        updates = body.get("result") or []
        if updates:
            self.offset = updates[-1]["update_id"] + 1

    def handle(self, update: dict, block: bool = False) -> None:
        message = update.get("message") or {}
        text, sender, chat = message.get("text"), (message.get("from") or {}).get("id"), message.get("chat") or {}
        if not text or sender is None or chat.get("type") != "private":
            return
        if not self.allowed:
            self.send(chat["id"], f"ID của bạn: {sender}. Thêm vào .env: TELEGRAM_ALLOWED_USERS={sender}, rồi chạy lại bot.")
            return
        if sender not in self.allowed:
            logger.warning("Telegram: ignored a message from user %s", sender)
            return
        parts = text.strip().split()
        name = parts[0].lstrip("/").split("@")[0].lower() if parts[0].startswith("/") else ""
        if name in ("", "help", "start"):
            self.send(chat["id"], HELP)
            return
        if name not in self.table:
            self.send(chat["id"], f"Không có lệnh /{name}.\n\n{HELP}")
            return
        with self._lock:
            if self.running:
                self.send(chat["id"], f"Đang chạy /{self.running}, thử lại sau khi xong.")
                return
            self.running = name
        if block:
            self._run(name, parts[1:], chat["id"])
        else:
            threading.Thread(target=self._run, args=(name, parts[1:], chat["id"]), daemon=True).start()

    def _run(self, name: str, args: list[str], chat: int) -> None:
        self._call("sendChatAction", {"chat_id": chat, "action": "typing"})
        self.commands.notes = []
        try:
            text, path = self.table[name](args)
            self.send(chat, "\n".join([*self.commands.notes, text]))
            if path:
                self.send_file(chat, path)
        except Exception as exc:  # noqa: BLE001 — the chat is told; the bot goes on
            logger.exception("Telegram /%s failed", name)
            self.send(chat, f"/{name} lỗi: {type(exc).__name__}: {exc}")
        finally:
            with self._lock:
                self.running = None

    def poll_once(self) -> None:
        body = self._call("getUpdates", {"timeout": POLL_SECONDS, **({"offset": self.offset} if self.offset else {})})
        if not body.get("ok"):
            self.sleep(5)
            return
        for update in body.get("result") or []:
            self.offset = update["update_id"] + 1
            self.handle(update)

    def run(self) -> None:
        self.set_menu()
        self.drop_waiting()
        while True:
            self.poll_once()
