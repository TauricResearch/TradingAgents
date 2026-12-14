// The paper-only guard. The desk sends alerts and never trades: every network request it makes goes
// through `dataFetch`, which allows only GET requests to market data hosts, or `alertFetch`, which
// allows only the few Telegram bot calls phone alerts need. No broker trading host is on either
// list, and test/guard.test.ts fails the build if order code appears anywhere in the desk.

/** Hosts the desk may read from. Market data only: no host here can take an order. */
export const DATA_HOSTS: ReadonlySet<string> = new Set(["api.tauric.ai", "data.alpaca.markets"]);

export class GuardError extends Error {}

/** Throws unless the request is a GET to a data host. */
export function checkRequest(url: string, method = "GET"): URL {
  const parsed = new URL(url);
  if (method.toUpperCase() !== "GET") {
    throw new GuardError(`paper-only guard: ${method} ${parsed.host} refused; the desk only reads data`);
  }
  if (parsed.protocol !== "https:" || !DATA_HOSTS.has(parsed.host)) {
    throw new GuardError(`paper-only guard: ${parsed.host} is not a market data host the desk may call`);
  }
  return parsed;
}

/** `fetch` for the desk: GET only, data hosts only. */
export function dataFetch(url: string, headers: Record<string, string> = {}): Promise<Response> {
  checkRequest(url, "GET");
  return fetch(url, { method: "GET", headers });
}

/**
 * The phone-alert host and the only bot calls the desk makes there: who am I, read taps and replies,
 * send text, acknowledge a tap, and swap an alert's buttons once you've chosen.
 */
export const ALERT_HOST = "api.telegram.org";
export const ALERT_METHODS: ReadonlySet<string> = new Set([
  "getMe",
  "getUpdates",
  "sendMessage",
  "answerCallbackQuery",
  "editMessageReplyMarkup",
]);

/** Throws unless the request is a GET to one of the allowed Telegram bot methods. */
export function checkAlertRequest(url: string, method = "GET"): URL {
  const parsed = new URL(url);
  if (method.toUpperCase() !== "GET") {
    throw new GuardError(`paper-only guard: ${method} ${parsed.host} refused`);
  }
  const call = /^\/bot[^/]+\/([A-Za-z]+)$/.exec(parsed.pathname)?.[1];
  if (parsed.protocol !== "https:" || parsed.host !== ALERT_HOST || !call || !ALERT_METHODS.has(call)) {
    throw new GuardError(`paper-only guard: ${call ?? "that call"} is not a Telegram call the desk may make`);
  }
  return parsed;
}

/** `fetch` for phone alerts: GET only, the Telegram bot methods above only. */
export function alertFetch(url: string): Promise<Response> {
  checkAlertRequest(url, "GET");
  return fetch(url, { method: "GET" });
}
