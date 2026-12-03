"""Causal Binance candle patterns on public Kalshi 15-minute BTC quotes."""

from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd


HERE = Path(__file__).resolve().parent
INPUT = HERE.parent / "Kalshi 15 minute strategy search"
CONTRACTS = INPUT / "contract_quotes.jsonl"
MINUTES = INPUT / "binance_btcusdt_1m.csv.gz"
LAGS = (5, 9, 12)
PRICE_CAPS = (6000, 8000)
MIN_PRICE = 1000
STRESS = 100
MIN_TRADES = 20
MIN_DAYS = 5
START = pd.Timestamp("2026-10-04 00:00:00", tz="UTC")
VALIDATION = pd.Timestamp("2026-11-06 00:00:00", tz="UTC")
HOLDOUT = pd.Timestamp("2026-11-16 00:00:00", tz="UTC")
END = pd.Timestamp("2026-12-02 00:00:00", tz="UTC")
PATTERNS = ("Wick rejection", "Inside bar breakout", "Failed range sweep", "Minute engulfing", "Momentum control")
OHLC = ["open", "high", "low", "close"]


def fees(price):
    """Centi-cent Kalshi taker charge with multiplier one and one contract."""
    numerator = 7 * price * (10_000 - price)
    return (numerator + 999_999) // 1_000_000


def candle(bars):
    return bars[0, 0], max(bars[:, 1]), min(bars[:, 2]), bars[-1, 3]


def patterns(mother, previous, early):
    start, high, low, close = previous
    width = high - low
    last = early[-1, 3]
    midpoint = (high + low) / 2
    lower_wick = min(start, close) - low
    upper_wick = high - max(start, close)
    wick = 0
    if width / start >= .0008 and abs(close - start) <= .35 * width:
        if lower_wick >= .55 * width and upper_wick <= .25 * width and last > midpoint:
            wick = 1
        elif upper_wick >= .55 * width and lower_wick <= .25 * width and last < midpoint:
            wick = -1

    inside = 0
    if low >= mother[2] and high <= mother[1] and width <= .75 * (mother[1] - mother[2]):
        inside = 1 if last > high else -1 if last < low else 0

    sweep_low = min(early[:, 2]) <= low * (1 - .0002)
    sweep_high = max(early[:, 1]) >= high * (1 + .0002)
    sweep = 0
    if low < last < high and sweep_low != sweep_high:
        sweep = 1 if sweep_low else -1

    before, current = early[-2], early[-1]
    engulf = 0
    if abs(current[3] / current[0] - 1) >= .0002:
        if before[3] < before[0] and current[0] <= before[3] and current[3] >= before[0]:
            engulf = 1
        elif before[3] > before[0] and current[0] >= before[3] and current[3] <= before[0]:
            engulf = -1

    move = last / early[0, 0] - 1
    momentum = 1 if move >= .0005 else -1 if move <= -.0005 else 0
    return wick, inside, sweep, engulf, momentum


def candle_data():
    raw = pd.read_csv(MINUTES, usecols=["timestamp", *OHLC])
    raw["timestamp"] = pd.to_datetime(raw.timestamp, utc=True)
    raw = raw.set_index("timestamp").sort_index()
    if raw.index.has_duplicates or not raw.index.equals(raw.index.floor("min")):
        raise ValueError("Binance candle starts must be unique minutes")
    if (raw <= 0).any().any() or (raw.high < raw[["open", "close", "low"]].max(axis=1)).any() or (
        raw.low > raw[["open", "close", "high"]].min(axis=1)
    ).any():
        raise ValueError("Invalid Binance candle price or range")
    return raw.reindex(pd.date_range(raw.index.min(), raw.index.max(), tz="UTC", freq="min"))


def split_for(start):
    return "training" if start < VALIDATION else "validation" if start < HOLDOUT else "holdout"


def quote_units(value):
    value = Decimal(str(value)) * 10_000
    if value != value.to_integral_value():
        raise ValueError("Quote exceeds centicent precision")
    return int(value)


