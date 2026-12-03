"""Replay one-contract, hold-to-settlement rules against settled KXBTC15M."""

import argparse
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal, ROUND_CEILING
from itertools import groupby
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

NOTES = Path(__file__).resolve().parent
workspace = NOTES.parents[1]
app = workspace / "kalshi-bot"
sys.path.insert(0, str(app if app.is_dir() else workspace))
from core.decision import DecisionParams, compute_signals
from core.regime import classify_regime

KALSHI = "https://external-api.kalshi.com/trade-api/v2"
KRAKEN = "https://api.kraken.com/0/public/OHLC"
SERIES = "KXBTC15M"
START = "2026-11-26T00:00:00Z"
END = "2026-12-02T00:00:00Z"
LAGS = (1, 5)
RULES = ("Always Yes", "Always No", "Previous candle momentum", "Previous candle reversal", "Moss v1.0.28")
DOLLAR = Decimal("1")
CENT = Decimal("0.01")
CENTICENT = Decimal("0.0001")
OHLCV = ["open", "high", "low", "close", "volume"]


def unix(value):
    return int(datetime.fromisoformat(value).timestamp())


def get_json(url, **params):
    request = Request(
        url + ("?" + urlencode(params) if params else ""),
        headers={"Accept": "application/json", "Cache-Control": "no-cache"},
    )
    for attempt in range(4):
        try:
            with urlopen(request, timeout=15) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code not in (429, 502, 503, 504) or attempt == 3:
                detail = error.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"HTTP {error.code} {url}: {detail}") from error
            time.sleep(2 ** attempt)


