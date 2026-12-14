import assert from "node:assert/strict";
import { test } from "node:test";
import { checkAlertRequest, GuardError } from "../src/core/guard.ts";
import {
  Telegram,
  TelegramError,
  telegramChatId,
  telegramToken,
  tellChatIds,
} from "../src/notify/telegram.ts";

const TOKEN = "123456:TEST-token";

function fakeBot(results: Record<string, unknown>, calls: URL[] = []) {
  return async (url: string): Promise<Response> => {
    const parsed = checkAlertRequest(url);
    calls.push(parsed);
    const method = parsed.pathname.split("/").at(-1) as string;
    if (!(method in results))
      return new Response(JSON.stringify({ ok: false, description: "Unauthorized" }), { status: 401 });
    return new Response(JSON.stringify({ ok: true, result: results[method] }));
  };
}

test("the alert guard allows only three GET bot calls on Telegram", () => {
  for (const m of ["getMe", "getUpdates", "sendMessage"])
    assert.equal(checkAlertRequest(`https://api.telegram.org/bot${TOKEN}/${m}`).host, "api.telegram.org");
  for (const url of [
    `https://api.telegram.org/bot${TOKEN}/deleteWebhook`,
    `https://api.telegram.org/bot${TOKEN}/sendDocument`,
    `http://api.telegram.org/bot${TOKEN}/sendMessage`,
    `https://example.com/bot${TOKEN}/sendMessage`,
    "https://api.tauric.ai/v1/x",
  ])
    assert.throws(() => checkAlertRequest(url), GuardError, url);
  assert.throws(
    () => checkAlertRequest(`https://api.telegram.org/bot${TOKEN}/sendMessage`, "POST"),
    GuardError,
  );
});

test("the token and chat ID are read from either case of the name", () => {
  assert.equal(telegramToken({ telegram_bot_token: ` ${TOKEN} ` }), TOKEN);
  assert.equal(telegramToken({ TELEGRAM_BOT_TOKEN: TOKEN }), TOKEN);
  assert.equal(telegramToken({ TELEGRAM_BOT_TOKEN: "" }), null);
  assert.equal(telegramChatId({ TELEGRAM_CHAT_ID: "42" }), "42");
});

test("recentChats lists each chat once, newest last", async () => {
  const bot = new Telegram(
    TOKEN,
    fakeBot({
      getUpdates: [
        { message: { chat: { id: 7, type: "private", first_name: "Pat", username: "pat" } } },
        { message: { chat: { id: -100, type: "group", title: "Desk" } } },
        { edited_message: { chat: { id: 7, type: "private", first_name: "Pat", username: "pat" } } },
        { callback_query: {} },
      ],
    }),
  );
  assert.deepEqual(await bot.recentChats(), [
    { id: -100, name: "Desk", type: "group" },
    { id: 7, name: "Pat (@pat)", type: "private" },
  ]);
});

test("send posts the text to the chat and errors never show the token", async () => {
  const calls: URL[] = [];
  const bot = new Telegram(TOKEN, fakeBot({ sendMessage: {}, getMe: { username: "desk_bot" } }, calls));
  await bot.send("42", "BUY AAPL");
  assert.equal(calls[0]?.searchParams.get("chat_id"), "42");
  assert.equal(calls[0]?.searchParams.get("text"), "BUY AAPL");
  assert.equal(await bot.botName(), "@desk_bot");

  const broken = new Telegram(TOKEN, fakeBot({}));
  await assert.rejects(
    broken.botName(),
    (e: Error) => e instanceof TelegramError && !e.message.includes(TOKEN),
  );
  const offline = new Telegram(TOKEN, async () => {
    throw new TypeError(`fetch failed for https://api.telegram.org/bot${TOKEN}/getMe`);
  });
  await assert.rejects(offline.send("42", "x"), (e: Error) => !e.message.includes(TOKEN));
});

test("tellChatIds sends each chat its own ID instead of printing it", async () => {
  const calls: URL[] = [];
  const bot = new Telegram(
    TOKEN,
    fakeBot(
      {
        getUpdates: [
          { message: { chat: { id: 7, type: "private", first_name: "Pat" } } },
          { message: { chat: { id: 7, type: "private", first_name: "Pat" } } },
        ],
        sendMessage: { message_id: 1 },
      },
      calls,
    ),
  );
  assert.equal(await tellChatIds(bot), 1);
  const sent = calls.filter((c) => c.pathname.endsWith("/sendMessage"));
  assert.equal(sent.length, 1);
  assert.equal(sent[0]?.searchParams.get("chat_id"), "7");
  assert.match(sent[0]?.searchParams.get("text") ?? "", /chat ID with this bot is 7/);
});