def prepare():
    tape = candle_data()
    quotes = [json.loads(line) for line in CONTRACTS.read_text(encoding="utf-8").splitlines()]
    if len({row["ticker"] for row in quotes}) != len(quotes):
        raise ValueError("Duplicate historical contracts")
    first = int(tape.index[0].timestamp())
    prices = tape[OHLC].to_numpy()
    compiled = []
    omissions = Counter()
    for market in quotes:
        opened = market["open_ts"]
        start = pd.Timestamp(opened, unit="s", tz="UTC")
        if not START <= start < END:
            continue
        if opened % 900 or market["close_ts"] - opened != 900 or market["target"] not in (0, 1):
            raise ValueError("Wrong result or duration for a Bitcoin 15-minute contract")
        position = (opened - first) // 60
        if position < 30 or not np.isfinite(prices[position-30:position]).all():
            omissions["gap in pre-open candles"] += len(LAGS)
            continue
        previous = candle(prices[position-15:position])
        mother = candle(prices[position-30:position-15])
        for lag in LAGS:
            asof = position + lag - 1
            early = prices[position:asof]
            if len(early) != lag - 1 or not np.isfinite(early).all():
                omissions["gap in early-window candles"] += 1
                continue
            quote = market["quotes"].get(str(lag))
            if not quote or any(value is None for value in quote):
                omissions["missing quote"] += 1
                continue
            bid, ask = map(quote_units, quote)
            if not 0 < bid <= ask < 10_000:
                omissions["invalid or one-sided quote"] += 1
                continue
            signs = patterns(mother, previous, early)
            feature_end = tape.index[asof]
            quote_at = start + pd.Timedelta(minutes=lag)
            if quote_at - feature_end != pd.Timedelta(minutes=1):
                raise ValueError("Expected a 60-second information buffer")
            compiled.append({"ticker": market["ticker"], "start": start, "target": market["target"],
                             "lag": lag, "yes": ask, "no": 10_000 - bid, "split": split_for(start),
                             "day": start.tz_convert("America/Chicago").date().isoformat(),
                             "feature_end": feature_end, "quote_at": quote_at,
                             **dict(zip(PATTERNS, signs, strict=True))})
    source = pd.DataFrame(compiled).sort_values(["start", "lag"]).reset_index(drop=True)
    return source, tape, {"settled_markets": len(quotes), "decision_rows": len(source),
                          "rows_by_split_and_lag": source.groupby(["split", "lag"]).size().rename("n").reset_index().to_dict("records"),
                          "omissions": dict(omissions)}


def score(rows, pattern, lag, cap):
    subset = rows.loc[rows.lag.eq(lag) & rows[pattern].ne(0)].copy()
    if subset.empty:
        return subset.assign(net=0, stressed=0, price=0, win=False, side="")
    yes = subset[pattern].eq(1)
    subset["price"] = np.where(yes, subset.yes, subset.no)
    subset["side"] = np.where(yes, "YES", "NO")
    subset["win"] = yes.to_numpy() == subset.target.eq(1).to_numpy()
    subset = subset[subset.price.between(MIN_PRICE, cap)].copy()
    price = subset.price.to_numpy()
    actual = price + STRESS
    payout = subset.win.to_numpy() * 10_000
    subset["net"] = payout - price - fees(price)
    subset["stressed"] = payout - actual - fees(actual)
    return subset


def summary(trades):
    n = len(trades)
    if not n:
        return {"n": 0, "days": 0}
    groups = trades.groupby("day").stressed.agg(["size", "sum"])
    day_count = len(groups)
    biggest = groups["sum"].idxmax()
    without = trades.loc[trades.day.ne(biggest), "stressed"]
    interval = None
    if day_count > 1:
        weights = np.random.default_rng(849).multinomial(day_count, np.full(day_count, 1 / day_count), size=12_000)
        mean = (weights @ groups["sum"].to_numpy()) / (weights @ groups["size"].to_numpy()) / 10_000
        interval = np.quantile(mean, [.025, .975]).tolist()
    return {"n": n, "days": day_count, "wins": int(trades.win.sum()), "mean_ask": float(trades.price.mean() / 10_000),
            "net_per_contract": float(trades.net.mean() / 10_000), "net_total": float(trades.net.sum() / 10_000),
            "stressed_per_contract": float(trades.stressed.mean() / 10_000),
            "stressed_total": float(trades.stressed.sum() / 10_000),
            "stressed_without_best_day": float(without.mean() / 10_000) if len(without) else None,
            "best_day_ct": biggest, "stressed_day_bootstrap_95": interval}


