import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { Alert, GradeOrder, Outcome, Proposal, Verdict } from "./types.ts";

/**
 * The desk's ledger: every run, every idea (taken or not), every ruling, alert and outcome, and every
 * backtest in the trial ledger. Agents read it; only desk code writes it, so nobody grades their own
 * homework. The scoreboard, the film room and a dashboard all read from here.
 */
const SCHEMA = `
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS proposals (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, recipe_id TEXT NOT NULL, agent TEXT NOT NULL,
  symbol TEXT NOT NULL, side TEXT NOT NULL, based_on TEXT NOT NULL,
  entry_low REAL NOT NULL, entry_high REAL NOT NULL, stop REAL NOT NULL,
  target1 REAL NOT NULL, target2 REAL NOT NULL, atr REAL NOT NULL, last_close REAL NOT NULL,
  avg_volume REAL NOT NULL, score REAL NOT NULL, why TEXT NOT NULL,
  -- what the Risk Desk sized it at, alerted or not, so skipped ideas can be graded too
  shares INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE (recipe_id, symbol, based_on)
);
CREATE TABLE IF NOT EXISTS verdicts (
  proposal_id TEXT NOT NULL, by TEXT NOT NULL, kind TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
  id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL UNIQUE, shares INTEGER NOT NULL, risk_dollars REAL NOT NULL,
  out_by TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outcomes (
  proposal_id TEXT NOT NULL, grade_order TEXT NOT NULL, trade_date TEXT NOT NULL, status TEXT NOT NULL,
  fill REAL, exit REAL, r REAL NOT NULL, pnl REAL NOT NULL, graded_at TEXT NOT NULL,
  PRIMARY KEY (proposal_id, grade_order)
);
CREATE TABLE IF NOT EXISTS trials (
  id INTEGER PRIMARY KEY AUTOINCREMENT, recipe_id TEXT NOT NULL, genes TEXT NOT NULL, kind TEXT NOT NULL,
  date_from TEXT NOT NULL, date_to TEXT NOT NULL, symbols TEXT NOT NULL, trades INTEGER NOT NULL,
  avg_r REAL, total_r REAL NOT NULL, avg_r_best REAL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS user_actions (
  alert_id TEXT NOT NULL, action TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL
);
-- which Telegram message carries which alert, so a tap or a reply can be traced back to it
CREATE TABLE IF NOT EXISTS alert_messages (
  chat_id TEXT NOT NULL, message_id INTEGER NOT NULL, alert_id TEXT NOT NULL, kind TEXT NOT NULL,
  created_at TEXT NOT NULL, PRIMARY KEY (chat_id, message_id)
);
`;

/** Your answer to an alert: you paper traded it, passed on it, or hit the kill switch from it. */
export type UserActionKind = "paper_trade" | "pass" | "kill";

export interface UserAction {
  alertId: string;
  action: UserActionKind;
  note: string | null;
  createdAt: string;
}

export interface ProposalRow extends Proposal {
  shares: number;
  status: "alerted" | "vetoed" | "shadow";
  createdAt: string;
}

export interface GradedRow {
  proposal: ProposalRow;
  alerted: boolean;
  worst: Outcome;
  best: Outcome | null;
}

export interface TrialRow {
  recipeId: string;
  genes: string;
  kind: string;
  dateFrom: string;
  dateTo: string;
  symbols: string;
  trades: number;
  avgR: number | null;
  totalR: number;
  avgRBest: number | null;
  createdAt: string;
}

const now = () => new Date().toISOString();

export class Ledger {
  readonly db: DatabaseSync;

  constructor(path: string) {
    if (path !== ":memory:") mkdirSync(dirname(path), { recursive: true });
    this.db = new DatabaseSync(path);
    this.db.exec("PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;");
    this.db.exec(SCHEMA);
  }

  close(): void {
    this.db.close();
  }

  startRun(kind: string, note = ""): string {
    const id = `${kind}-${now()}`;
    this.db
      .prepare("INSERT INTO runs (id, kind, started_at, note) VALUES (?, ?, ?, ?)")
      .run(id, kind, now(), note);
    return id;
  }

  finishRun(id: string, note?: string): void {
    this.db
      .prepare("UPDATE runs SET finished_at = ?, note = COALESCE(?, note) WHERE id = ?")
      .run(now(), note ?? null, id);
  }

  hasProposal(recipeId: string, symbol: string, basedOn: string): boolean {
    return (
      this.db
        .prepare("SELECT 1 FROM proposals WHERE recipe_id = ? AND symbol = ? AND based_on = ?")
        .get(recipeId, symbol, basedOn) !== undefined
    );
  }

