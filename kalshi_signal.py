"""Show Moss's Bitcoin signal alongside the active Kalshi contract."""

import json
import re
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from core.decision import DecisionParams, compute_signals
from core.regime import classify_regime


KALSHI_API = "https://external-api.kalshi.com/trade-api/v2"
KRAKEN_OHLC = "https://api.kraken.com/0/public/OHLC"
SERIES = "KXBTC15M"
INTERVAL_MINUTES = 15
INTERVAL_SECONDS = INTERVAL_MINUTES * 60
SIGNALS = {-1: "DOWN", 0: "NEUTRAL", 1: "UP"}
OHLCV = ["open", "high", "low", "close", "volume"]
BTC_TICKER = re.compile(r"KXBTC15M-[0-9]{2}[A-Z]{3}[0-9]{6}-[0-9]{2}")


def get_json(url, **query):
    request = Request(
        f"{url}?{urlencode(query)}",
        headers={"Accept": "application/json", "Cache-Control": "no-cache"},
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def active_market():
    data = get_json(f"{KALSHI_API}/markets", series_ticker=SERIES, status="open")
    now = datetime.now(UTC)
    for market in data["markets"]:
        opens = datetime.fromisoformat(market["open_time"])
        closes = datetime.fromisoformat(market["close_time"])
        if market["status"] == "active" and opens <= now < closes:
            if closes - opens != timedelta(minutes=INTERVAL_MINUTES):
                raise ValueError("The active Kalshi contract has an unexpected duration")
            return market, opens, closes
    raise ValueError(f"Kalshi returned no active {SERIES} market for {now.isoformat()}")


def closed_candles(payload, window_open, minimum):
    if payload["error"]:
        raise ValueError(f"Kraken OHLC error: {', '.join(payload['error'])}")
    (rows,) = (value for key, value in payload["result"].items() if key != "last")
    cutoff = int(window_open.timestamp())
    # Kraken's final row is still forming. Later closed rows also fall outside this window's signal.
    eligible = [row for row in rows[:-1] if row[0] + INTERVAL_SECONDS <= cutoff]
    if not eligible or eligible[-1][0] != cutoff - INTERVAL_SECONDS:
        raise ValueError("Kraken is missing the candle that closed at the Kalshi window open")

    times = np.array([row[0] for row in eligible])
    gaps = np.flatnonzero(np.diff(times) != INTERVAL_SECONDS)
    if gaps.size:
        eligible = eligible[gaps[-1] + 1:]
    if len(eligible) < minimum:
        raise ValueError(f"Moss needs at least {minimum} consecutive closed candles")

    candles = pd.DataFrame(
        [[*row[1:5], row[6]] for row in eligible], columns=OHLCV, dtype=float
    )
    if not np.isfinite(candles.to_numpy()).all():
        raise ValueError("Kraken returned a non-finite price or volume")
    if (candles[OHLCV[:4]] <= 0).any().any() or (candles["volume"] < 0).any():
        raise ValueError("Kraken returned a non-positive price or negative volume")
    return candles


def top_of_book(book, *, include_liquidity=False):
    bids = {}
    for side in ("yes", "no"):
        levels = book[f"{side}_dollars"]
        bids[side] = Decimal(levels[-1][0]) if levels else None

    quotes = {}
    for side, opposite in (("yes", "no"), ("no", "yes")):
        bid, other_bid = bids[side], bids[opposite]
        quotes[f"{side}_bid_dollars"] = str(bid) if bid is not None else None
        # A bid on the opposite side supplies the ask at the complementary price.
        quotes[f"{side}_ask_dollars"] = str(1 - other_bid) if other_bid is not None else None
        if include_liquidity:
            levels = book[f"{opposite}_dollars"]
            quotes[f"{side}_ask_contracts"] = levels[-1][1] if levels else None
    return quotes


def snapshot(*, include_activity=False, include_liquidity=False, market_info=None):
    market, opens, closes = market_info if market_info is not None else active_market()
    params = DecisionParams()
    payload = get_json(KRAKEN_OHLC, pair="XBTUSD", interval=INTERVAL_MINUTES)
    candles = closed_candles(payload, opens, minimum=max(params.slow_ma_period, 50) + 1)
    regime = classify_regime(candles)
    signal = compute_signals(candles, params, regime).iloc[-1]

    ticker = market["ticker"]
    orderbook = get_json(f"{KALSHI_API}/markets/{ticker}/orderbook", depth=1)
    observed_at = datetime.now(UTC)
    if observed_at >= closes:
        raise ValueError("The Kalshi window closed while fetching the snapshot. Run again for the new window")

    result = {
        "market_ticker": ticker,
        "window_open_utc": opens.isoformat(),
        "window_close_utc": closes.isoformat(),
        "observed_at_utc": observed_at.isoformat(),
        "kalshi_target_usd": market.get("floor_strike"),
        "moss_bias": SIGNALS[signal],
        "moss_regime": regime.iloc[-1],
        "kraken_btc_usd_candle_close": float(candles["close"].iloc[-1]),
        **top_of_book(orderbook["orderbook_fp"], include_liquidity=include_liquidity),
    }
    if include_activity:
        last_four = candles.iloc[-4:]
        candle_moves = (last_four["close"] / last_four["open"] - 1) * 10_000
        result["kraken_prior_hour_abs_bp"] = float(candle_moves.abs().mean())
        result["kraken_prior_bar_bp"] = float(candle_moves.iloc[-1])
    return result


def settlement(ticker):
    if not BTC_TICKER.fullmatch(ticker):
        raise ValueError("Enter a Kalshi 15-minute Bitcoin contract ticker.")
    try:
        data = get_json(f"{KALSHI_API}/markets/{ticker}")
    except HTTPError as error:
        if error.code != 404:
            raise
        data = get_json(f"{KALSHI_API}/historical/markets/{ticker}")
    market = data["market"]
    outcome = market.get("result")
    return {"ticker": ticker, "status": market.get("status"),
            "result": outcome if outcome in ("yes", "no") else None}


def main():
    try:
        print(json.dumps(snapshot(), indent=2))
    except (URLError, TimeoutError, KeyError, IndexError, ValueError, InvalidOperation) as error:
        print(f"Could not produce a Kalshi snapshot: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
