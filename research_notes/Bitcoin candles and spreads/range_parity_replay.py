"""Replay one-ticket BTC ranges against exact same-expiry threshold packages."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
from pathlib import Path
import sys
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
app = WORK / "kalshi-bot"
sys.path.insert(0, str(app if app.is_dir() else WORK))
from dashboard.research_data import spot_tape

API = "https://external-api.kalshi.com/trade-api/v2"
EASTERN = ZoneInfo("America/New_York")
CHICAGO = ZoneInfo("America/Chicago")
START = pd.Timestamp("2026-10-04T00:00:00Z")
HOLDOUT = pd.Timestamp("2026-11-16T00:00:00Z")
END = pd.Timestamp("2026-12-02T00:00:00Z")
ACTIVITY = 40.09746801320947
QUIET = 5.42
STEP = Decimal(".01")
FEE = Decimal(".07")
LOCK = Lock()
NEXT_REQUEST = 0.0


def request(route, **query):
    global NEXT_REQUEST
    url = API + route + ("?" + urlencode(query) if query else "")
    for attempt in range(5):
        with LOCK:
            now = max(monotonic(), NEXT_REQUEST)
            NEXT_REQUEST = now + .24
        sleep(max(0, now - monotonic()))
        try:
            with urlopen(url, timeout=20) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code == 404:
                return None
            if error.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
            header = error.headers.get("Retry-After", "0")
            pause = int(header) if header.isdecimal() else 0
            with LOCK:
                NEXT_REQUEST = max(NEXT_REQUEST, monotonic() + max(pause, 1 + attempt * 2))
        except (URLError, TimeoutError):
            if attempt == 4:
                raise
            sleep(1 + attempt)


def number(value):
    if value is None or value == "":
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def candidates():
    candles = spot_tape(WORK).reindex(pd.date_range(START - timedelta(hours=1), END - timedelta(minutes=15), freq="15min"))
    activity = ((candles.close / candles.open - 1).abs() * 10_000).shift(1).rolling(4).mean()
    table = pd.DataFrame({"activity": activity, "anchor": candles.close.shift(1)})
    table = table[(table.index >= START) & (table.index.minute == 0)].dropna()
    table["regime"] = np.select([table.activity.ge(ACTIVITY), table.activity.le(QUIET)], ["active", "quiet"], default="other")
    active = table[table.regime.eq("active")]
    quiet = table[table.regime.eq("quiet")]
    quiet = quiet.groupby(quiet.index.normalize()).head(1)
    result = pd.concat([active, quiet]).sort_index()
    return [{"start": date.isoformat(), "anchor": float(row.anchor), "activity_bp": float(row.activity),
             "regime": row.regime, "split": "holdout" if date >= HOLDOUT else "validation"}
            for date, row in result.iterrows()]


def event_markets(event):
    cursor = ""
    results = []
    while True:
        response = request("/markets", event_ticker=event, limit=1000, **({"cursor": cursor} if cursor else {}))
        if response is None:
            return results
        results.extend(response["markets"])
        cursor = response.get("cursor") or ""
        if not cursor:
            return results


def listed_at(row, start, end):
    return (pd.Timestamp(row["close_time"]) == end and pd.Timestamp(row["open_time"]) <= start
            and (not row.get("created_time") or pd.Timestamp(row["created_time"]) <= start))


def settlement(row):
    status, result = row.get("status"), row.get("result")
    if status not in ("finalized", "settled") or result not in ("yes", "no"):
        return None
    recorded = number(row.get("settlement_value_dollars"))
    if recorded is not None and recorded != int(result == "yes"):
        return None
    return int(result == "yes")


def eligible_terms(row):
    rules = row.get("rules_primary", "").lower()
    return ("simple average" in rules and "sixty seconds" in rules and "brti" in rules
            and row.get("fee_multiplier_override") in (None, 1)
            and row.get("fee_type_override") in (None, "", "quadratic"))


def side_asks(candle):
    if not candle:
        return None, None
    yes_bid = candle.get("yes_bid", {})
    yes_ask = candle.get("yes_ask", {})
    bid = number(yes_bid.get("close_dollars", yes_bid.get("close")))
    ask = number(yes_ask.get("close_dollars", yes_ask.get("close")))
    if bid is not None and ask is not None and bid > ask:
        return None, None
    return (float(ask) if ask is not None and 0 < ask < 1 else None,
            float(1 - bid) if bid is not None and 0 < bid < 1 else None)


def quote_asks(tickers, start):
    cutoff = int(start.timestamp()) + 60
    payload = request("/markets/candlesticks", market_tickers=",".join(tickers),
                      start_ts=cutoff - 60, end_ts=cutoff, period_interval=1, include_latest_before_start="false")
    if payload is None:
        return {}
    return {market["market_ticker"]: side_asks(next((item for item in market["candlesticks"]
            if item["end_period_ts"] == cutoff), None)) for market in payload["markets"]}


def paired_thresholds(event, start, close, lo, hi):
    thresholds = {}
    for row in event_markets(event):
        if (row.get("strike_type") not in ("greater", "greater_or_equal") or not listed_at(row, start, close)
                or not eligible_terms(row) or settlement(row) is None):
            continue
        threshold = number(row.get("floor_strike"))
        if row["strike_type"] == "greater" and threshold == lo - STEP:
            thresholds.setdefault("lower_precision", row)
        if row["strike_type"] == "greater_or_equal" and threshold == lo:
            thresholds.setdefault("lower_exact", row)
        if row["strike_type"] == "greater" and threshold == hi:
            thresholds.setdefault("upper", row)
    return thresholds.get("lower_exact", thresholds.get("lower_precision")), thresholds.get("upper"), "lower_exact" in thresholds


def row_record(candidate):
    start = pd.Timestamp(candidate["start"])
    close = start + timedelta(hours=1)
    event = close.tz_convert(EASTERN).strftime("%y%b%d%H").upper()
    record = {**candidate, "close": close.isoformat(), "event": event}
    anchor = number(candidate["anchor"])
    containing = []
    for row in event_markets(f"KXBTC-{event}"):
        if row.get("strike_type") != "between" or not listed_at(row, start, close):
            continue
        lo, hi = number(row.get("floor_strike")), number(row.get("cap_strike"))
        if lo is not None and hi is not None and lo <= anchor <= hi:
            containing.append((row, lo, hi))
    if len(containing) != 1:
        return {**record, "status": "no_unique_containing_bin"}
    market, lo, hi = containing[0]
    outcome = settlement(market)
    if not eligible_terms(market) or outcome is None:
        return {**record, "status": "range_terms_or_result_missing"}
    expiry = number(market.get("expiration_value"))
    if expiry is not None and int(lo <= expiry <= hi) != outcome:
        return {**record, "status": "range_value_mismatch"}
    record.update(range_ticker=market["ticker"], lo=float(lo), hi=float(hi), inside=outcome,
                  expiry=str(expiry) if expiry is not None else None,
                  cent_grid=expiry is not None and expiry == expiry.quantize(STEP))
    lower, upper, exact = paired_thresholds(f"KXBTCD-{event}", start, close, lo, hi)
    tickers = [market["ticker"]]
    low_win = None
    high_win = None
    if lower and upper:
        low_expiry, high_expiry = (number(leg.get("expiration_value")) for leg in (lower, upper))
        if expiry is None or low_expiry != expiry or high_expiry != expiry:
            record["pair_status"] = "different_or_missing_expiration_value"
        else:
            low_win, high_win = 1 - settlement(lower), settlement(upper)
            record["pair_status"] = "matched" if low_win + high_win == 1 - outcome else "payoff_mismatch"
    else:
        record["pair_status"] = "missing_exact_thresholds"
    if record["pair_status"] == "matched":
        tickers.extend((lower["ticker"], upper["ticker"]))
        record.update(lower_ticker=lower["ticker"], upper_ticker=upper["ticker"],
                      requires_cent_grid=not exact, low_win=low_win, high_win=high_win)
    quotes = quote_asks(tickers, start)
    record["asks"] = {ticker: quotes.get(ticker, (None, None)) for ticker in tickers}
    record["status"] = "covered"
    return record


def fee_price(price):
    value = Decimal(str(price))
    return float((value + FEE * value * (1 - value)).quantize(Decimal(".0001"), rounding=ROUND_CEILING))


def contract_measure(record, name, requires_match=True):
    asks = record["asks"]
    inside = record["inside"]
    direct = asks[record["range_ticker"]]
    if name == "direct":
        cost = direct[1 if record["regime"] == "active" else 0]
        if cost is None:
            return None
        value = fee_price(cost)
        payout = 1 - inside if record["regime"] == "active" else inside
        return value, payout, 1, value
    if requires_match and record["pair_status"] != "matched":
        return None
    if not record["cent_grid"] and record["requires_cent_grid"]:
        return None
    lower = asks[record["lower_ticker"]]
    upper = asks[record["upper_ticker"]]
    if name == "tails" or name == "direct_plus_tails":
        legs = [lower[1], upper[0]]
        payout = record["low_win"] + record["high_win"]
        base = 0
        if name == "direct_plus_tails":
            legs.append(direct[0])
            payout += inside
    else:
        legs = [lower[0], upper[1]]
        payout = 2 - record["low_win"] - record["high_win"]
        base = 1
        if name == "direct_plus_inside":
            legs.append(direct[1])
            payout += 1 - inside
    if any(price is None for price in legs):
        return None
    funded = sum(fee_price(price) for price in legs)
    return funded - base, payout - base, len(legs), funded


def summary(observations):
    if not observations:
        return {"n": 0}
    p = pd.DataFrame(observations, columns=["cost", "payout", "legs", "funded", "day"])
    net = p.payout - p.cost
    stress = net - .01 * p.legs
    daily = stress.groupby(p.day).agg(["sum", "size"])
    count = len(daily)
    best = daily["sum"].idxmax()
    without = stress[p.day.ne(best)]
    ci = None
    if count > 1:
        w = np.random.default_rng(20261202).multinomial(count, np.full(count, 1 / count), size=10000)
        ci = np.quantile((w @ daily["sum"].to_numpy()) / (w @ daily["size"].to_numpy()), [.05, .95]).tolist()
    return {"n": len(p), "days": count, "avg_effective_debit": float(p.cost.mean()),
            "avg_cash_debit": float(p.funded.mean()), "avg_effective_payout": float(p.payout.mean()),
            "avg_net": float(net.mean()), "sum_net": float(net.sum()), "avg_net_plus_one_cent_per_leg": float(stress.mean()),
            "net_stress_wo_best_day": float(without.mean()) if len(without) else None,
            "profitable_quotes": int((net > 1e-9).sum()), "profitable_stressed_quotes": int((stress > 1e-9).sum()),
            "minimum_effective_debit": float(p.cost.min()), "90pct_day_block_ci_after_stress": ci}


def split_summary(rows):
    routes = {"direct": [], "threshold_pair": [], "cheaper_matched": [],
              "direct_matched": [], "parity_yes_and_tails": [], "parity_no_and_inside": []}
    widths = []
    for row in rows:
        if row["status"] != "covered":
            continue
        widths.append(row["hi"] - row["lo"] + .01)
        day = pd.Timestamp(row["start"]).tz_convert(CHICAGO).strftime("%Y-%m-%d")
        direct = contract_measure(row, "direct")
        pair = contract_measure(row, "tails" if row["regime"] == "active" else "inside")
        if direct:
            routes["direct"].append((*direct, day))
        if direct and pair:
            routes["direct_matched"].append((*direct, day))
            routes["threshold_pair"].append((*pair, day))
            routes["cheaper_matched"].append((*min((direct, pair), key=lambda result: result[0]), day))
        for key, name in (("parity_yes_and_tails", "direct_plus_tails"), ("parity_no_and_inside", "direct_plus_inside")):
            parity = contract_measure(row, name)
            if parity:
                routes[key].append((*parity, day))
    cheaper = Counter("direct" if a[0] < b[0] - 1e-9 else "two_leg" if b[0] < a[0] - 1e-9 else "equal"
                      for a, b in zip(routes["direct_matched"], routes["threshold_pair"]))
    return {"eligible": len(rows), "status": dict(Counter(row["status"] for row in rows)),
            "pair_status": dict(Counter(row.get("pair_status") for row in rows if row["status"] == "covered")),
            "median_bin_width_usd": float(np.median(widths)) if widths else None,
            "cheaper_on_exact_pairs": dict(cheaper), "routes": {name: summary(obs) for name, obs in routes.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    queue = candidates()
    output = HERE / "range_parity_rows.jsonl"
    old = {row["start"]: row for row in map(json.loads, output.read_text(encoding="utf-8").splitlines())} if output.is_file() else {}
    pending = [row for row in queue if row["start"] not in old or old[row["start"]]["status"] == "network_error" and not args.cached]
    if pending and args.cached:
        raise RuntimeError("Archived rows are incomplete")
    print(f"Range test: {len(queue)} planned hours, {len(pending)} pending. Regimes {dict(Counter(row['regime'] for row in queue))}", flush=True)
    if pending:
        for name in ("KXBTC", "KXBTCD"):
            fees = request(f"/series/{name}")["series"]
            if fees["fee_type"] != "quadratic" or fees["fee_multiplier"] != 1:
                raise ValueError(f"Unexpected series fee terms for {name}")

        def collect(row):
            try:
                return row_record(row)
            except (URLError, TimeoutError) as error:
                return {**row, "status": "network_error", "error": str(error)}

        with output.open("a", encoding="utf-8") as stream, ThreadPoolExecutor(max_workers=5) as pool:
            for i, row in enumerate(pool.map(collect, pending), 1):
                stream.write(json.dumps(row, allow_nan=False) + "\n")
                stream.flush()
                old[row["start"]] = row
                if i % 25 == 0:
                    print(f"Range test: {i}/{len(pending)} downloaded.", flush=True)
    rows = [old[row["start"]] for row in queue]
    coverage = Counter(row["status"] for row in rows)
    precision = Counter("cents" if row["cent_grid"] else "other_or_missing" for row in rows if row["status"] == "covered")
    data = {"start_utc": START.isoformat(), "holdout_utc": HOLDOUT.isoformat(), "end_utc_exclusive": END.isoformat(),
            "active_threshold_bp": ACTIVITY, "quiet_threshold_bp": QUIET, "quiet_limit": "first qualifying UTC hour per day",
            "minute_after_anchor": 1, "coverage": dict(coverage), "observed_range_expiration_precision": dict(precision)}
    for regime in ("active", "quiet"):
        data[regime] = {split: split_summary([row for row in rows if row["regime"] == regime and row["split"] == split])
                        for split in ("validation", "holdout")}
        data[regime]["total"] = split_summary([row for row in rows if row["regime"] == regime])
    (HERE / "range_parity_results.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": data["coverage"], "precision": data["observed_range_expiration_precision"],
                      "holds": {regime: data[regime]["holdout"] for regime in ("active", "quiet")}}, indent=2))


if __name__ == "__main__":
    main()
