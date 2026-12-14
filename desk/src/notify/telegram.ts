// Phone alerts through a Telegram bot (blueprint.md step 2). The bot token comes from
// TELEGRAM_BOT_TOKEN and your chat from TELEGRAM_CHAT_ID, both read from .env by `npm run desk`.
// Every call goes through alertFetch in core/guard.ts: GET only, and only the bot calls listed there.
// Nothing here can trade.
import { alertFetch } from "../core/guard.ts";

export class TelegramError extends Error {}

type Fetcher = (url: string) => Promise<Response>;

/** A row of tap buttons under a message: [label, data sent back when tapped]. */
export type Buttons = [label: string, data: string][];

export interface TgChat {
  id: number;
  type: string;
  first_name?: string;
  last_name?: string;
  username?: string;
  title?: string;
}

export interface TgMessage {
  message_id: number;
  chat: TgChat;
  from?: { id: number };
  text?: string;
  reply_to_message?: { message_id: number };
}

export interface TgUpdate {
  update_id: number;
  message?: TgMessage;
  edited_message?: TgMessage;
  my_chat_member?: { chat: TgChat };
  callback_query?: { id: string; from: { id: number }; message?: TgMessage; data?: string };
}

const keyboard = (buttons: Buttons) =>
  JSON.stringify({ inline_keyboard: [buttons.map(([text, callback_data]) => ({ text, callback_data }))] });

export interface Chat {
  id: number;
  name: string;
  type: string;
}

/** The bot token from the environment (either case of the name), or null. */
export function telegramToken(env: NodeJS.ProcessEnv = process.env): string | null {
  const token = (env.TELEGRAM_BOT_TOKEN ?? env.telegram_bot_token ?? "").trim();
  return token || null;
}

export function telegramChatId(env: NodeJS.ProcessEnv = process.env): string | null {
  const id = (env.TELEGRAM_CHAT_ID ?? env.telegram_chat_id ?? "").trim();
  return id || null;
}

export class Telegram {
  private readonly token: string;
  private readonly fetcher: Fetcher;

  constructor(token: string, fetcher: Fetcher = alertFetch) {
    this.token = token;
    this.fetcher = fetcher;
  }

  private async call<T>(method: string, params: Record<string, string> = {}): Promise<T> {
    const query = new URLSearchParams(params).toString();
    const url = `https://api.telegram.org/bot${this.token}/${method}${query ? `?${query}` : ""}`;
    let res: Response;
    try {
      res = await this.fetcher(url);
    } catch (error) {
      // Never echo the URL: it holds the token.
      throw new TelegramError(`could not reach Telegram (${(error as Error).name})`);
    }
    const body = (await res.json().catch(() => null)) as {
      ok?: boolean;
      result?: T;
      description?: string;
    } | null;
    if (!body?.ok) {
      const why = body?.description ?? `HTTP ${res.status}`;
      const hint = res.status === 401 ? " Check TELEGRAM_BOT_TOKEN against @BotFather." : "";
      throw new TelegramError(`Telegram ${method} failed: ${why}.${hint}`);
    }
    return body.result as T;
  }

  /** The bot's @username, which also proves the token works. */
  async botName(): Promise<string> {
    const me = await this.call<{ username?: string; first_name?: string }>("getMe");
    return me.username ? `@${me.username}` : (me.first_name ?? "your bot");
  }

  /** Everyone who has messaged the bot recently, newest last. Telegram keeps these about a day. */
  async recentChats(): Promise<Chat[]> {
    const updates = await this.call<TgUpdate[]>("getUpdates", { limit: "100" });
    const chats = new Map<number, Chat>();
    for (const u of updates) {
      const c =
        u.message?.chat ??
        u.edited_message?.chat ??
        u.my_chat_member?.chat ??
        u.callback_query?.message?.chat;
      if (!c) continue;
      const person = [c.first_name, c.last_name].filter(Boolean).join(" ");
      const name = c.title ?? (person || (c.username ? `@${c.username}` : String(c.id)));
      chats.delete(c.id);
      chats.set(c.id, {
        id: c.id,
        name: c.username && !c.title ? `${name} (@${c.username})` : name,
        type: c.type,
      });
    }
    return [...chats.values()];
  }

  /** Sends text, with tap buttons or a reply box if asked, and returns the new message's ID. */
  async send(
    chatId: string,
    text: string,
    options: { buttons?: Buttons; askReply?: string } = {},
  ): Promise<number> {
    const params: Record<string, string> = {
      chat_id: chatId,
      // Telegram caps a message at 4096 characters.
      text: text.length > 4096 ? `${text.slice(0, 4093)}...` : text,
      disable_web_page_preview: "true",
    };
    if (options.buttons) params.reply_markup = keyboard(options.buttons);
    else if (options.askReply !== undefined)
      params.reply_markup = JSON.stringify({ force_reply: true, input_field_placeholder: options.askReply });
    const sent = await this.call<{ message_id: number }>("sendMessage", params);
    return sent.message_id;
  }

  /** Taps and messages after `offset`, waiting up to `timeout` seconds for the first one. */
  updates(offset: number, timeout: number): Promise<TgUpdate[]> {
    return this.call<TgUpdate[]>("getUpdates", {
      offset: String(offset),
      timeout: String(timeout),
      allowed_updates: JSON.stringify(["message", "callback_query"]),
    });
  }

  /** Acknowledges a tap; Telegram shows `text` briefly on the phone. */
  async answerTap(tapId: string, text: string): Promise<void> {
    await this.call("answerCallbackQuery", { callback_query_id: tapId, text });
  }

  async setButtons(chatId: string, messageId: number, buttons: Buttons): Promise<void> {
    await this.call("editMessageReplyMarkup", {
      chat_id: chatId,
      message_id: String(messageId),
      reply_markup: keyboard(buttons),
    });
  }
}

/**
 * Sends each chat that messaged the bot its own chat ID, in Telegram. For setting up from a phone or
 * from CI, where printing the ID would put it in a log. Returns how many chats were sent one.
 */
export async function tellChatIds(bot: Telegram): Promise<number> {
  const chats = await bot.recentChats();
  for (const c of chats) {
    await bot.send(
      String(c.id),
      `Your chat ID with this bot is ${c.id}\nSave it as TELEGRAM_CHAT_ID: in .env, or as a GitHub repository secret.`,
    );
  }
  return chats.length;
}

export const TEST_ALERT = [
  "TEST ALERT from the trading desk",
  "If you can read this on your phone, alerts are connected.",
  "Real alerts arrive here after each morning scan, in the same format as the terminal.",
  "Paper only: nothing is ordered.",
].join("\n");