def enough(result):
    return result["n"] >= MIN_TRADES and result["days"] >= MIN_DAYS


def pick(only_validation):
    if not only_validation.split.eq("validation").all():
        raise ValueError("Selection accepts validation rows only")
    candidates = []
    for name in PATTERNS:
        available = []
        for lag in LAGS:
            for cap in PRICE_CAPS:
                result = summary(score(only_validation, name, lag, cap))
                if enough(result):
                    available.append({"name": name, "lag": lag, "cap_dollars": cap / 10_000, "validation": result})
        if available:
            candidates.append(max(available, key=lambda item: item["validation"]["stressed_total"]))
        else:
            candidates.append({"name": name, "reason": "Fewer than 20 validation trades on five dates for each candidate"})
    return candidates


def rules_hash():
    return sha256(Path(__file__).read_bytes()).hexdigest()


def fingerprint():
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in (MINUTES, CONTRACTS)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze", "evaluate"])
    arguments = parser.parse_args()
    rows, _, coverage = prepare()
    freeze_path = HERE / "candle_pattern_frozen.json"
    base = {"start_utc": START.isoformat(), "validation_start_utc": VALIDATION.isoformat(),
            "holdout_start_utc": HOLDOUT.isoformat(), "end_utc_exclusive": END.isoformat(),
            "rule_sha256": rules_hash(), "input_sha256": fingerprint(), "trials": len(PATTERNS) * len(LAGS) * len(PRICE_CAPS),
            "selection": "Largest validation total net after fees and a one-cent adverse price change, with a 20-trade and five-date minimum.",
            "activation_rule": "Pattern selected before holdout, validation and holdout positive under one-cent stress, each at least 20 trades across 5 dates, and stressed holdout positive without its best date."}
    if arguments.stage == "freeze":
        chosen = pick(rows.loc[rows.split.eq("validation")])
        result = {**base, "picked": chosen}
        freeze_path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(chosen, indent=2))
        return
    frozen = json.loads(freeze_path.read_text(encoding="utf-8"))
    if any(frozen[key] != value for key, value in base.items()):
        raise ValueError("Research inputs or strategy code changed after validation was frozen")
    checked, details = [], []
    for pick_result in frozen["picked"]:
        if "lag" not in pick_result:
            checked.append({**pick_result, "activation": False})
            continue
        name, lag = pick_result["name"], pick_result["lag"]
        cap = int(round(pick_result["cap_dollars"] * 10_000))
        all_trades = score(rows, name, lag, cap)
        held = all_trades[all_trades.split.eq("holdout")]
        result = summary(held)
        activate = (name != "Momentum control" and enough(result) and pick_result["validation"]["stressed_total"] > 0
                    and result["stressed_total"] > 0 and result["stressed_without_best_day"] > 0)
        training = summary(all_trades[all_trades.split.eq("training")])
        checked.append({**pick_result, "training": training, "holdout": result, "activation": bool(activate)})
        if not held.empty:
            fields = ["ticker", "start", "quote_at", "feature_end", "day", "side", "price", "win", "net", "stressed"]
            details.append(held[fields].assign(pattern=name, lag=lag, price_cap=cap))
    if details:
        pd.concat(details, ignore_index=True).to_csv(HERE / "candle_pattern_holdout_trades.csv", index=False)
    result = {**frozen, **coverage, "results": checked}
    (HERE / "candle_pattern_results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(checked, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
