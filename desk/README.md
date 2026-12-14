# The desk

Part 1 of [blueprint.md](../blueprint.md): a research desk that sends day trade alerts with an entry, a
stop and targets, keeps a paper journal of every idea, and grades itself. **It never trades.** You place
every real order yourself, in Webull.

Built so far: **step 0** (the foundation) and **step 1** (Rico v0, the morning scanner). Each later step
adds one agent; see [the build plan](#build-plan).

## Run it

Needs Node.js 22.13 or newer (it runs the TypeScript directly and uses Node's built-in SQLite) and a
Tauric API key for daily prices.

```bash
export TAURIC_API_KEY=...
npm run desk -- scan        # each morning, before the open
npm run desk -- journal     # the paper journal and scoreboard
npm run desk -- status      # the paper account and today's limits
npm run desk -- recipes     # the playbooks and their records
npm run desk -- backtest    # replay the recipes over 3 years
npm run desk -- kill        # kill switch: no alerts until "resume"
```

Behind an HTTPS proxy, Node needs `NODE_USE_ENV_PROXY=1`.

## What a morning scan does

1. **Grades** every logged idea whose session has finished: alerts, ideas the Risk Desk turned down,
   and challengers' shadow ideas.
2. **Rico** runs each recipe over the watch list's finished daily bars and proposes plans for the next
   session, strongest first.
3. The **Risk Desk** rules on each one: it sizes the trade and vetoes anything that breaks a limit.
4. Approved ideas from **champion** recipes become alerts. They print, and they are saved to
   `desk/data/alerts/<date>.md`. Challengers' ideas are logged in shadow and never alerted.

Every idea is logged in `desk/data/desk.db` whatever happens to it, so the film room can later grade
what the filters passed on. Running the scan twice for one session logs nothing twice.

```text
DAY TRADE (paper) from Rico
BUY AAPL between $359.91 and $360.73
STOP: sell everything if it trades at $351.68
TARGET: sell half at $378.83, the rest at $387.88
OUT BY: 1:45 PM MT no matter what
SIZE: 5 shares = $45.25 at risk (0.5% of $10,000)
CONFIDENCE: Unproven. 0 graded calls so far; backtest -0.07R a trade over 638 trades, 2023-11-30 to 2026-11-27
WHY: close 358.54 above its 20-day (349.04) and 50-day (343.27) averages, near its 20-day high 360.83; ATR 8.23
NOT YET CHECKED: Sam (entry timing), Ivan (case against), Hank (market mood), Dex (in play)
For the session after Fri, Nov 27. If it opens past $360.73, this alert has expired. Paper only: nothing is ordered.
```

**Confidence** comes only from the setup's forward record: alerts that were graded after they traded.
A setup earns a letter grade after 20 graded calls (A from +0.3R a trade, B from +0.1R, C above −0.1R,
D below). Until then it says _Unproven_. The backtest line is shown beside it, never instead of it.

**Not yet checked** names the blueprint's checks that do not exist yet. It shrinks as agents join.

## The Risk Desk

Plain code in `src/risk/riskDesk.ts`, with the limits from the blueprint in `config/desk.json`:

| Rule                                                         | Setting                                                    |
| ------------------------------------------------------------ | ---------------------------------------------------------- |
| Risk per trade, sized from the worst fill in the entry range | 0.5% of the paper account                                  |
| Most in one stock (no margin)                                | 25% of the account                                         |
| Alerts a day                                                 | 3, strongest first                                         |
| Stop for the day / the week                                  | 1.5% / 3% of the account: watch-only until the next period |
| Losing trades a day                                          | 2, then watch-only                                         |
| Drawdown halt                                                | 8% below the account's high: watch-only until `resume`     |
| Smallest stock                                               | $5 and 1,000,000 shares a day on average                   |
| Target 1                                                     | at least 2x the stop distance, and 2x the round-trip cost  |
| One entry per stock per day, no re-entry after a stop-out    | always                                                     |
| Kill switch                                                  | `npm run desk -- kill`                                     |

A veto cannot be outvoted. Note: the blueprint's example alert (62 shares of a $42 stock on $10,000)
is over its own 25% cap, so the Risk Desk sizes that trade at 59 shares.

## Grading

Alerts, the backtest and every later replay are graded by one function, `src/engine/grade.ts`, on
daily bars:

- The entry is a stop order at the near end of the range; a stock that opens past the far end has
  **expired** and is not traded.
- Half exits at target 1, the rest at target 2; what is left goes at the stop or at the close (which
  stands in for the out-by time; a daily bar cannot see 1:45 PM).
- A daily bar does not show whether the high or the low came first, so each idea is graded twice: the
  **worst case** (stop first) counts, and the **best case** is shown beside it.
- R is measured against the planned risk, from the far end of the entry range to the stop.
  Slippage is 0.05% a side.

## Recipes: built to grow into the firm

Each strategy is a JSON file in `recipes/`: an agent, a status and its **genes**. A recipe's id is its
name plus a hash of its genes, so changing any setting makes a new recipe, and every backtest is
written to the **trial ledger**. These are the pieces part 2 builds on: the bot league breeds recipes,
the trial ledger feeds the luck filter, and proposals and verdicts become the council's tickets and
votes.

| Recipe                     | Status                    | 3-year backtest (to 2026-11-27)                   |
| -------------------------- | ------------------------- | ------------------------------------------------- |
| `rico-breakout-long`       | champion                  | −0.07R a trade over 638 trades (best case −0.04R) |
| `rico-breakdown-short`     | champion                  | −0.07R over 177 trades (best case −0.02R)         |
| `rico-breakout-long-tight` | challenger (stop 0.5 ATR) | −0.29R over 638 trades (best case −0.03R)         |

**None of these has an edge.** They are placeholders that let the plumbing run while the lab looks for
something better. The champions use a 1 ATR stop because the tighter stop did worse in this backtest;
picking settings from the same history they are tested on is how backtests flatter, so treat it as a
starting point, not a finding. One more lesson from the run: with stops sized in daily ATRs, a 2R
target is more than two normal days' moves away, so day trades almost never reach it (1 in 638). Real
day-trade setups need intraday levels and minute bars, which is step 4.

## The paper-only guard

The desk cannot place an order:

- Every network request goes through `dataFetch` in `src/core/guard.ts`, which allows only `GET`
  requests to market data hosts (`api.tauric.ai`, `data.alpaca.markets`), or `alertFetch`, which
  allows only the bot calls phone alerts need on `api.telegram.org` (`getMe`, `getUpdates`,
  `sendMessage`, `answerCallbackQuery`, `editMessageReplyMarkup`). No broker
  trading host is on either list.
- `test/guard.test.ts` fails the build if any desk code calls `fetch` directly or mentions an order
  endpoint, Alpaca's trading API or Webull.

## Phone alerts (Telegram)

1. Make a bot with @BotFather and put its token in `.env` as `TELEGRAM_BOT_TOKEN`.
2. Open Telegram and send your bot any message, like "hi".
3. Run `npm run desk -- telegram chat-id` and copy the `TELEGRAM_CHAT_ID=` line it prints into `.env`.
4. Run `npm run desk -- telegram test` to get a test alert on your phone.

After that, `scan` sends each morning alert to Telegram as well as printing it, with three buttons. A
failed send is reported and never stops the scan.

| Button         | What it does                                                                                      |
| -------------- | ------------------------------------------------------------------------------------------------- |
| Paper trade it | Logs that you paper traded the alert. Nothing is ordered                                          |
| Pass           | Logs that you passed, then asks why; reply with a few words ("in a meeting") and Coach reads them |
| Kill switch    | Turns the kill switch on: no alerts until you run `npm run desk -- resume` on the desk            |

Typing `/kill` to the bot does the same as the Kill switch button. Only taps and replies from
`TELEGRAM_CHAT_ID` count; anyone else's are ignored. The alert's buttons change to show your choice,
and `journal` shows each alert's tap and your taps in all.

Keep `npm run desk -- telegram listen` running on the desk's server so taps are logged as you make
them. If it isn't running, the next `scan` picks up waiting taps first, so a kill switch tapped in the
meantime still stops that scan's alerts. Telegram keeps waiting taps for about a day.

### Running it on GitHub Actions

`.github/workflows/desk.yml` runs the desk without a server. Weekdays at 13:08 UTC (6:08 AM MT in
winter, 7:08 in summer) it runs `scan`, and hourly from 14:17 to 22:17 UTC it runs `telegram check`
to log your taps. The Actions tab's "Run workflow" button runs `telegram test`, `telegram check`,
`scan`, `status` or `telegram chat-id --send` by hand; the last has the bot send you your chat ID in
Telegram, so you can set up from a phone and the ID stays out of the public run log. It needs three repository secrets (Settings > Secrets and variables >
Actions): `TAURIC_API_KEY`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

The ledger carries over between runs in the Actions cache, separate from any ledger on your own
machine. GitHub drops a cache after 7 days without a run, so a week with no runs starts a new ledger;
the run says so with a warning. Don't run `telegram listen` elsewhere at the same time: whichever
reads a tap first logs it in its own ledger.

## Alpaca

The repository registers Alpaca's MCP server in `../.mcp.json` with only its stock data and news tools
(`ALPACA_TOOLSETS=stock-data,news`, 18 read-only tools), and `../.claude/settings.json` blocks its order
tools by name in case that setting is ever removed. It reads `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`
from the environment; use **paper** keys. The desk's own code starts reading Alpaca's minute bars in
step 4.

## Tests

```bash
npm run test:desk
```

## Build plan

| Step    | Agent or part                                                             | State |
| ------- | ------------------------------------------------------------------------- | ----- |
| 0       | Foundation: ledger, recipes, trial ledger, Risk Desk, paper-only guard    | done  |
| 1       | Rico v0: morning scan, blueprint-format alerts, paper journal             | done  |
| 2       | Phone alerts: Telegram bot with Paper trade it, Pass and Kill switch      | done  |
| 3       | Theo: walk-forward tests, random-entry baseline, sealed vault             |       |
| 4       | Alpaca minute bars, then Rico v1: opening range, VWAP reclaim, trend days |       |
| 5 to 11 | Dex, Hank, Sam, Ivan, Marcus, Coach, Zoe                                  |       |

This is research and education, not financial advice.
