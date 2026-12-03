"""Forward-only signal inputs for the two historical Bitcoin paper rules."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from kalshi_signal import KALSHI_API, get_json, top_of_book


BINANCE_KLINES = "https://data-api.binance.vision/api/v3/klines"
FED = "fed_reversal"
SWEEP = "failed_range_sweep"
FORWARD_SIGNALS = {FED, SWEEP}
MINUTE = timedelta(minutes=1)


def binance_minutes(start, end):
    start_ms, end_ms = (int(at.timestamp()) * 1000 for at in (start, end))
    length = (end_ms - start_ms) // 60_000
    rows = get_json(BINANCE_KLINES, symbol="BTCUSDT", interval="1m", startTime=start_ms,
                    endTime=end_ms - 1, limit=length)
    expected = range(start_ms, end_ms, 60_000)
    if len(rows) != length or any(row[0] != stamp or row[6] != stamp + 59_999
                                   for row, stamp in zip(rows, expected)):
        raise ValueError("Binance is missing completed consecutive candles for this paper signal.")
    candles = [tuple(map(Decimal, row[1:5])) for row in rows]
    if any(not all(price.is_finite() and price > 0 for price in candle)
           or not candle[2] <= min(candle[0], candle[3]) <= max(candle[0], candle[3]) <= candle[1]
           for candle in candles):
        raise ValueError("Binance returned invalid candle prices.")
    return candles


def failed_sweep_side(previous, early):
    high = max(row[1] for row in previous)
    low = min(row[2] for row in previous)
    last = early[-1][3]
    swept_low = min(row[2] for row in early) <= low * Decimal(".9998")
    swept_high = max(row[1] for row in early) >= high * Decimal("1.0002")
    if low < last < high and swept_low != swept_high:
        return "yes" if swept_low else "no"
    return None


def fed_window_opens(strategy):
    return [datetime.fromisoformat(at) + 15 * MINUTE for at in strategy["release_times"]]


def forward_side(strategy, opened):
    if strategy["signal"] == FED:
        if opened not in fed_window_opens(strategy):
            return None
        candles = binance_minutes(opened - 15 * MINUTE, opened)
        start, finish = candles[0][0], candles[-1][3]
        return "no" if finish > start else "yes" if finish < start else None
    if strategy["signal"] == SWEEP:
        cutoff = opened + (strategy["entry_minute"] - 1) * MINUTE
        candles = binance_minutes(opened - 30 * MINUTE, cutoff)
        return failed_sweep_side(candles[15:30], candles[30:])
    raise ValueError("Unknown forward paper signal.")


def forward_quote(market_info, side):
    market, opened, closes = market_info
    ticker = market["ticker"]
    book = get_json(f"{KALSHI_API}/markets/{ticker}/orderbook", depth=1)["orderbook_fp"] if side else None
    now = datetime.now(UTC)
    quote = {"market_ticker": ticker, "window_open_utc": opened.isoformat(), "window_close_utc": closes.isoformat(),
             "observed_at_utc": now.isoformat(), "forward_side": side}
    if book is not None:
        quote.update(top_of_book(book, include_liquidity=True))
    return quote
