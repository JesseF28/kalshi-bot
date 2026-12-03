"""Record and settle frozen test signals against fresh public Kalshi quotes."""

import argparse
from datetime import UTC, datetime, timedelta
from math import exp, log, sqrt
from pathlib import Path
from statistics import fmean
import json
import sys
from time import sleep, time
from urllib.error import URLError
from zoneinfo import ZoneInfo


ENTRY = 9 * 60
CENTRAL = ZoneInfo("America/Chicago")
RULES = (
    "Volatility-adjusted quote gap",
    "Taker pressure against price",
    "Ether divergence near the strike",
    "Quiet-to-active breakout",
)


def persist(path, content):
    temp = path.with_suffix(".tmp")
    temp.write_text(content, encoding="utf-8")
    temp.replace(path)


def closed_rows(fetch, symbol, cutoff, width):
    start = cutoff - width * 60
    rows = fetch(
        "https://data-api.binance.vision/api/v3/klines",
        interval="1m", symbol=symbol, limit=width, startTime=start * 1000, endTime=cutoff * 1000 - 1,
    )
    if [int(row[0]) for row in rows] != list(range(start * 1000, cutoff * 1000, 60_000)):
        raise ValueError(f"Incomplete {symbol} bars")
    return rows


def signal_sides(btc, ether, strike, midpoint):
    closes = [float(row[4]) for row in btc]
    minute_bp = [10000 * log(curr / prev) for prev, curr in zip(closes, closes[1:])]
    vol = sqrt(fmean(value ** 2 for value in minute_bp[-45:]))
    recent_vol = sqrt(fmean(value ** 2 for value in minute_bp[-4:]))
    distance = (closes[-1] / strike - 1) * 10000
    expected = max(vol * sqrt(6), 4.)
    standardized = min(max(distance / expected, -20), 20)
    fair = 1 / (1 + exp(-1.7 * standardized))
    gap = fair - midpoint
    btc4 = 10000 * log(closes[-1] / closes[-5])
    base = sum(float(row[5]) for row in btc[-4:])
    flow = (2 * sum(float(row[9]) for row in btc[-4:]) / base - 1) if base else 0.
    eth4 = 10000 * log(float(ether[-1][4]) / float(ether[0][4]))
    high = max(float(row[2]) for row in btc[-23:-8])
    low = min(float(row[3]) for row in btc[-23:-8])
    return {
        RULES[0]: side(gap) if abs(gap) >= .17 and abs(distance) <= 28 else None,
        RULES[1]: side(flow) if abs(flow) >= .19 and abs(btc4) >= 3 and flow * btc4 < 0 else None,
        RULES[2]: side(eth4) if abs(eth4) >= 9 and abs(distance) <= 16 and btc4 * eth4 < 0 else None,
        RULES[3]: side(btc4) if vol <= 9 and recent_vol >= 1.8 * vol and (
            btc4 > 0 and closes[-1] >= high * 1.0002 or btc4 < 0 and closes[-1] <= low * .9998) else None,
    }


def side(value):
    return "yes" if value > 0 else "no"


def capture(fetch, active_market, api, started):
    market, opened, closes = active_market()
    expected_open = started - started % 900
    if int(opened.timestamp()) != expected_open:
        raise ValueError("Unexpected active Kalshi contract")
    strike = float(market.get("floor_strike"))
    if strike <= 0:
        raise ValueError("Invalid strike")
    cutoff = expected_open + ENTRY - 60
    btc = closed_rows(fetch, "BTCUSDT", cutoff, 61)
    ether = closed_rows(fetch, "ETHUSDT", cutoff, 5)
    ticker = market["ticker"]
    book = fetch(f"{api}/markets/{ticker}/orderbook", depth=1)["orderbook_fp"]
    captured = datetime.now(UTC)
    if not opened + timedelta(seconds=ENTRY) <= captured < opened + timedelta(seconds=ENTRY + 50):
        raise ValueError("Live quote arrived outside the entry window")
    if not book["yes_dollars"] or not book["no_dollars"]:
        return ticker, {"captured": captured.isoformat(), "closes": closes.isoformat(), "trades": [],
                        "status": "one-sided quote"}
    yes_bid, yes_size = map(float, book["yes_dollars"][-1])
    no_bid, no_size = map(float, book["no_dollars"][-1])
    yes_ask = 1 - no_bid
    if not 0 < yes_bid <= yes_ask < 1:
        raise ValueError("Crossed or invalid quote")
    signals = signal_sides(btc, ether, strike, (yes_bid + yes_ask) / 2)
    trades = []
    for rule, chosen in signals.items():
        ask, depth = (yes_ask, no_size) if chosen == "yes" else (1 - yes_bid, yes_size)
        price = round(ask * 10000)
        if chosen and 1000 <= price <= 7000 and depth >= 1:
            trades.append({"rule": rule, "side": chosen, "ask_units": price, "displayed_size": depth})
    return ticker, {"captured": captured.isoformat(), "closes": closes.isoformat(),
                    "trades": trades, "status": "sampled"}