def download_inputs():
    captured = datetime.now(UTC).isoformat()
    raw_candles = get_json(KRAKEN, pair="XBTUSD", interval=15)
    series = get_json(f"{KALSHI}/series/{SERIES}")["series"]
    if series["fee_type"] != "quadratic" or series["fee_multiplier"] != 1:
        raise ValueError(f"Unexpected fee settings: {series['fee_type']}, {series['fee_multiplier']}")
    market_data = get_json(
        f"{KALSHI}/markets", series_ticker=SERIES, min_close_ts=unix(START),
        max_close_ts=unix(END), limit=1000,
    )
    if market_data.get("cursor"):
        raise ValueError("The market list requires pagination")
    markets = [
        {key: market.get(key) for key in ("ticker", "open_time", "close_time", "status", "result",
                                         "settlement_value_dollars", "rules_primary")}
        for market in market_data["markets"]
        if unix(START) <= unix(market["open_time"]) < unix(END)
        and unix(market["close_time"]) <= unix(END)
    ]
    markets.sort(key=lambda market: market["open_time"])
    quotes = {}
    for _, batch in groupby(markets, key=lambda market: unix(market["open_time"]) // (6 * 3600)):
        opens = {market["ticker"]: unix(market["open_time"]) for market in batch}
        candle_data = get_json(
            f"{KALSHI}/markets/candlesticks", market_tickers=",".join(opens),
            start_ts=min(opens.values()) + 60, end_ts=max(opens.values()) + 60 * max(LAGS),
            period_interval=1, include_latest_before_start="false",
        )
        for market in candle_data["markets"]:
            ticker = market["market_ticker"]
            quotes[ticker] = {}
            for bar in market["candlesticks"]:
                offset = bar["end_period_ts"] - opens[ticker]
                if offset not in (60 * lag for lag in LAGS):
                    continue
                quotes[ticker][str(offset // 60)] = {
                    "end_period_ts": bar["end_period_ts"],
                    "yes_ask": bar.get("yes_ask", {}).get("close_dollars"),
                    "yes_bid": bar.get("yes_bid", {}).get("close_dollars"),
                    "volume_fp": bar.get("volume_fp"),
                }
    return {
        "captured_utc": captured,
        "series": {key: series[key] for key in ("ticker", "title", "fee_type", "fee_multiplier",
                                               "contract_terms_url")},
        "kraken": raw_candles,
        "markets": markets,
        "quotes": quotes,
    }


def charge(price, precision):
    base_debit = price + Decimal("0.07") * price * (DOLLAR - price)
    return base_debit.quantize(precision, rounding=ROUND_CEILING)


def statistics(rows):
    if not rows:
        return {"n": 0}
    days = sorted({row["date"] for row in rows})
    daily_net = {day: sum(row["net"] for row in rows if row["date"] == day) for day in days}
    n = len(rows)
    wins = sum(row["win"] for row in rows)

    def avg(key):
        return round(float(sum(row[key] for row in rows) / n), 8)

    return {
        "n": n, "wins": wins, "win_rate": round(wins / n, 8),
        "average_ask": avg("ask"), "gross_per_contract": avg("gross"),
        "net_per_contract": avg("net"), "net_rounding_to_cent_per_contract": avg("net_cent"),
        "net_total": round(float(sum(daily_net.values())), 8),
        "net_per_contract_with_additional_fill_cost_cents": {
            cents: round(avg("net") - cents / 100, 8) for cents in (-2, -1, 0, 1, 2)
        },
        "trade_count_by_utc_day": dict(Counter(row["date"] for row in rows)),
        "net_total_by_utc_day": {day: float(net) for day, net in daily_net.items()},
    }


def replay(data):
    raw_candles = data["kraken"]
    if raw_candles["error"]:
        raise ValueError(raw_candles["error"])
    (kraken_rows,) = (rows for key, rows in raw_candles["result"].items() if key != "last")
    committed = kraken_rows[:-1]
    if not np.all(np.diff([row[0] for row in committed]) == 900):
        raise ValueError("Kraken inputs are missing consecutive 15-minute candles")
    candles = pd.DataFrame([[*row[1:5], row[6]] for row in committed], columns=OHLCV, dtype=float)
    source_row = {row[0] + 900: index for index, row in enumerate(committed)}
    regime = classify_regime(candles)
    moss = compute_signals(candles, DecisionParams(), regime)
    momentum = np.sign(candles["close"] - candles["open"])
    markets = data["markets"]
    opens_seen = {unix(market["open_time"]) for market in markets}
    if len(opens_seen) != len(markets):
        raise ValueError("More than one contract has the same window open")

    # Verify the batch implementation agrees with rerunning on chronological prefixes.
    for market in (markets[0], markets[len(markets) // 2], markets[-1]):
        idx = source_row[unix(market["open_time"])]
        prefix = candles.iloc[:idx + 1]
        independent = compute_signals(prefix, DecisionParams(), classify_regime(prefix)).iloc[-1]
        if independent != moss.iloc[idx]:
            raise ValueError("Moss batch and causal prefix signal disagree")

    picks = {lag: {rule: [] for rule in RULES} for lag in LAGS}
    excluded = Counter()
    valid_quotes = Counter()
    outcomes = Counter()
    agreement = Counter()
    warmup = len(candles)
    for market in markets:
        opens = unix(market["open_time"])
        closes = unix(market["close_time"])
        result = market["result"]
        if (closes - opens != 900 or market["status"] != "finalized"
                or result not in ("yes", "no")
                or Decimal(market["settlement_value_dollars"]) != (DOLLAR if result == "yes" else 0)):
            excluded["market"] += 1
            continue
        row = source_row.get(opens)
        if row is None or row < 50:
            excluded["missing_prior_btc_or_warmup"] += 1
            continue
        warmup = min(warmup, row)
        outcomes[result] += 1
        same_bar = source_row.get(closes)
        if same_bar is not None:
            agreement["n"] += 1
            # The contract uses its official CF Benchmarks comparison rather than Kraken's price.
            agreement["matches"] += int((momentum.iloc[same_bar] >= 0) == (result == "yes"))
        directions = (1, -1, int(momentum.iloc[row]), -int(momentum.iloc[row]), int(moss.iloc[row]))
        date = datetime.fromtimestamp(opens, UTC).date().isoformat()
        for lag in LAGS:
            quote = data["quotes"].get(market["ticker"], {}).get(str(lag), {})
            yes_ask = quote.get("yes_ask")
            yes_bid = quote.get("yes_bid")
            if yes_ask is None or yes_bid is None:
                excluded[f"missing_quote_plus_{lag}"] += 1
                continue
            if quote["end_period_ts"] != opens + 60 * lag:
                raise ValueError("Quote timestamp does not match requested observation time")
            yes_ask, yes_bid = Decimal(yes_ask), Decimal(yes_bid)
            if not 0 < yes_bid <= yes_ask < DOLLAR:
                excluded[f"invalid_quote_plus_{lag}"] += 1
                continue
            valid_quotes[lag] += 1
            for rule, direction in zip(RULES, directions):
                if direction == 0:
                    continue
                ask = yes_ask if direction > 0 else DOLLAR - yes_bid
                win = (result == "yes") == (direction > 0)
                payout = Decimal(int(win))
                picks[lag][rule].append({
                    "date": date, "win": win, "ask": ask, "gross": payout - ask,
                    "net": payout - charge(ask, CENTICENT), "net_cent": payout - charge(ask, CENT),
                })
    return {
        "period": [START, END], "expected_15m_windows": (unix(END) - unix(START)) // 900,
        "missing_window_opens_utc": [
            datetime.fromtimestamp(opens, UTC).isoformat()
            for opens in range(unix(START), unix(END), 900) if opens not in opens_seen
        ],
        "market_count": len(markets), "eligible_official_settlements": dict(outcomes),
        "quote_counts": dict(valid_quotes), "excluded": dict(excluded),
        "completed_kraken_candles": len(committed),
        "first_kraken_bar_utc": datetime.fromtimestamp(committed[0][0], UTC).isoformat(),
        "last_kraken_bar_utc": datetime.fromtimestamp(committed[-1][0], UTC).isoformat(),
        "min_kraken_prior_warmup_bars_before_signal_bar": warmup,
        "same_window_direction_vs_settlement": dict(agreement),
        "rules": {lag: {rule: statistics(rows) for rule, rows in rules.items()}
                  for lag, rules in picks.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true", help="Replay saved public inputs offline")
    args = parser.parse_args()
    input_file = NOTES / "kalshi_replay_inputs.json"
    if args.cached:
        inputs = json.loads(input_file.read_text(encoding="utf-8"))
    else:
        inputs = download_inputs()
        input_file.write_text(json.dumps(inputs, separators=(",", ":")), encoding="utf-8")
    results = json.dumps(replay(inputs), indent=2, allow_nan=False)
    (NOTES / "kalshi_replay_results.json").write_text(results + "\n", encoding="utf-8")
    print(results)
