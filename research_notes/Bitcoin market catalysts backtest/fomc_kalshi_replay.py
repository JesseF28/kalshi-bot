"""Test the FOMC spot-fade hypothesis using historical Kalshi contracts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path
import sys

import pandas as pd


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Bitcoin 15 minute backtest"))
from kalshi_replay import CENT, CENTICENT, DOLLAR, KALSHI, SERIES, charge, get_json, statistics, unix


INPUT = HERE / "fomc_kalshi_inputs.json"
OUTPUT = HERE / "fomc_kalshi_results.json"


def signals():
    data = pd.read_csv(HERE / "macro_event_bars.csv")
    selected = data[
        data.event_type.eq("FOMC statement") & data.horizon.eq("release_15m") & data.year.ge(2025)
    ]
    observations = {}
    for row in selected.itertuples(index=False):
        if row.return_bp == 0:
            continue
        first_bar = pd.Timestamp(row.release_utc)
        window_open = first_bar + pd.Timedelta(minutes=15)
        window_close = window_open + pd.Timedelta(minutes=15)
        ending_et = window_close.tz_convert("America/New_York")
        event = f"{SERIES}-{ending_et.strftime('%y%b%d%H%M').upper()}"
        observations[event] = {
            "open_ts": int(window_open.timestamp()),
            "close_ts": int(window_close.timestamp()),
            "date": first_bar.date().isoformat(),
            "side": "no" if row.return_bp > 0 else "yes",
            "first_bar_bp": row.return_bp,
        }
    return observations


def fetch_markets(observations):
    candidates = ",".join(ticker for event in observations for ticker in (event, event + "-30"))
    markets = {}
    for root in ("/historical/markets", "/markets"):
        result = get_json(f"{KALSHI}{root}", tickers=candidates)
        for market in result["markets"]:
            markets[market["event_ticker"]] = (root, market)

    def fallback(event):
        for root in ("/historical/markets", "/markets"):
            result = get_json(f"{KALSHI}{root}", event_ticker=event)
            market = next(iter(result["markets"]), None)
            if market:
                return event, (root, market)
        return event, None

    with ThreadPoolExecutor(max_workers=3) as pool:
        for event, result in pool.map(fallback, sorted(set(observations) - set(markets))):
            if result:
                markets[event] = result
    return markets


def fetch_inputs(observations):
    markets = fetch_markets(observations)

    def quote(item):
        event, (root, market) = item
        ticker = market["ticker"]
        route = (
            f"{root}/{ticker}/candlesticks" if root == "/historical/markets"
            else f"/series/{SERIES}/markets/{ticker}/candlesticks"
        )
        opened = observations[event]["open_ts"]
        result = get_json(f"{KALSHI}{route}", start_ts=opened, end_ts=opened + 60, period_interval=1)
        return event, {"market": market, "quote": result, "route": route}

    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(pool.map(quote, sorted(markets.items())))


def run(observations, inputs):
    trades = []
    exceptions = {}
    scored = []
    for event, row in observations.items():
        record = inputs.get(event)
        if not record:
            exceptions[event] = "market unavailable from both endpoints"
            continue
        market = record["market"]
        if (unix(market["open_time"]) != row["open_ts"] or unix(market["close_time"]) != row["close_ts"]
                or market["status"] != "finalized" or market["result"] not in ("yes", "no")):
            exceptions[event] = "market time or binary settlement did not match"
            continue
        expected_value = DOLLAR if market["result"] == "yes" else Decimal(0)
        if Decimal(market["settlement_value_dollars"]) != expected_value:
            exceptions[event] = "settlement value did not match result"
            continue
        bar = next((bar for bar in record["quote"]["candlesticks"]
                    if bar["end_period_ts"] == row["open_ts"] + 60), None)
        if bar is None:
            exceptions[event] = "no one-minute quote bar"
            continue
        bid = bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close"))
        ask = bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close"))
        if bid is None or ask is None or not 0 < Decimal(bid) <= Decimal(ask) < DOLLAR:
            exceptions[event] = "missing or invalid two-sided quote"
            continue
        price = Decimal(ask) if row["side"] == "yes" else DOLLAR - Decimal(bid)
        win = row["side"] == market["result"]
        payout = Decimal(int(win))
        entry = {
            "date": row["date"], "win": win, "ask": price, "gross": payout - price,
            "net": payout - charge(price, CENTICENT), "net_cent": payout - charge(price, CENT),
        }
        trades.append(entry)
        scored.append({**row, "ticker": market["ticker"], "official_result": market["result"],
                       **{k: str(v) if isinstance(v, Decimal) else v for k, v in entry.items()}})
    remaining = sorted(trades, key=lambda entry: entry["net"])[:-1]
    return {
        "available": len(inputs), "scheduled_events": len(observations), "unscored": exceptions,
        "all_scored": statistics(trades), "drop_best_trade": statistics(remaining), "trades": scored,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    observations = signals()
    if args.cached:
        inputs = json.loads(INPUT.read_text(encoding="utf-8"))
    else:
        inputs = fetch_inputs(observations)
        INPUT.write_text(json.dumps(inputs, indent=2), encoding="utf-8")
    result = run(observations, inputs)
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "trades"}))


if __name__ == "__main__":
    main()
