// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

export type PaperPosition = {
  quantity: number;
  average_cost: number;
  last_close?: number;
  last_close_date?: string;
};

export type PaperTrade = {
  date: string;
  instrument: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
};

export type PaperState = {
  starting_cash: number;
  cash: number;
  positions: Record<string, PaperPosition>;
  trades: PaperTrade[];
};

export type PaperTradeInput = {
  date: string;
  instrument: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
  max_weight?: number;
};

export class PaperTradeError extends Error {}

export function initialPaperState(startingCash = 100_000): PaperState {
  if (!Number.isFinite(startingCash) || startingCash <= 0) {
    throw new PaperTradeError("starting_cash must be positive");
  }
  return { starting_cash: startingCash, cash: startingCash, positions: {}, trades: [] };
}

export function paperEquity(state: PaperState): number {
  return (
    state.cash +
    Object.values(state.positions).reduce(
      (total, position) => total + position.quantity * (position.last_close ?? position.average_cost),
      0,
    )
  );
}

export function submitPaperTrade(state: PaperState, input: PaperTradeInput): PaperState {
  const instrument = input.instrument.trim().toUpperCase();
  if (!instrument) throw new PaperTradeError("instrument is required");
  if (!Number.isFinite(input.quantity) || input.quantity <= 0) {
    throw new PaperTradeError("quantity must be positive");
  }
  if (!Number.isFinite(input.price) || input.price <= 0) {
    throw new PaperTradeError("price must be positive");
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(input.date)) {
    throw new PaperTradeError("date must use YYYY-MM-DD");
  }

  const next: PaperState = {
    ...state,
    cash: state.cash,
    positions: { ...state.positions },
    trades: [...state.trades],
  };
  const existing = next.positions[instrument];
  const notional = input.quantity * input.price;

  if (input.side === "buy") {
    if (notional > next.cash + 1e-9) throw new PaperTradeError("insufficient paper cash");
    next.cash -= notional;
    if (existing) {
      const quantity = existing.quantity + input.quantity;
      const cost = existing.quantity * existing.average_cost + notional;
      next.positions[instrument] = {
        ...existing,
        quantity,
        average_cost: cost / quantity,
      };
    } else {
      next.positions[instrument] = {
        quantity: input.quantity,
        average_cost: input.price,
        last_close: input.price,
        last_close_date: input.date,
      };
    }
  } else {
    if (!existing || input.quantity > existing.quantity + 1e-9) {
      throw new PaperTradeError("cannot sell more paper shares than the position holds");
    }
    next.cash += notional;
    const quantity = existing.quantity - input.quantity;
    if (quantity < 1e-9) delete next.positions[instrument];
    else next.positions[instrument] = { ...existing, quantity };
  }

  if (input.max_weight !== undefined) {
    if (!Number.isFinite(input.max_weight) || input.max_weight <= 0 || input.max_weight > 1) {
      throw new PaperTradeError("max_weight must be greater than 0 and at most 1");
    }
    const equity = paperEquity(next);
    const position = next.positions[instrument];
    const weight = position
      ? (position.quantity * (position.last_close ?? position.average_cost)) / equity
      : 0;
    if (weight > input.max_weight + 1e-9) {
      throw new PaperTradeError(
        `paper position would exceed max_weight ${(input.max_weight * 100).toFixed(1)}%`,
      );
    }
  }

  next.trades.push({
    date: input.date,
    instrument,
    side: input.side,
    quantity: input.quantity,
    price: input.price,
  });
  return next;
}

export function markPaperPortfolio(
  state: PaperState,
  date: string,
  closes: Record<string, number>,
): PaperState {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    throw new PaperTradeError("date must use YYYY-MM-DD");
  }
  const positions = { ...state.positions };
  for (const [rawInstrument, rawClose] of Object.entries(closes)) {
    const instrument = rawInstrument.trim().toUpperCase();
    const position = positions[instrument];
    if (!position) continue;
    if (!Number.isFinite(rawClose) || rawClose <= 0) {
      throw new PaperTradeError(`close price for ${instrument} must be positive`);
    }
    positions[instrument] = {
      ...position,
      last_close: rawClose,
      last_close_date: date,
    };
  }
  return { ...state, positions };
}

export function paperFile(dir: string): string {
  return join(dir, "paper-portfolio.json");
}

export async function readPaperState(dir: string): Promise<PaperState | undefined> {
  try {
    const text = await readFile(paperFile(dir), "utf8");
    return JSON.parse(text) as PaperState;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return undefined;
    throw error;
  }
}

export async function writePaperState(dir: string, state: PaperState): Promise<void> {
  await mkdir(dir, { recursive: true });
  await writeFile(paperFile(dir), `${JSON.stringify(state, null, 2)}\n`, "utf8");
}
