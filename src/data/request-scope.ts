// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * A turn's requests. The engine runs each turn within its own scope, which the lead agent and its
 * specialists share; a source that only reads asks an identical request once in it.
 */
import { AsyncLocalStorage } from "node:async_hooks";

type Turn = { asked: Map<string, Promise<unknown>>; signal: AbortSignal };

const turns = new AsyncLocalStorage<Turn>();

/**
 * Run `work` as one turn, which ends with `signal` or once `work` settles: identical reads within it are
 * asked once, and none outlives it.
 */
export async function withinTurn<T>(work: () => Promise<T>, signal?: AbortSignal): Promise<T> {
  const over = new AbortController();
  try {
    return await turns.run(
      { asked: new Map(), signal: signal ? AbortSignal.any([signal, over.signal]) : over.signal },
      work,
    );
  } finally {
    over.abort();
  }
}

/**
 * The answer to the request `key` names, asked with the signal `ask` is given. Within a turn it is
 * asked once, under the turn's signal, and shared by every identical request until it is not `kept` (a
 * failure), when the next one asks again; each caller stops waiting when its own `signal` ends. Outside
 * a turn it is asked each time, under the caller's signal.
 */
export function oncePerTurn<T>(
  key: string,
  ask: (signal: AbortSignal) => Promise<T>,
  kept: (answer: T) => boolean,
  signal: AbortSignal,
): Promise<T> {
  const turn = turns.getStore();
  if (!turn) return ask(signal);
  // A caller that has stopped waiting starts nothing for others to share.
  if (signal.aborted) return Promise.reject(signal.reason);
  let answer = turn.asked.get(key) as Promise<T> | undefined;
  if (!answer) {
    const asked = ask(turn.signal).then(
      (value) => {
        if (!kept(value)) turn.asked.delete(key);
        return value;
      },
      (error: unknown) => {
        turn.asked.delete(key);
        throw error;
      },
    );
    turn.asked.set(key, asked);
    answer = asked;
  }
  return until(answer, signal);
}

/** `work`'s outcome, or the signal's reason once it ends first. */
function until<T>(work: Promise<T>, signal: AbortSignal): Promise<T> {
  if (signal.aborted) return Promise.reject(signal.reason);
  return new Promise<T>((resolve, reject) => {
    const stop = () => reject(signal.reason);
    signal.addEventListener("abort", stop, { once: true });
    work.then(resolve, reject).finally(() => signal.removeEventListener("abort", stop));
  });
}
