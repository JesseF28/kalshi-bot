"""Backtest the prespecified hourly Bitcoin tail pair on public Kalshi data."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path
import sys
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


OUT = Path(__file__).resolve().parent
WORKSPACE = OUT.parents[1]
app = WORKSPACE / "kalshi-bot"
sys.path.insert(0, str(app if app.is_dir() else WORKSPACE))
from dashboard.research_data import spot_tape


API = "https://external-api.kalshi.com/trade-api/v2"
START = pd.Timestamp("2025-12-02", tz="UTC")
END = pd.Timestamp("2026-12-02", tz="UTC")
LATE = pd.Timestamp("2026-08-01", tz="UTC")
ENTRY_SECONDS = 60
BAND = Decimal(".005")
MAX_DISTANCE = Decimal(".008")
ACTIVITY = 40.097468
EASTERN = ZoneInfo("America/New_York")
REQUEST_LOCK = Lock()
next_request = 0.0
FEE = Decimal(".07")
CENTICENT = Decimal(".0001")


def get(path, **params):
    global next_request
    target = API + path + ("?" + urlencode(params) if params else "")
    request = Request(target, headers={"Accept": "application/json", "User-Agent": "Kalshi hourly paper research"})
    for attempt in range(5):
        with REQUEST_LOCK:
            moment = max(monotonic(), next_request)
            next_request = moment + 1 / 12
        sleep(max(0, moment - monotonic()))
        try:
            with urlopen(request, timeout=15) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code == 404:
                return None
            if error.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
            pause = int(error.headers.get("Retry-After", 0)) if error.headers.get("Retry-After", "0").isdigit() else 0
            with REQUEST_LOCK:
                next_request = max(next_request, monotonic() + max(pause, 1 + attempt))
        except (URLError, TimeoutError):
            if attempt == 4:
                raise
            sleep(1 + attempt)


def candidate_hours():
    candles = spot_tape(WORKSPACE).reindex(pd.date_range(
        START - timedelta(hours=1), END - timedelta(minutes=15), freq="15min"))
    activity = ((candles.close / candles.open - 1).abs() * 10_000).shift(1).rolling(4).mean()
    hours = pd.DataFrame({"activity_bp": activity, "anchor": candles.close.shift(1)})
    hours = hours.loc[(hours.index >= START) & (hours.index.minute == 0)].dropna()
    hours["active"] = hours.activity_bp.ge(ACTIVITY)
    ct = hours.index.tz_convert("America/Chicago")
    hours["hour_ct"] = ct.hour
    hours["weekday_ct"] = ct.dayofweek
    hours["period"] = np.where(hours.index >= LATE, "later", "earlier")
    inactive = hours[~hours.active]
    groups = inactive.groupby(["hour_ct", "weekday_ct", "period"]).groups
    pairs = []
    needed = set()
    used = set()
    for t, row in hours[hours.active].iterrows():
        possible = groups.get((row.hour_ct, row.weekday_ct, row.period), [])
        eligible = [other for other in possible if other not in used and abs(other - t) <= timedelta(days=35)]
        control = min(eligible, key=lambda other: (abs(other - t), other)) if eligible else None
        needed.add(t)
        if control is not None:
            used.add(control)
            needed.add(control)
            pairs.append((t.isoformat(), control.isoformat()))
    candidate = []
    for t, row in hours.loc[sorted(needed)].iterrows():
        candidate.append({"start_utc": t.isoformat(), "activity_bp": float(row.activity_bp),
                          "anchor": float(row.anchor), "active": bool(row.active),
                          "hour_ct": int(row.hour_ct), "weekday_ct": int(row.weekday_ct), "period": row.period})
    return candidate, pairs, len(hours)


def event_markets(event, archived):
    route = "/historical/markets" if archived else "/markets"
    cursor = ""
    markets = []
    while True:
        response = get(route, event_ticker=event, limit=1000, **({"cursor": cursor} if cursor else {}))
        if response is None:
            return markets
        markets.extend(response["markets"])
        cursor = response.get("cursor")
        if not cursor:
            return markets


def candles_for(markets, start_ts, archived):
    fields = {"start_ts": start_ts, "end_ts": start_ts + ENTRY_SECONDS,
              "period_interval": 1, "include_latest_before_start": "false"}
    if archived:
        return {ticker: get(f"/historical/markets/{ticker}/candlesticks", **fields) for ticker in markets}
    batch = get("/markets/candlesticks", market_tickers=",".join(markets), **fields)
    return {row["market_ticker"]: row for row in batch["markets"]} if batch else {}


def observed_quote(data, timestamp):
    if not data:
        return None
    for candle in data["candlesticks"]:
        if candle["end_period_ts"] != timestamp:
            continue
        bid = candle.get("yes_bid", {})
        ask = candle.get("yes_ask", {})
        bid, ask = bid.get("close_dollars", bid.get("close")), ask.get("close_dollars", ask.get("close"))
        if bid is not None and ask is not None and 0 < Decimal(bid) <= Decimal(ask) < 1:
            return Decimal(bid), Decimal(ask)
    return None


def modeled_debit(price):
    return (price + FEE * price * (1 - price)).quantize(CENTICENT, rounding=ROUND_CEILING)


def fetch_candidate(candidate, cutoff):
    start = pd.Timestamp(candidate["start_utc"])
    target = start + timedelta(hours=1)
    event = "KXBTCD-" + target.astimezone(EASTERN).strftime("%y%b%d%H").upper()
    row = {**candidate, "event": event, "close_utc": target.isoformat()}
    archived = target < cutoff
    markets = event_markets(event, archived)
    if not markets:
        archived = not archived
        markets = event_markets(event, archived)
    if not markets:
        return {**row, "status": "no_event"}
    viable = []
    for market in markets:
        if market.get("strike_type") not in ("greater", "greater_or_equal") or market.get("floor_strike") is None:
            continue
        if pd.Timestamp(market["close_time"]) != target or pd.Timestamp(market["open_time"]) > start:
            continue
        if market.get("created_time") and pd.Timestamp(market["created_time"]) > start:
            continue
        viable.append((Decimal(str(market["floor_strike"])), market))

    anchor = Decimal(str(candidate["anchor"]))
    lowers = [item for item in viable if anchor * (1 - MAX_DISTANCE) <= item[0] <= anchor * (1 - BAND)]
    uppers = [item for item in viable if anchor * (1 + BAND) <= item[0] <= anchor * (1 + MAX_DISTANCE)]
    if not lowers or not uppers:
        return {**row, "status": "no_strike_pair", "strikes_at_open": len(viable)}
    lower, low_contract = max(lowers, key=lambda item: item[0])
    upper, high_contract = min(uppers, key=lambda item: item[0])
    row.update(lower=float(lower), upper=float(upper), lower_ticker=low_contract["ticker"], upper_ticker=high_contract["ticker"],
               low_distance=float(1 - lower / anchor), high_distance=float(upper / anchor - 1), archived=archived)
    if any(m.get("fee_type_override") not in (None, "", "quadratic") or m.get("fee_multiplier_override") not in (None, 1)
           for m in (low_contract, high_contract)):
        return {**row, "status": "fee_override"}
    outcomes = low_contract.get("result"), high_contract.get("result")
    if any(m.get("status") not in ("finalized", "settled") or outcome not in ("yes", "no")
           or Decimal(str(m.get("settlement_value_dollars") or "-1")) != int(outcome == "yes")
           for m, outcome in zip((low_contract, high_contract), outcomes)):
        return {**row, "status": "invalid_settlement"}
    low_win, high_win = outcomes[0] == "no", outcomes[1] == "yes"
    if low_win and high_win:
        return {**row, "status": "inconsistent_settlement"}
    row["outside"] = int(low_win or high_win)
    row["outcome"] = "lower" if low_win else "upper" if high_win else "middle"

    start_ts = int(start.timestamp())
    tickers = (low_contract["ticker"], high_contract["ticker"])
    quotes = candles_for(tickers, start_ts, archived)
    low_quote, high_quote = (observed_quote(quotes.get(ticker), start_ts + ENTRY_SECONDS) for ticker in tickers)
    if not low_quote or not high_quote:
        return {**row, "status": "no_two_sided_quote"}
    ask_lower, ask_upper = 1 - low_quote[0], high_quote[1]
    total_cost = modeled_debit(ask_lower) + modeled_debit(ask_upper)
    row.update(lower_ask=float(ask_lower), upper_ask=float(ask_upper), fee=float(total_cost - ask_lower - ask_upper),
               cost=float(total_cost), quote_utc=(start + timedelta(seconds=ENTRY_SECONDS)).isoformat())
    if total_cost >= 1:
        return {**row, "status": "cost_ge_payout"}
    return {**row, "status": "scored", "net": float(Decimal(row["outside"]) - total_cost)}


def bootstrap_interval(rows):
    times = pd.to_datetime([row["start_utc"] for row in rows], utc=True).tz_localize(None)
    metrics = pd.DataFrame({"week": times.to_period("W-SUN"), "net": [row["net"] for row in rows]})
    grouped = metrics.groupby("week").net.agg(["size", "sum"])
    weeks = len(grouped)
    if weeks < 2:
        return None
    weights = np.random.default_rng(601).multinomial(weeks, np.full(weeks, 1 / weeks), size=12000)
    samples = (weights @ grouped["sum"].to_numpy()) / (weights @ grouped["size"].to_numpy())
    return np.quantile(samples, [.025, .975]).tolist()


def summarize(rows):
    counts = Counter(str(row["status"]) for row in rows)
    scored = [row for row in rows if row["status"] == "scored"]
    if not scored:
        return {"eligible": len(rows), "scored": 0, "coverage": dict(counts)}
    wins, mean_cost, net = sum(row["outside"] for row in scored), np.mean([row["cost"] for row in scored]), np.mean([row["net"] for row in scored])
    daily = pd.Series([row["net"] for row in scored]).groupby(
        pd.to_datetime([row["start_utc"] for row in scored], utc=True).tz_convert("America/Chicago").date).sum()
    best_day = daily.idxmax()
    without = [row["net"] for row in scored if pd.Timestamp(row["start_utc"]).tz_convert("America/Chicago").date() != best_day]
    return {"eligible": len(rows), "scored": len(scored), "coverage": dict(counts), "wins": wins,
            "hit_rate": wins / len(scored), "mean_cost": float(mean_cost), "net_per_pair": float(net),
            "total_net": float(sum(row["net"] for row in scored)), "week_ci_95": bootstrap_interval(scored),
            "net_after_one_cent_extra_per_leg": float(net - .02), "net_after_two_cents_extra_per_leg": float(net - .04),
            "net_without_best_day": float(np.mean(without)) if without else None, "excluded_day_ct": str(best_day),
            "mean_low_distance": float(np.mean([row["low_distance"] for row in scored])),
            "mean_high_distance": float(np.mean([row["high_distance"] for row in scored]))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    candidates, matches, total_hours = candidate_hours()
    path = OUT / "hourly_spread_rows.jsonl"
    prior = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []
    data = {row["start_utc"]: row for row in prior}
    pending = [row for row in candidates if row["start_utc"] not in data or data[row["start_utc"]]["status"] == "network_error"]
    print(f"{total_hours} hourly spot windows, {sum(row['active'] for row in candidates)} active, {len(matches)} matched controls; {len(pending)} to fetch.", flush=True)
    if pending and args.cached:
        raise RuntimeError("The cached replay is incomplete; run without --cached.")
    if pending:
        cutoff = pd.Timestamp(get("/historical/cutoff")["market_settled_ts"])

        def collect(candidate):
            try:
                return fetch_candidate(candidate, cutoff)
            except (HTTPError, URLError, TimeoutError) as error:
                return {**candidate, "status": "network_error", "error": str(error)}

        with path.open("a", encoding="utf-8") as output, ThreadPoolExecutor(max_workers=10) as executor:
            for count, row in enumerate(executor.map(collect, pending), start=1):
                data[row["start_utc"]] = row
                output.write(json.dumps(row, allow_nan=False) + "\n")
                if count % 50 == 0:
                    output.flush()
                    print(f"Fetched {count} of {len(pending)} scheduled rows.", flush=True)

    active = [data[row["start_utc"]] for row in candidates if row["active"]]
    controls = [data[row["start_utc"]] for row in candidates if not row["active"]]
    compared = [(data[left], data[right]) for left, right in matches
                if data[left]["status"] == data[right]["status"] == "scored"]
    results = {"start_utc": START.isoformat(), "end_utc_exclusive": END.isoformat(),
               "later_start_utc": LATE.isoformat(), "entry_seconds": ENTRY_SECONDS, "band": float(BAND),
               "maximum_strike_distance": float(MAX_DISTANCE), "threshold_bp": ACTIVITY, "total_hours": total_hours,
               "active": summarize(active), "earlier_active": summarize([row for row in active if row["period"] == "earlier"]),
               "later_active": summarize([row for row in active if row["period"] == "later"]),
               "matched_control": summarize(controls), "fully_matched_active": summarize([x for x, _ in compared]),
               "fully_matched_control": summarize([x for _, x in compared])}
    (OUT / "hourly_spread_results.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