def profit_cents(won, price):
    fee = (7 * price * (10000 - price) + 999999) // 1000000
    return (10000 * int(won) - price - fee) / 100


def publish(state, data_path, report, final=False):
    persist(data_path, json.dumps(state, indent=2))
    captures = list(state.values())
    status = "Completed" if final else "Running"
    now = datetime.now(CENTRAL).strftime("%b %d at %I:%M:%S %p Central")
    lines = [
        "# Overnight live-quote shadow tests", "",
        f"**{status}** · {now} · {len(captures)} Kalshi windows sampled", "",
        "These four rules were specified before collecting tonight’s quotes. Each hypothetical entry uses a public Kalshi top-of-book ask and displayed depth at minute nine, completed Binance candles as of minute eight, and a one-contract taker fee.",
        "This screen uses its own research history. Orders are simulated in this report, and the Paper Book portfolio has its own ledger.", "",
        "| Fixed rule | Simulated entries | Settled | After fees | 2¢ worse fill |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for rule in RULES:
        entries = [(trade, sample.get("result")) for sample in captures for trade in sample["trades"]
                   if trade["rule"] == rule]
        settled = [(trade, result) for trade, result in entries if result]
        def average(extra):
            return f"{fmean(profit_cents(t['side'] == result, t['ask_units'] + extra) for t, result in settled):+.2f}¢" if settled else "—"
        lines.append(f"| {rule} | {len(entries)} | {len(settled)} | {average(0)} | {average(200)} |")
    lines += ["", "One overnight sample provides preliminary observations. Results need more independent dates.",
              "", "[Binance public market data](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)"]
    persist(report, "\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--until", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    if args.until.tzinfo is None:
        parser.error("Specify a timezone-aware cutoff")
    app = args.workspace / "kalshi-bot"
    sys.path.insert(0, str(app if app.is_dir() else args.workspace))
    from kalshi_signal import KALSHI_API, active_market, get_json, settlement

    cutoff = int(args.until.timestamp())
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "shadow-captures.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    next_settlement = 0
    publish(state, path, args.report)
    while (now := int(time())) < cutoff + 20 * 60:
        changed = False
        if now >= next_settlement:
            for ticker, sample in state.items():
                if sample["trades"] and not sample.get("result") and datetime.now(UTC) >= datetime.fromisoformat(sample["closes"]):
                    try:
                        outcome = settlement(ticker)
                        if outcome["status"] in ("finalized", "settled") and outcome["result"]:
                            sample["result"] = outcome["result"]
                            changed = True
                    except (OSError, URLError, KeyError, ValueError) as error:
                        print(f"Settlement retry for {ticker}: {error}", flush=True)
            next_settlement = int(time()) + 45
        window = now - now % 900
        observed = any(timestamp_open(sample["captured"]) == window for sample in state.values())
        if now < cutoff and ENTRY <= now % 900 < ENTRY + 35 and not observed:
            try:
                ticker, sample = capture(get_json, active_market, KALSHI_API, now)
                state.setdefault(ticker, sample)
                print(f"{ticker}: {len(sample['trades'])} shadow entries", flush=True)
                changed = True
            except (OSError, URLError, ValueError, KeyError, TypeError, IndexError) as error:
                print(f"Live quote retry: {error}", flush=True)
        if changed:
            publish(state, path, args.report)
        if now >= cutoff and not any(sample["trades"] and not sample.get("result") for sample in state.values()):
            break
        sleep(5)
    publish(state, path, args.report, final=True)


def timestamp_open(value):
    second = int(datetime.fromisoformat(value).timestamp())
    return second - second % 900


if __name__ == "__main__":
    main()
