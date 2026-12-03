"""Replay fixed-width Bitcoin spreads at public Kalshi quote closes."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError

import numpy as np
import pandas as pd


OUT = Path(__file__).resolve().parent
BASE = OUT.parent / "Bitcoin hourly Kalshi spread" / "hourly_spread_replay.py"
SPEC = spec_from_file_location("prior_hourly_replay", BASE)
PRIOR = module_from_spec(SPEC)
SPEC.loader.exec_module(PRIOR)

ACTIVE_START = pd.Timestamp("2026-08-01T00:00:00Z")
QUIET_START = pd.Timestamp("2026-10-04T00:00:00Z")
HOLDOUT_START = pd.Timestamp("2026-11-01T00:00:00Z")
END = pd.Timestamp("2026-12-02T00:00:00Z")
QUIET_BP = 20
WIDTHS = {"25": (Decimal(".0025"), Decimal(".0045")),
          "50": (Decimal(".0050"), Decimal(".0080")),
          "75": (Decimal(".0075"), Decimal(".0105"))}
PRICE_STRESS = Decimal(".01")
MAX_PRICE = Decimal(".9999")
REQUEST_SPACING_SECONDS = .30
PACE_LOCK = Lock()
next_time = 0.0


def schedule():
    """Choose the observation set from Binance information before opening quotes."""
    tape = PRIOR.spot_tape(PRIOR.WORKSPACE).reindex(pd.date_range(
        ACTIVE_START - timedelta(hours=1), END - timedelta(minutes=15), freq="15min"))
    activity = ((tape.close / tape.open - 1).abs() * 10_000).shift(1).rolling(4).mean()
    rows = pd.DataFrame({"activity": activity, "anchor": tape.close.shift(1)})
    rows = rows.loc[(rows.index >= ACTIVE_START) & (rows.index.minute == 0)].dropna()
    active = rows[rows.activity.ge(PRIOR.ACTIVITY)]
    quiet = rows.loc[(rows.index >= QUIET_START) & rows.activity.le(QUIET_BP)]
    quiet_days = quiet.groupby(quiet.index.tz_convert("America/Chicago").date)
    picked = []
    for _, day in quiet_days:
        times = sorted(day.index, key=lambda t: sha256(f"hourly-quiet-v1:{t.isoformat()}".encode()).digest())
        picked.extend(times[:3])
    result = []
    for regime, frame in (("active", active), ("quiet", quiet.loc[picked])):
        for at, row in frame.iterrows():
            result.append({"start_utc": at.isoformat(), "anchor": float(row.anchor), "activity_bp": float(row.activity),
                           "regime": regime, "split": "holdout" if at >= HOLDOUT_START else "validation"})
    return sorted(result, key=lambda row: row["start_utc"]), {"available_hours": len(rows),
             "eligible_active": len(active), "eligible_quiet_before_sampling": len(quiet)}


def shared_pace_get(path, **fields):
    global next_time
    with PACE_LOCK:
        when = max(monotonic(), next_time)
        next_time = when + REQUEST_SPACING_SECONDS
    sleep(max(0, when - monotonic()))
    return ORIGINAL_GET(path, **fields)


ORIGINAL_GET = PRIOR.get


def book_quotes(open_ts, archived, contracts):
    if not contracts:
        return {}
    data = PRIOR.candles_for(contracts, open_ts, archived)
    return {ticker: PRIOR.observed_quote(data.get(ticker), open_ts + 60) for ticker in contracts}


def settlement_verified(market):
    outcome = market.get("result")
    value = market.get("settlement_value_dollars")
    return (market.get("status") in ("finalized", "settled") and outcome in ("yes", "no")
            and value is not None and Decimal(str(value)) == int(outcome == "yes"))


def eligible_markets(markets, start, close):
    viable = []
    for item in markets:
        if item.get("strike_type") not in ("greater", "greater_or_equal") or item.get("floor_strike") is None:
            continue
        if pd.Timestamp(item["close_time"]) != close or pd.Timestamp(item["open_time"]) > start:
            continue
        if item.get("created_time") and pd.Timestamp(item["created_time"]) > start:
            continue
        viable.append((Decimal(str(item["floor_strike"])), item))
    return viable


def strike_pair(viable, anchor, width, limit):
    lowers = [item for item in viable if anchor * (1 - limit) <= item[0] <= anchor * (1 - width)]
    uppers = [item for item in viable if anchor * (1 + width) <= item[0] <= anchor * (1 + limit)]
    if not lowers or not uppers:
        return None
    return max(lowers, key=lambda item: item[0]), min(uppers, key=lambda item: item[0])


def status_for(low, high):
    if any(market.get("fee_type_override") not in (None, "", "quadratic")
           or market.get("fee_multiplier_override") not in (None, 1) for market in (low, high)):
        return "fee_override"
    if not all(settlement_verified(market) for market in (low, high)):
        return "invalid_settlement"
    if low["result"] == "no" and high["result"] == "yes":
        return "inconsistent_settlement"
    return "ready"


def modeled_pair(price_a, price_b, payout, minimum_payout):
    debit = PRIOR.modeled_debit(price_a) + PRIOR.modeled_debit(price_b)
    stress = sum(PRIOR.modeled_debit(min(price + PRICE_STRESS, MAX_PRICE)) for price in (price_a, price_b))
    return {"entry_debit": float(debit), "fee": float(debit - price_a - price_b),
            "economic_debit": float(debit - minimum_payout), "payout": payout,
            "net": float(Decimal(payout) - debit), "net_stressed": float(Decimal(payout) - stress)}


def evaluate(quote_low, quote_high, low_mark, high_mark):
    if not quote_low or not quote_high:
        return {"status": "no_two_sided_quote"}
    bid_low, ask_low = quote_low
    bid_high, ask_high = quote_high
    outside = int(low_mark["result"] == "no") + int(high_mark["result"] == "yes")
    middle = int(low_mark["result"] == "yes") + int(high_mark["result"] == "no")
    return {"status": "scored", "lower_bid": float(bid_low), "lower_ask": float(ask_low),
            "upper_bid": float(bid_high), "upper_ask": float(ask_high), "outside_paid": outside,
            "middle_extra_paid": middle - 1, "tails": modeled_pair(1 - bid_low, ask_high, outside, 0),
            "middle": modeled_pair(ask_low, 1 - bid_high, middle, 1)}


def collect(row, cutoff, *, read_book=book_quotes, evaluate_pair=evaluate):
    start = pd.Timestamp(row["start_utc"])
    close = start + timedelta(hours=1)
    event = "KXBTCD-" + close.astimezone(PRIOR.EASTERN).strftime("%y%b%d%H").upper()
    sample = {**row, "event": event, "close_utc": close.isoformat(), "bands": {}}
    archived = close < cutoff
    markets = PRIOR.event_markets(event, archived)
    if not markets:
        archived = not archived
        markets = PRIOR.event_markets(event, archived)
    if not markets:
        return {**sample, "status": "no_event"}
    viable = eligible_markets(markets, start, close)
    if not viable:
        return {**sample, "status": "no_opening_ladder"}
    anchor = Decimal(str(row["anchor"]))
    bands, contracts = {}, set()
    for label, (width, limit) in WIDTHS.items():
        pair = strike_pair(viable, anchor, width, limit)
        if not pair:
            sample["bands"][label] = {"status": "no_strike_pair"}
            continue
        (strike_low, low), (strike_high, high) = pair
        status = status_for(low, high)
        if status != "ready":
            sample["bands"][label] = {"status": status}
            continue
        bands[label] = (strike_low, low, strike_high, high)
        contracts.update((low["ticker"], high["ticker"]))
    quotes = read_book(int(start.timestamp()), archived, sorted(contracts))
    for label, (strike_low, low, strike_high, high) in bands.items():
        data = evaluate_pair(quotes[low["ticker"]], quotes[high["ticker"]], low, high)
        sample["bands"][label] = {**data, "lower_strike": float(strike_low), "upper_strike": float(strike_high),
                                   "lower_ticker": low["ticker"], "upper_ticker": high["ticker"],
                                   "lower_result": low["result"], "upper_result": high["result"],
                                   "lower_bp": float((1 - strike_low / anchor) * 10_000),
                                   "upper_bp": float((strike_high / anchor - 1) * 10_000)}
    return {**sample, "status": "ladder_found", "strikes_at_open": len(viable), "archive": archived,
            "quote_utc": (start + timedelta(minutes=1)).isoformat()}


def fetch_all(rows, cached):
    path = OUT / "hourly_variants_quotes.jsonl"
    found = {row["start_utc"]: row for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())} if path.is_file() else {}
    pending = [row for row in rows if row["start_utc"] not in found or found[row["start_utc"]]["status"] == "network_error"]
    print(f"Hourly spreads selected {len(rows)} windows, {len(pending)} pending public quote lookups.", flush=True)
    if pending and cached:
        raise ValueError("Cached quote file is incomplete")
    if pending:
        PRIOR.get = shared_pace_get
        series = PRIOR.get("/series/KXBTCD")["series"]
        if series["fee_type"] != "quadratic" or series["fee_multiplier"] != 1:
            raise ValueError("Series fee model differs from the planned quadratic debit")
        cutoff = pd.Timestamp(PRIOR.get("/historical/cutoff")["market_settled_ts"])

        def fetch(row):
            try:
                return collect(row, cutoff)
            except (HTTPError, URLError, TimeoutError) as error:
                return {**row, "status": "network_error", "bands": {}, "error": str(error)}

        with path.open("a", encoding="utf-8") as stream, ThreadPoolExecutor(max_workers=3) as pool:
            for count, result in enumerate(pool.map(fetch, pending), 1):
                found[result["start_utc"]] = result
                stream.write(json.dumps(result, allow_nan=False) + "\n")
                stream.flush()
                if count % 25 == 0:
                    print(f"Hourly spread quote lookups completed {count}/{len(pending)}.", flush=True)
    return [found[row["start_utc"]] for row in rows]


def describe(rows, width, side):
    status = Counter(row["bands"].get(width, {}).get("status", row["status"]) for row in rows)
    selected = []
    for row in rows:
        result = row["bands"].get(width)
        if not result or result["status"] != "scored":
            continue
        trade = result[side]
        if trade["entry_debit"] >= (1 if side == "tails" else 2):
            status["scored"] -= 1
            status["cost_ge_maximum_payout"] += 1
            continue
        selected.append({**trade, "day": pd.Timestamp(row["start_utc"]).tz_convert("America/Chicago").date(),
                         "hit": result["outside_paid"] if side == "tails" else result["middle_extra_paid"],
                         "halfwidth_bp": (result["lower_bp"] + result["upper_bp"]) / 2})
    if not selected:
        return {"n": 0, "eligible": len(rows), "coverage": dict(status)}
    trades = pd.DataFrame(selected)
    grouped = trades.groupby("day").net_stressed.agg(["size", "sum"])
    days = len(grouped)
    without_best = None
    interval = None
    if days > 1:
        weights = np.random.default_rng(582).multinomial(days, np.full(days, 1 / days), size=12000)
        interval = np.quantile((weights @ grouped["sum"].to_numpy()) / (weights @ grouped["size"].to_numpy()), [.05, .95]).tolist()
        without_best = float(trades.loc[trades.day.ne(grouped["sum"].idxmax()), "net_stressed"].mean())
    return {"eligible": len(rows), "n": len(trades), "coverage": dict(status), "days": days,
            "hits": int(trades.hit.sum()), "hit_rate": float(trades.hit.mean()),
            "mean_entry_debit": float(trades.entry_debit.mean()), "mean_economic_debit": float(trades.economic_debit.mean()),
            "mean_fee": float(trades.fee.mean()), "mean_halfwidth_bp": float(trades.halfwidth_bp.mean()),
            "mean_net": float(trades.net.mean()), "mean_net_stressed": float(trades.net_stressed.mean()),
            "total_net_stressed": float(trades.net_stressed.sum()), "stressed_without_best_day": without_best,
            "stressed_day_bootstrap_90_ci": interval}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    schedule_rows, counts = schedule()
    rows = fetch_all(schedule_rows, args.cached)
    results = {"universe": counts, "active_start_utc": ACTIVE_START.isoformat(), "quiet_start_utc": QUIET_START.isoformat(),
               "holdout_start_utc": HOLDOUT_START.isoformat(), "end_utc_exclusive": END.isoformat(),
               "active_threshold_bp": PRIOR.ACTIVITY, "quiet_threshold_bp": QUIET_BP,
               "entry_offset_minutes": 1, "price_stress_dollars_per_leg": float(PRICE_STRESS),
               "selected": dict(Counter(row["regime"] for row in rows)), "strategies": {}}
    for regime, side in (("active", "tails"), ("quiet", "middle")):
        for width in WIDTHS:
            split = {name: describe([row for row in rows if row["regime"] == regime and row["split"] == name], width, side)
                     for name in ("validation", "holdout")}
            validation, holdout = split["validation"], split["holdout"]
            qualifies = all(result["n"] >= 20 and result.get("days", 0) >= 5 and result.get("mean_net_stressed", 0) > 0
                            for result in (validation, holdout)) and (holdout.get("stressed_without_best_day") or 0) > 0
            split["passes"] = qualifies
            results["strategies"][f"{regime}_{side}_{width}bp"] = split
    (OUT / "hourly_variants_results.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for label, rule in results["strategies"].items():
        print(label, {block: (value["n"], round(100 * value.get("mean_net", 0), 2),
                              round(100 * value.get("mean_net_stressed", 0), 2))
                      for block, value in rule.items() if block != "passes"}, "passes", rule["passes"])


if __name__ == "__main__":
    main()
