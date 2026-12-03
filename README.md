# Moss signals for Kalshi Bitcoin

Run a read-only snapshot of the active Kalshi Bitcoin 15-minute market (`KXBTC15M`). The script shows the contract ticker, settlement target when available, top-of-book Yes/No quotes, and Moss's directional bias and market regime. It uses public market data and needs no API keys.

## Run

Use Python 3.11 or newer from this repository's root.

```sh
python -m pip install -r requirements.txt
python kalshi_signal.py
```

The script prints one JSON snapshot. Run it again to refresh the order book or pick up the next contract. Quotes are in dollars per contract. A `null` quote means the book has no volume on that side of the quote.

## Check authenticated order access

Create an API key in Kalshi under **Account & security → API Keys** and save the downloaded private key outside this checkout. Both Ed25519 and RSA keys work. A demo account uses its own API key. [Kalshi API key setup](https://docs.kalshi.com/getting_started/api_keys)

In PowerShell, enter your key ID and the path to the private key file when prompted.

```powershell
$env:KALSHI_API_KEY_ID = Read-Host "Kalshi API key ID"
$env:KALSHI_PRIVATE_KEY_PATH = Read-Host "Full path to the private key file"
python kalshi_connection.py --environment production
```

Use `--environment demo` for a demo key. The connection check sends a single authenticated read to the orders endpoint and reports whether Kalshi accepted it. [Kalshi Get Orders API](https://docs.kalshi.com/api-reference/orders/get-orders)

## Open the local research dashboard

From the repository root, install the requirements and run the local server.

```powershell
python -m pip install -r requirements.txt
python dashboard_server.py
```

Open [Bitcoin Research Desk](http://127.0.0.1:8765). The server binds to this computer and reads the bundled `reports` and `research_notes`. It uses the parent workspace when that workspace has its own `research_notes`. Use `--research-root` to select a specific workspace and `--port` to select another local port.

The dashboard includes the report library, hourly volatility charts, macro and geopolitical events, historical Kalshi replays, Strategy Lab, the strategy scorecard, and the paper journal. The live monitor and paper settlement checks use public read requests. **Verify read access** in Live Monitor checks your local Kalshi account configuration with the authenticated orders endpoint. Paper strategies and entries are saved in this browser’s storage. Export the journal for a copy of those records.

## Strategy scorecard and hourly replay

Open **Strategy scorecard** to compare the unfiltered spread, the rolling-volatility price filter, and the GARCH price filter. The forecast models use completed Binance candles and an empirical return distribution from before the quote replay. The price filters require a two-percentage-point cushion over break-even with one cent of slippage on each leg. The replay uses saved Kalshi quotes and official settlements. Each row shows the trade or skip decision, with an export containing the full audit. Quoted fills assume both legs can fill at the modeled prices.

From this repository, the same replay is available as JSON through `python -m dashboard.strategy_scorecard --run rolling-middle --width 15`. The width is measured in basis points. The command reads the quote archives under `research_notes`. Use `--research-root` to point to another copy of that archive.

The scorecard shows after-fee returns in both periods, a one-cent-per-leg sensitivity, day-block intervals, and results after excluding the best day. The separate confirmation subset for the frozen ±15 bp rolling filter uses different windows from the same later calendar period. The historical replays are separate from the Paper Book ledger.

The **Profitable historical replays** section in the Paper Book and Paper journal loads a saved snapshot of Kalshi rules with at least one profitable after-fee period. All reported periods and their source links are included. Run `python -m dashboard.historical_journal` to refresh the snapshot from the local research archive. The snapshot is saved as `.paper-book/historical-journal.json`.

## Paper Book plan

The Paper Book starts paused with **$10,000 in simulated cash**. The dashboard reads the book. A separate foreground Python worker runs the paper strategy on public data once explicitly started. The worker requires a finalized JSON strategy file and the app does not create a strategy file or start the process automatically. Strategy Lab’s browser journal remains a manual way to capture a paper quote.

Before starting, finalize the signal, entry minute, allowed clock hours, activity filter, maximum price, contracts per entry, and dollar limits for each entry and the total open book. The worker supports Moss, previous-candle momentum and reversal, and fixed-side controls. A scheduled event strategy needs a verified event calendar and an aligned signal feed before automated use.

The worker takes at most one decision per strategy per contract, caps simulated fills at displayed top-of-book size, debits the modeled fill and fee, and waits for official settlement. It records entries and skipped decisions in a local SQLite ledger at `.paper-book/ledger.sqlite3`. Open positions are shown at cost, with realized P&L recorded after settlement. [Kalshi order book](https://docs.kalshi.com/api-reference/market/get-market-orderbook) · [Fee schedule](https://kalshi.com/fee-schedule)

The bundled forward test runs both public-data rules in the same simulated portfolio. Failed range sweep checks at minute nine using the first eight completed Binance minutes and the preceding 15-minute range. It uses a 10–60¢ displayed ask band. Fed-day reversal checks at minute one of the contract that opens 15 minutes after a scheduled statement. Both rules target up to 250 contracts at the displayed ask, capped by the displayed depth. A spread wider than 2¢ or a missing bid caps the simulated order at 125 contracts. Each trade also has a $250 debit cap and shares a $500 open-exposure cap. Review the published Fed schedule before refreshing the configured release dates. [FOMC calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)

```powershell
python paper_book.py --strategy paper_strategies/failed-breakout.json --strategy paper_strategies/fed-day-reversal.json
```

An approved strategy file needs `name`, `signal`, `entry_minute`, `max_contracts`, `max_ask_dollars`, `max_entry_dollars`, and `max_open_exposure_dollars`. Optional settings include `hours_ct`, `min_activity_bp`, `slippage_cents`, and `taker_fee_multiplier`. The signal is one of `moss`, `momentum`, `reversal`, `always_yes`, or `always_no`. The command is `python paper_book.py --strategy <approved-file>`. Use an always-on host for continuous operation. The dashboard and worker can run independently, and the ledger persists across restarts.

## Overnight strategy research

The historical search builds candidate rules from quotes, completed candles, order flow, and market context. It selects finalists on earlier dates and evaluates those rules on a later slice after the search ends. A separate read-only live replay samples fresh quotes for four fixed rules. Each script writes a Markdown progress report that the dashboard can display under **Reports**.

```sh
python 'research_notes/Overnight strategy search/overnight_search.py' \
  --workspace . --output .paper-book/overnight-research \
  --report 'research_notes/Overnight strategy search/local-run.md' \
  --until '2026-12-03T07:00:00-06:00' --max-rules 4000
```

Set `--until` to the desired cutoff with a time-zone offset. The historical search can resume a saved checkpoint with a larger rule budget. Public outside-market inputs are fetched and cached on the first run. Use `--offline` for a smoke check with the available local data.

The [Ubuntu deployment files](deploy/ubuntu) contain the staging script and systemd units for the dashboard and paper worker. Place the staging script and units alongside the `kalshi-bot`, `reports`, and `research_notes` directories and a generated `historical-journal.json` in a transfer directory. The script prepares the services and starts the dashboard. See the Paper Book section for creating a portfolio or moving an existing ledger.

The research bundle includes saved quotes, derived results, and market data needed by the dashboard. Raw KacData archives are kept in `kacdata_pilot/` on the machine that downloaded them. API credentials and the live SQLite ledger are local under `.paper-book/` or outside the checkout.

## How the signal works

Moss uses its default signal weights, entry threshold, and v1 regime classifier on completed Kraken BTC/USD candles. The last candle in the calculation closes at the start of the active Kalshi window. `UP` and `DOWN` describe a directional bias in Bitcoin, and `NEUTRAL` means neither direction passed Moss's threshold.

Kalshi's contract settles using CF Benchmarks BRTI averages under the rules of the individual market. The Kraken candle close is the signal's input price, and the Kalshi target comes from the contract itself. [Kalshi crypto market rules](https://help.kalshi.com/en/articles/13823838-crypto-markets)

The signal, indicator, and regime modules in `core/` come from [Moss v1.0.28](https://github.com/moss-site/moss-trade-bot-skills/tree/7f986df2f971777d81fa09ce07d45b7d5cc97044/moss-trade-bot-factory/scripts/core). The upstream license is included in `MOSS-LICENSE`.
