# CLAUDE.md

TradingAgents (multi-agent LLM trading research) with a Vietnam-market layer on the `vn-market` branch:
VN30 rankings with a buying plan, daily morning and evening routines, a paper account, a risk guard, and
a SQLite warehouse. The user-facing guide is `HUONG_DAN.md` (Vietnamese); update it with every feature.

## Work in progress

The web UI is built in sub-projects with the superpowers workflow. Before continuing it, read `docs/superpowers/HANDOFF.md` (state, conventions, next sub-projects).

## Reading the code

Start from the generated code graph, not whole files:

- `docs/codegraph/MODULES.md`: each module's size, purpose, the internal modules it imports (lazy imports included), and the modules importing it.
- `docs/codegraph/SYMBOLS.md`: each class, method and function with `L<line>` and its arguments. Grep the name, then read only those lines.
- After changing code, run `.venv/bin/python scripts/codegraph.py`. `--check` says whether the graph is stale.

## Commands

```bash
.venv/bin/python -m pytest -q                  # the suite (integration tests are deselected by default)
uvx ruff check tradingagents cli tests         # lint (a few old warnings in screen.py, screen_backtest.py, test_screen.py, test_vnstock_source.py are upstream's)
.venv/bin/python scripts/codegraph.py          # regenerate the code graph
cd ui && npm install && npm run build && npx vitest run   # the web UI (React); its tests
.venv/bin/tradingagents --help                 # the CLI: up, down, status, ui, rank, rank-watch, morning, scan, evening, collect, telegram, paper, executions, db, research-ingest, housekeeping, backup
```

vnstock and vnstock_quant are installed from vnstocks.com's own index (`--extra-index-url https://vnstocks.com/api/packages`) and are not dependencies of the package. PDF research needs the `research` extra (`pdfplumber`: `pypdf` splits Vietnamese words around their diacritics).

## Architecture (Vietnam layer)

1. **Plan, slow (weeks):** `rank.py`. `tradingagents rank VN30 --portfolio tcbs` runs, in order:
   - the screen;
   - macro and sector briefs;
   - the **Market Strategist** (`MarketStance`: exposure now, tranches with `PriceRule`/`BreadthRule` triggers, a cut rule);
   - a card per listing, plus one per holding outside the basket;
   - the committee;
   - the **CIO** (`Pick`: weight, `action` buy/add/hold/trim, `buy_on` tranche, entry zone, stop).

   The ranking is written as JSON in `logs/rankings/`, markdown in `final_reports/VN30_*.md` and HTML in `logs/reports/`.
2. **Days, fast (they never re-plan):** `daily.py`.
   - `morning`: world markets (`global_markets.py`), the press's market views, a review of each holding, deep-analysis suggestions, the day's orders.
   - `evening`: the screen on closes, breadth, the plan's triggers, the account against the plan, the day's executions, re-rank signals.
   - Both write the journal (`logs/journal/<BASKET>/<day>.json`) and `DAILY-<BASKET>-*` reports.
   - `scan.py`, in the session: live quotes against the plan's and the holdings' levels, alerts and re-rank hints; it never changes the plan.
   - `telegram_bot.py`: the routines over a Telegram chat (`tradingagents telegram`): fixed commands for allowed users only, costly ones confirmed, no order endpoint, free text never reaches a model.
3. **Orders:**
   - `rank.watch`: the plan's triggers.
   - `rank.allocate`: a pick's share of capital, now and per tranche.
   - `rank.rebalance`: orders in round lots and odd lots against a book.
   - `guard.py`: deterministic risk limits on every order, real or paper.
4. **Measuring:**
   - `paper.py`: the paper account, filled on 1-minute bars; odd lots fill behind the main board.
   - `executions.py`: real TCBS fills captured into the journal; odd-lot calibration.
   - `warehouse.py`: a SQLite file derived from the JSON records (`tradingagents db`).
   - `collect.py`: one-minute bars and the whole market's trade tape in `data/market.db`, a record that cannot be rebuilt (a tape exists only on its day); paced and resumable.
   - `upkeep.py`: housekeeping and backup.
   - `services.py`: `up`, `down`, `status`: DocGraph and the bot apart from any terminal; `down` stops only what `up` started.
   - `ui/` (React) and `tradingagents/ui/` (FastAPI): `tradingagents ui`, read only on 127.0.0.1; `scanloop` runs `scan.run` every 2 minutes in the session (no review), `views` builds each screen from the records, `pnl` computes the account's profit and loss.
