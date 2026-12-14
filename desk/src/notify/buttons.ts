// The phone alert's buttons (blueprint.md step 2): Paper trade it, Pass and Kill switch. A tap is
// logged against its alert in the ledger; after a pass the bot asks why, and your reply becomes the
// note Coach reads. The kill switch stops all alerts until "resume" on the desk. Only taps and replies
// from TELEGRAM_CHAT_ID count. Nothing here can trade: "Paper trade it" only records your choice.
import type { Ledger } from "../core/db.ts";
import type { Alert } from "../core/types.ts";
import type { Buttons, Telegram, TgMessage, TgUpdate } from "./telegram.ts";

/** The alert ID the test alert's buttons point at. Taps on it are answered but change nothing. */
export const TEST_ALERT_ID = "test";

const ALERT_BUTTONS: Buttons = [
  ["Paper trade it", "take"],
  ["Pass", "pass"],
  ["Kill switch", "kill"],
];
const KILL: [string, string] = ["Kill switch", "kill"];
const KILLED: [string, string] = ["Kill switch is ON", "done"];

const OFFSET_KEY = "telegram_offset";

export interface ButtonDesk {
  ledger: Ledger;
  bot: Telegram;
  /** Your chat: the only one whose taps and replies count. */
  chatId: string;
}

const symbolOf = (alertId: string) => alertId.split(":")[2] ?? alertId;

/** Sends one alert with its buttons and remembers which message carries it. */
export async function sendAlert(desk: ButtonDesk, alertId: string, text: string): Promise<void> {
  const messageId = await desk.bot.send(desk.chatId, text, { buttons: ALERT_BUTTONS });
  desk.ledger.addAlertMessage(desk.chatId, messageId, alertId, "alert");
}

/** Sends the morning's alerts. A failed send is reported and never stops the rest. */
export async function sendAlerts(
  desk: ButtonDesk,
  alerts: Alert[],
): Promise<{ sent: number; errors: string[] }> {
  const errors: string[] = [];
  let sent = 0;
  for (const a of alerts) {
    try {
      await sendAlert(desk, a.id, a.text);
      sent++;
    } catch (error) {
      errors.push(`${symbolOf(a.id)}: ${(error as Error).message}`);
    }
  }
  return { sent, errors };
}

/**
 * Reads waiting taps and replies once, waiting up to `timeout` seconds for the first, and handles them.
 * Returns one line per thing that happened. The read position is saved after each update, so nothing
 * is handled twice.
 */
export async function handleUpdates(desk: ButtonDesk, timeout = 0): Promise<string[]> {
  const offset = Number(desk.ledger.getState(OFFSET_KEY) ?? 0);
  const updates = await desk.bot.updates(offset, timeout);
  const log: string[] = [];
  for (const u of updates) {
    try {
      const line = await handleUpdate(desk, u);
      if (line) log.push(line);
    } catch (error) {
      log.push(`telegram: ${(error as Error).message}`);
    }
    desk.ledger.setState(OFFSET_KEY, String(u.update_id + 1));
  }
  return log;
}

export async function handleUpdate(desk: ButtonDesk, u: TgUpdate): Promise<string | null> {
  if (u.callback_query) return handleTap(desk, u.callback_query);
  if (u.message) return handleMessage(desk, u.message);
  return null;
}

async function handleTap(
  desk: ButtonDesk,
  tap: NonNullable<TgUpdate["callback_query"]>,
): Promise<string | null> {
  const { ledger, bot, chatId } = desk;
  const message = tap.message;
  if (!message || String(message.chat.id) !== chatId) {
    await bot.answerTap(tap.id, "This desk only takes taps from its owner's chat.");
    return `ignored a tap from chat ${message?.chat.id ?? "unknown"}`;
  }
  const found = ledger.alertMessage(chatId, message.message_id);
  if (found?.kind !== "alert") {
    await bot.answerTap(tap.id, "That alert isn't in this desk's ledger.");
    return null;
  }
  const { alertId } = found;
  const symbol = symbolOf(alertId);
  const test = alertId === TEST_ALERT_ID;

  switch (tap.data) {
    case "take":
      if (test) {
        await bot.answerTap(tap.id, "Paper trade it works. On a real alert, this logs your paper trade.");
        return "test tap: Paper trade it";
      }
      ledger.addUserAction(alertId, "paper_trade");
      await bot.setButtons(chatId, message.message_id, [["✓ Paper traded", "done"], KILL]);
      await bot.answerTap(tap.id, `Logged: you paper traded ${symbol}. Nothing is ordered.`);
      return `you paper traded ${symbol}`;
    case "pass": {
      if (test) {
        await bot.answerTap(tap.id, "Pass works. On a real alert, this logs your pass and asks why.");
        return "test tap: Pass";
      }
      ledger.addUserAction(alertId, "pass");
      await bot.setButtons(chatId, message.message_id, [["✓ Passed", "done"], KILL]);
      await bot.answerTap(tap.id, `Logged: you passed on ${symbol}.`);
      const ask = await bot.send(
        chatId,
        `Passed on ${symbol}. Reply to this message with a few words why, like "in a meeting" or "already ran". Optional; Coach reads them.`,
        { askReply: "Why you passed" },
      );
      ledger.addAlertMessage(chatId, ask, alertId, "why");
      return `you passed on ${symbol}`;
    }
    case "kill":
      if (test) {
        await bot.answerTap(
          tap.id,
          "Kill switch works. On a real alert, this stops all alerts until you run resume.",
        );
        return "test tap: Kill switch";
      }
      ledger.setState("kill_switch", "on");
      ledger.addUserAction(alertId, "kill");
      await bot.setButtons(chatId, message.message_id, [KILLED]);
      await bot.answerTap(tap.id, "Kill switch ON. No more alerts.");
      await bot.send(
        chatId,
        'KILL SWITCH ON. The desk sends no alerts until you run "npm run desk -- resume" on the desk, after a look at what went wrong.',
      );
      return `KILL SWITCH ON from your phone (alert ${symbol})`;
    default:
      await bot.answerTap(tap.id, "");
      return null;
  }
}

async function handleMessage(desk: ButtonDesk, m: TgMessage): Promise<string | null> {
  const { ledger, bot, chatId } = desk;
  if (String(m.chat.id) !== chatId) return null;
  const text = (m.text ?? "").trim();
  if (/^\/kill(@\w+)?$/i.test(text)) {
    ledger.setState("kill_switch", "on");
    await bot.send(chatId, 'KILL SWITCH ON. No alerts until you run "npm run desk -- resume" on the desk.');
    return "KILL SWITCH ON from your phone (/kill)";
  }
  const replyTo = m.reply_to_message?.message_id;
  const found = replyTo === undefined ? null : ledger.alertMessage(chatId, replyTo);
  if (found?.kind === "why" && text) {
    const note = text.slice(0, 500);
    if (ledger.notePass(found.alertId, note)) {
      await bot.send(chatId, "Noted.");
      return `why you passed on ${symbolOf(found.alertId)}: ${note}`;
    }
  }
  return null;
}
