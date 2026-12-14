import assert from "node:assert/strict";
import { test } from "node:test";
import { Ledger } from "../src/core/db.ts";
import { checkAlertRequest } from "../src/core/guard.ts";
import type { Alert } from "../src/core/types.ts";
import {
  type ButtonDesk,
  handleUpdates,
  sendAlert,
  sendAlerts,
  TEST_ALERT_ID,
} from "../src/notify/buttons.ts";
import { Telegram, type TgUpdate } from "../src/notify/telegram.ts";

const ME = "42";
const STRANGER = 999;

/** A fake Telegram: records every call, hands out message IDs and serves queued updates once. */
function fakeTelegram() {
  const calls: { method: string; params: URLSearchParams }[] = [];
  const queue: TgUpdate[] = [];
  let nextMessage = 100;
  const fetcher = async (url: string): Promise<Response> => {
    const parsed = checkAlertRequest(url);
    const method = parsed.pathname.split("/").at(-1) as string;
    calls.push({ method, params: parsed.searchParams });
    let result: unknown = true;
    if (method === "sendMessage") result = { message_id: nextMessage++ };
    if (method === "getMe") result = { username: "desk_bot" };
    if (method === "getUpdates") {
      const offset = Number(parsed.searchParams.get("offset") ?? 0);
      result = queue.filter((u) => u.update_id >= offset);
    }
    return new Response(JSON.stringify({ ok: true, result }));
  };
  return { bot: new Telegram("1:x", fetcher), calls, queue };
}

function setup() {
  const ledger = new Ledger(":memory:");
  const tg = fakeTelegram();
  const desk: ButtonDesk = { ledger, bot: tg.bot, chatId: ME };
  return { ledger, desk, ...tg };
}

const ALERT: Alert = {
  id: "alert:2024-07-12:AAPL:rico-breakout-long@abc123",
  proposalId: "2024-07-12:AAPL:rico-breakout-long@abc123",
  shares: 10,
  riskDollars: 50,
  outBy: "13:45",
  text: "DAY TRADE (paper) from Rico\nBUY AAPL between $1.00 and $1.10",
  createdAt: "2024-07-15T12:00:00Z",
};

let updateId = 1;
const tap = (messageId: number, data: string, chatId = Number(ME)): TgUpdate => ({
  update_id: updateId++,
  callback_query: {
    id: `tap${updateId}`,
    from: { id: chatId },
    data,
    message: { message_id: messageId, chat: { id: chatId, type: "private" } },
  },
});
const reply = (replyTo: number, text: string, chatId = Number(ME)): TgUpdate => ({
  update_id: updateId++,
  message: {
    message_id: 1,
    chat: { id: chatId, type: "private" },
    text,
    reply_to_message: { message_id: replyTo },
  },
});

test("each alert goes out with the three buttons", async () => {
  const { desk, calls, ledger } = setup();
  assert.deepEqual(await sendAlerts(desk, [ALERT]), { sent: 1, errors: [] });
  const sent = calls.find((c) => c.method === "sendMessage");
  assert.equal(sent?.params.get("text"), ALERT.text);
  const markup = JSON.parse(sent?.params.get("reply_markup") ?? "{}");
  assert.deepEqual(
    markup.inline_keyboard[0].map((b: { text: string; callback_data: string }) => [b.text, b.callback_data]),
    [
      ["Paper trade it", "take"],
      ["Pass", "pass"],
      ["Kill switch", "kill"],
    ],
  );
  assert.deepEqual(ledger.alertMessage(ME, 100), { alertId: ALERT.id, kind: "alert" });
});

test("Paper trade it logs the tap and shows it on the alert", async () => {
  const { desk, ledger, calls, queue } = setup();
  ledger.addAlert(ALERT);
  await sendAlerts(desk, [ALERT]);
  queue.push(tap(100, "take"));
  assert.deepEqual(await handleUpdates(desk), ["you paper traded AAPL"]);
  assert.equal(ledger.userAction(ALERT.id)?.action, "paper_trade");
  const edit = calls.find((c) => c.method === "editMessageReplyMarkup");
  assert.match(edit?.params.get("reply_markup") ?? "", /Paper traded/);
  assert.ok(calls.some((c) => c.method === "answerCallbackQuery"));
  assert.equal(ledger.getState("kill_switch"), null);
});

test("Pass logs the tap, asks why, and saves the reply as the note", async () => {
  const { desk, ledger, calls, queue } = setup();
  await sendAlerts(desk, [ALERT]);
  queue.push(tap(100, "pass"));
  assert.deepEqual(await handleUpdates(desk), ["you passed on AAPL"]);
  const ask = calls.filter((c) => c.method === "sendMessage").at(-1);
  assert.match(ask?.params.get("text") ?? "", /few words why/);
  assert.match(ask?.params.get("reply_markup") ?? "", /force_reply/);
  assert.deepEqual(ledger.alertMessage(ME, 101), { alertId: ALERT.id, kind: "why" });

  queue.push(reply(101, "in a meeting"));
  assert.deepEqual(await handleUpdates(desk), ["why you passed on AAPL: in a meeting"]);
  assert.deepEqual(
    { action: ledger.userAction(ALERT.id)?.action, note: ledger.userAction(ALERT.id)?.note },
    { action: "pass", note: "in a meeting" },
  );
});

test("Kill switch turns the kill switch on", async () => {
  const { desk, ledger, queue } = setup();
  await sendAlerts(desk, [ALERT]);
  queue.push(tap(100, "kill"));
  const log = await handleUpdates(desk);
  assert.match(log[0] ?? "", /KILL SWITCH ON/);
  assert.equal(ledger.getState("kill_switch"), "on");
  // A kill is not an answer to the alert itself.
  assert.equal(ledger.userAction(ALERT.id), null);
});

test("/kill typed in your chat also turns it on", async () => {
  const { desk, ledger, queue } = setup();
  queue.push({
    update_id: updateId++,
    message: { message_id: 5, chat: { id: Number(ME), type: "private" }, text: "/kill" },
  });
  await handleUpdates(desk);
  assert.equal(ledger.getState("kill_switch"), "on");
});

test("taps and replies from any other chat change nothing", async () => {
  const { desk, ledger, queue } = setup();
  await sendAlerts(desk, [ALERT]);
  queue.push(tap(100, "kill", STRANGER), tap(100, "take", STRANGER));
  queue.push({
    update_id: updateId++,
    message: { message_id: 5, chat: { id: STRANGER, type: "private" }, text: "/kill" },
  });
  await handleUpdates(desk);
  assert.equal(ledger.getState("kill_switch"), null);
  assert.equal(ledger.userAction(ALERT.id), null);
});

test("taps on the test alert are answered but change nothing", async () => {
  const { desk, ledger, queue } = setup();
  await sendAlert(desk, TEST_ALERT_ID, "TEST");
  queue.push(tap(100, "kill"), tap(100, "take"), tap(100, "pass"));
  assert.deepEqual(await handleUpdates(desk), [
    "test tap: Kill switch",
    "test tap: Paper trade it",
    "test tap: Pass",
  ]);
  assert.equal(ledger.getState("kill_switch"), null);
  assert.equal(ledger.userAction(TEST_ALERT_ID), null);
});

test("each update is handled once, even across runs", async () => {
  const { desk, ledger, queue } = setup();
  await sendAlerts(desk, [ALERT]);
  queue.push(tap(100, "take"));
  await handleUpdates(desk);
  assert.deepEqual(await handleUpdates(desk), []);
  assert.equal(Number(ledger.db.prepare("SELECT COUNT(*) AS n FROM user_actions").get()?.n), 1);
});