5. **Inputs:**
   - Vendors in `dataflows/vendors/`: `tcbs.py` (account, quotes, bars), `vnstock_source.py` (statements, bars, index bars), `vnstock_quant_engine.py` (indicators and ratios), `vnnews.py` (Vietnamese press RSS and market commentary).
   - `research.py`: broker PDFs, from the inbox or by link, read into notes; cards read their calls, thesis and risks, and what sector reports say of a listing.
   - `memory/docgraph.py`: DocGraph recall.

## Rules the layer keeps

- **LLMs plan; code executes.** Any number that becomes an order is computed by code (`allocate`, `rebalance`) and passes `guard.check`. A model never places an order, and its own figures are not trusted for sizing.
- **Checkable levels.** Ask the model for triggers, stops and zones as structured numbers, alongside their text.
- **Point in time.** A run dated D reads only what was known before D: statements by their filing deadlines, reports and notes by their dates, the index before the session.
- **A live bar is not a close.** Until 15:00 today's bar is a live price (`rank.closed_bars`, `session_open`, `session_closed`): triggers and stops count closes only, and a paper order placed in the session fills only from that minute.
- **Records vs derived.**
  - Journal, paper account, rankings and research notes are the records. Write them with `dataflows/files.write_json` (atomic), keep earlier runs, and stamp `schema_version`.
  - The warehouse is derived: it must be rebuildable from the records (`warehouse.rebuild`).
  - HTML pages and the cache are disposable.
- **Naming.**
  - Daily reports are `DAILY-*`, kept apart from the `VN30_*.md` that the strategist's recall reads.
  - Rankings sort by (as_of, file mtime).
- **Language.** Code, prompts, identifiers and docstrings are in English. CLI labels and reports for the user are in Vietnamese; `daily.vi()` translates the rebalance notes.
- **External calls degrade, they don't abort.** TCBS down, DocGraph down, a missing tier, a quota spent: the routine goes on, warns, and leaves the gap visible.

## Tests

- Unit tests use fakes passed as parameters (`price=`, `minutes=`, `index_bars=`, `llm=`, `rows=`, `fetch_news=`) and never reach the network.
- `tests/conftest.py` blocks sockets and sets `rank.hanoi_now` to a far-off evening (a test of the session sets its own clock). It also isolates `results_dir`, cache, memory log, final reports, research and warehouse in a temp home, and disables vnstock_quant.
- `tests/conftest.py` also points `tcbs.AUTH_FILE` at a temp file and unsets `TCBS_TOKEN`, so no test reads the user's TCBS sign-in.
- Configs built in tests pass their own paths. Code that falls back to a default path must fall back under `results_dir`, never `~/.tradingagents`.
- After a feature, run it once live on real data, read-only, or against a scratch `results_dir` when it would write records.

## External constraints (verified Nov 2026)

- **TCBS Open API:**
  - Tokens last 24 h from sign-in (read from a real token; the developer portal says 8 h), and each login needs a Smart OTP, so there is no unattended login.
  - Every sub-account answers `806003` around midnight (overnight processing).
  - `matching-details` keeps only the current day's trades: capture them during the session (`executions --capture`).
  - No research, no recommendations, no odd-lot board data.
  - The website's report list (`research.LISTING_URL`) answers scripts with Cloudflare's 403 and opens in a real browser; its PDFs download with a plain request. So `evening` skips the list unless given `--reports` (`research.scan_listing`, one try, shows the gap), and a "quét báo cáo" request goes through the user's Chrome and `research-ingest --url`; do not work around the challenge.
  - Market data: 250 bars a call, walked back with `to`; one-minute bars reach about 27 sessions. The tape (`his/paging`, 100 a page) is the current day's only, main board only, undated. The portal asks for under 10 requests a second.
- **vnstock Community tier:**
  - Works: 1-minute bars (past days too, prices in thousand VND), index bars, 8 quarters of statements.
  - Paid: `odd_lot()`, `events()`.
  - Removed in 5.0: `company().news()` and `reports()`.
- **vnstock_quant Community tier:** 10 indicators and 10 ratios, 30 computations a day shared.
- **HOSE:**
  - Lots of 100. Odd lots (1–99) trade on their own board in the continuous session only.
  - Price steps: 10 / 50 / 100 VND (under 10,000 / under 50,000 / above).
  - ±7% band, T+2 settlement.

## Git

- Commit only when asked. Split commits by topic, and check that each staged snapshot passes the suite on its own.
- Leave out unrelated local edits, such as the user's own changes under `tradingagents/llm_clients/`.
- End commit messages with the attribution line the session provides.