  addProposal(p: Proposal, shares: number, status: ProposalRow["status"]): void {
    this.db
      .prepare(
        `INSERT INTO proposals (id, run_id, recipe_id, agent, symbol, side, based_on, entry_low, entry_high, stop,
          target1, target2, atr, last_close, avg_volume, score, why, shares, status, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(
        p.id,
        p.runId,
        p.recipeId,
        p.agent,
        p.symbol,
        p.side,
        p.basedOn,
        p.entryLow,
        p.entryHigh,
        p.stop,
        p.target1,
        p.target2,
        p.atr,
        p.lastClose,
        p.avgVolume,
        p.score,
        p.why,
        shares,
        status,
        now(),
      );
  }

  addVerdict(v: Verdict): void {
    this.db
      .prepare("INSERT INTO verdicts (proposal_id, by, kind, reason, created_at) VALUES (?, ?, ?, ?, ?)")
      .run(v.proposalId, v.by, v.kind, v.reason, now());
  }

  verdicts(proposalId: string): Verdict[] {
    return this.db
      .prepare("SELECT proposal_id, by, kind, reason FROM verdicts WHERE proposal_id = ? ORDER BY rowid")
      .all(proposalId)
      .map((row) => ({
        proposalId: String(row.proposal_id),
        by: String(row.by),
        kind: row.kind as Verdict["kind"],
        reason: String(row.reason),
      }));
  }

  addAlert(a: Alert): void {
    this.db
      .prepare(
        "INSERT INTO alerts (id, proposal_id, shares, risk_dollars, out_by, text, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
      )
      .run(a.id, a.proposalId, a.shares, a.riskDollars, a.outBy, a.text, a.createdAt);
  }

  alertsFor(basedOn: string): Alert[] {
    return this.db
      .prepare(
        `SELECT a.* FROM alerts a JOIN proposals p ON p.id = a.proposal_id WHERE p.based_on = ? ORDER BY a.created_at`,
      )
      .all(basedOn)
      .map(toAlert);
  }

  /** Proposals not yet graded (worst case), oldest first. */
  ungraded(): ProposalRow[] {
    return this.db
      .prepare(
        `SELECT * FROM proposals p WHERE NOT EXISTS
           (SELECT 1 FROM outcomes o WHERE o.proposal_id = p.id AND o.grade_order = 'worst')
         ORDER BY based_on, symbol`,
      )
      .all()
      .map(toProposal);
  }

  saveOutcome(o: Outcome): void {
    this.db
      .prepare(
        `INSERT OR REPLACE INTO outcomes (proposal_id, grade_order, trade_date, status, fill, exit, r, pnl, graded_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(o.proposalId, o.order, o.tradeDate, o.status, o.fill, o.exit, o.r, o.pnl, now());
  }

  /** Every graded proposal, oldest first, alerted or not. */
  graded(filter: { recipeId?: string; alertedOnly?: boolean } = {}): GradedRow[] {
    const rows = this.db
      .prepare(
        `SELECT p.*, (SELECT COUNT(*) FROM alerts a WHERE a.proposal_id = p.id) AS alerted,
           w.trade_date AS w_date, w.status AS w_status, w.fill AS w_fill, w.exit AS w_exit, w.r AS w_r, w.pnl AS w_pnl,
           b.trade_date AS b_date, b.status AS b_status, b.fill AS b_fill, b.exit AS b_exit, b.r AS b_r, b.pnl AS b_pnl
         FROM proposals p
         JOIN outcomes w ON w.proposal_id = p.id AND w.grade_order = 'worst'
         LEFT JOIN outcomes b ON b.proposal_id = p.id AND b.grade_order = 'best'
         WHERE (? IS NULL OR p.recipe_id = ?)
         ORDER BY w.trade_date, p.symbol`,
      )
      .all(filter.recipeId ?? null, filter.recipeId ?? null);
    return rows
      .map((row) => ({
        proposal: toProposal(row),
        alerted: Number(row.alerted) > 0,
        worst: toOutcome(row, "w", "worst"),
        best: row.b_status == null ? null : toOutcome(row, "b", "best"),
      }))
      .filter((g) => !filter.alertedOnly || g.alerted);
  }

  addTrial(t: Omit<TrialRow, "createdAt">): void {
    this.db
      .prepare(
        `INSERT INTO trials (recipe_id, genes, kind, date_from, date_to, symbols, trades, avg_r, total_r, avg_r_best, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(
        t.recipeId,
        t.genes,
        t.kind,
        t.dateFrom,
        t.dateTo,
        t.symbols,
        t.trades,
        t.avgR,
        t.totalR,
        t.avgRBest,
        now(),
      );
  }

  trials(recipeId?: string): TrialRow[] {
    return this.db
      .prepare("SELECT * FROM trials WHERE (? IS NULL OR recipe_id = ?) ORDER BY id")
      .all(recipeId ?? null, recipeId ?? null)
      .map((row) => ({
        recipeId: String(row.recipe_id),
        genes: String(row.genes),
        kind: String(row.kind),
        dateFrom: String(row.date_from),
        dateTo: String(row.date_to),
        symbols: String(row.symbols),
        trades: Number(row.trades),
        avgR: row.avg_r == null ? null : Number(row.avg_r),
        totalR: Number(row.total_r),
        avgRBest: row.avg_r_best == null ? null : Number(row.avg_r_best),
        createdAt: String(row.created_at),
      }));
  }

  alert(id: string): Alert | null {
    const row = this.db.prepare("SELECT * FROM alerts WHERE id = ?").get(id);
    return row ? toAlert(row) : null;
  }

  /** Ties a sent Telegram message to its alert. kind "alert" is the alert; "why" asks why you passed. */
  addAlertMessage(chatId: string, messageId: number, alertId: string, kind: "alert" | "why"): void {
    this.db
      .prepare(
        "INSERT OR REPLACE INTO alert_messages (chat_id, message_id, alert_id, kind, created_at) VALUES (?, ?, ?, ?, ?)",
      )
      .run(chatId, messageId, alertId, kind, now());
  }

  alertMessage(chatId: string, messageId: number): { alertId: string; kind: "alert" | "why" } | null {
    const row = this.db
      .prepare("SELECT alert_id, kind FROM alert_messages WHERE chat_id = ? AND message_id = ?")
      .get(chatId, messageId);
    return row ? { alertId: String(row.alert_id), kind: row.kind as "alert" | "why" } : null;
  }

  addUserAction(alertId: string, action: UserActionKind, note: string | null = null): void {
    this.db
      .prepare("INSERT INTO user_actions (alert_id, action, note, created_at) VALUES (?, ?, ?, ?)")
      .run(alertId, action, note, now());
  }

  /** Adds your few words to the latest pass on an alert. False if you never passed on it. */
  notePass(alertId: string, note: string): boolean {
    const result = this.db
      .prepare(
        `UPDATE user_actions SET note = ? WHERE rowid =
           (SELECT MAX(rowid) FROM user_actions WHERE alert_id = ? AND action = 'pass')`,
      )
      .run(note, alertId);
    return Number(result.changes) > 0;
  }

  /** Your latest paper trade or pass on an alert; a kill switch tap is not an answer to the alert. */
  userAction(alertId: string): UserAction | null {
    const row = this.db
      .prepare(
        `SELECT * FROM user_actions WHERE alert_id = ? AND action IN ('paper_trade', 'pass')
         ORDER BY rowid DESC LIMIT 1`,
      )
      .get(alertId);
    return row
      ? {
          alertId: String(row.alert_id),
          action: row.action as UserActionKind,
          note: row.note == null ? null : String(row.note),
          createdAt: String(row.created_at),
        }
      : null;
  }

  getState(key: string): string | null {
    const row = this.db.prepare("SELECT value FROM state WHERE key = ?").get(key);
    return row ? String(row.value) : null;
  }

  setState(key: string, value: string): void {
    this.db
      .prepare("INSERT OR REPLACE INTO state (key, value, updated_at) VALUES (?, ?, ?)")
      .run(key, value, now());
  }
}

type Row = Record<string, unknown>;

function toProposal(row: Row): ProposalRow {
  return {
    id: String(row.id),
    runId: String(row.run_id),
    recipeId: String(row.recipe_id),
    agent: String(row.agent),
    symbol: String(row.symbol),
    side: row.side as ProposalRow["side"],
    basedOn: String(row.based_on),
    entryLow: Number(row.entry_low),
    entryHigh: Number(row.entry_high),
    stop: Number(row.stop),
    target1: Number(row.target1),
    target2: Number(row.target2),
    atr: Number(row.atr),
    lastClose: Number(row.last_close),
    avgVolume: Number(row.avg_volume),
    score: Number(row.score),
    why: String(row.why),
    shares: Number(row.shares),
    status: row.status as ProposalRow["status"],
    createdAt: String(row.created_at),
  };
}

function toAlert(row: Row): Alert {
  return {
    id: String(row.id),
    proposalId: String(row.proposal_id),
    shares: Number(row.shares),
    riskDollars: Number(row.risk_dollars),
    outBy: String(row.out_by),
    text: String(row.text),
    createdAt: String(row.created_at),
  };
}

function toOutcome(row: Row, prefix: "w" | "b", order: GradeOrder): Outcome {
  const num = (v: unknown) => (v == null ? null : Number(v));
  return {
    proposalId: String(row.id),
    order,
    tradeDate: String(row[`${prefix}_date`]),
    status: row[`${prefix}_status`] as Outcome["status"],
    fill: num(row[`${prefix}_fill`]),
    exit: num(row[`${prefix}_exit`]),
    r: Number(row[`${prefix}_r`]),
    pnl: Number(row[`${prefix}_pnl`]),
  };
}
