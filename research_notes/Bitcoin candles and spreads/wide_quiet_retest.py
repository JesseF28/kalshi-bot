"""Retest fixed ±100 and ±125 bp quiet-hour Kalshi middle pairs."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import json
from urllib.error import HTTPError, URLError

import pandas as pd

import hourly_spread_variants as base
import quiet_width_grid as initial


OUT = initial.OUT
WIDTHS = (100, 125)
CACHE = OUT / "wide_quiet_retest_quotes.jsonl"
RESULTS = OUT / "wide_quiet_retest_results.json"


def load_rows(path):
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as stream:
        return {row["start_utc"]: row for row in map(json.loads, stream)}


def hourly_activity():
    tape = base.PRIOR.spot_tape(base.PRIOR.WORKSPACE).reindex(pd.date_range(
        initial.START - timedelta(hours=1), initial.END - timedelta(minutes=15), freq="15min"))
    activity = (tape.close / tape.open - 1).abs().shift(1).rolling(4).mean() * 10_000
    hours = pd.DataFrame({"activity_bp": activity, "anchor": tape.close.shift(1)})
    return hours.loc[(hours.index >= initial.START) & (hours.index.minute == 0)].dropna()


def schedule():
    hours = hourly_activity()
    quiet = hours.loc[hours.activity_bp.le(initial.QUIET_BP)]
    old = pd.DatetimeIndex([pd.Timestamp(at) for at in load_rows(OUT / "quiet_width_grid_quotes.jsonl")])
    if old.empty:
        raise ValueError("The original width-sweep archive is required to exclude used windows.")
    unused = quiet.loc[~quiet.index.isin(old)]
    return [{"start_utc": at.isoformat(), "anchor": float(row.anchor), "activity_bp": float(row.activity_bp),
             "split": "october" if at < initial.SPLIT else "november_december"}
            for at, row in unused.iterrows()], len(quiet) - len(unused)


def quote_fields(data, timestamp):
    if not data:
        return None, None
    for bar in data["candlesticks"]:
        if bar["end_period_ts"] == timestamp:
            prices = []
            for side in ("bid", "ask"):
                field = bar.get(f"yes_{side}") or {}
                price = field.get("close_dollars", field.get("close"))
                prices.append(Decimal(price) if price is not None else None)
            return tuple(prices)
    return None, None


def book_quotes(open_ts, archived, contracts):
    if not contracts:
        return {}
    data = base.PRIOR.candles_for(contracts, open_ts, archived)
    return {ticker: quote_fields(data.get(ticker), open_ts + 60) for ticker in contracts}


def strict_quote(quote):
    bid, ask = quote
    return quote if bid is not None and ask is not None and 0 < bid <= ask < 1 else None


def crossed(quote):
    bid, ask = quote
    return bid is not None and ask is not None and bid > ask


def score_pair(low_quote, high_quote, low, high):
    strict = base.evaluate(strict_quote(low_quote), strict_quote(high_quote), low, high)
    high_bid, low_ask = high_quote[0], low_quote[1]
    if high_bid is None or low_ask is None or not (0 < high_bid < 1 and 0 < low_ask < 1):
        strict["buy_quote_status"] = "missing_buy_quote"
        return strict
    if crossed(low_quote) or crossed(high_quote):
        strict["buy_quote_status"] = "crossed_quote"
        return strict
    paid = int(low["result"] == "yes") + int(high["result"] == "no")
    market_prices = {f"{leg}_{name}": float(price) if price is not None else None
                     for leg, prices in (("lower", low_quote), ("upper", high_quote))
                     for name, price in zip(("bid", "ask"), prices)}
    return {**strict, **market_prices, "buy_quote_status": "scored", "middle_extra_paid": paid - 1,
            "buy_quote_middle": base.modeled_pair(low_ask, 1 - high_bid, paid, 1)}


def fetch_all(jobs, *, cached, cache=CACHE):
    found = load_rows(cache)
    pending = [row for row in jobs if found.get(row["start_utc"], {}).get("status", "network_error") == "network_error"]
    print(f"{len(jobs)} candidate hours, {len(pending)} quote lookups pending.", flush=True)
    if pending and cached:
        raise ValueError("The cached wide-spread tape is incomplete.")
    if pending:
        base.WIDTHS = {str(width): (Decimal(width) / 10000, Decimal(width + 30) / 10000) for width in WIDTHS}
        base.REQUEST_SPACING_SECONDS = .22
        base.PRIOR.get = base.shared_pace_get
        series = base.PRIOR.get("/series/KXBTCD")["series"]
        if (series["fee_type"], series["fee_multiplier"]) != ("quadratic", 1):
            raise ValueError("Unexpected series fee model.")
        cutoff = pd.Timestamp(base.PRIOR.get("/historical/cutoff")["market_settled_ts"])

        def fetch(row):
            try:
                return base.collect(row, cutoff, read_book=book_quotes, evaluate_pair=score_pair)
            except (HTTPError, URLError, TimeoutError) as error:
                return {**row, "status": "network_error", "bands": {}, "error": str(error)}

        with cache.open("a", encoding="utf-8") as stream, ThreadPoolExecutor(max_workers=5) as pool:
            for count, row in enumerate(pool.map(fetch, pending), 1):
                found[row["start_utc"]] = row
                stream.write(json.dumps(row, allow_nan=False) + "\n")
                if count % 50 == 0:
                    stream.flush()
                    print(f"Completed {count} of {len(pending)} lookups.", flush=True)
    rows = [found[job["start_utc"]] for job in jobs]
    if any(row["status"] == "network_error" for row in rows):
        raise ValueError("Some quote lookups failed. Run without --cached to resume them.")
    return rows


def with_buy_quotes(rows):
    return [{**row, "bands": {
        width: {**band, "status": band.get("buy_quote_status", band["status"]),
                "middle": band.get("buy_quote_middle")}
        for width, band in row["bands"].items()}} for row in rows]


def summarize(rows, side="middle"):
    periods = {"all": rows}
    periods.update({split: [row for row in rows if row["split"] == split]
                    for split in ("october", "november_december")})
    tables = {}
    for period, sample in periods.items():
        tables[period] = {}
        for width in WIDTHS:
            item = base.describe(sample, str(width), side)
            if item["n"]:
                item["misses"] = item["n"] - item["hits"]
                item["mean_stressed_break_even"] = item["hit_rate"] - item["mean_net_stressed"]
                item["stressed_net_if_one_more_miss"] = (item["mean_net_stressed"] - 1 / item["n"]
                                                        if item["hits"] else None)
            tables[period][str(width)] = item
    return tables


def priced_at_both_widths(row):
    for width in WIDTHS:
        band = row["bands"].get(str(width), {})
        if band.get("status") != "scored" or band["middle"]["entry_debit"] >= 2:
            return False
    return True


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--schedule-only", action="store_true")
    args = parser.parse_args()
    jobs, excluded = schedule()
    counts = dict(Counter(row["split"] for row in jobs))
    print(f"Hour counts {counts}. Excluded {excluded} width-sweep hours.", flush=True)
    if args.schedule_only:
        return
    rows = fetch_all(jobs, cached=args.cached)
    buy_rows = with_buy_quotes(rows)
    strict, buy_only = summarize(rows), summarize(buy_rows)
    result = {"start_utc": initial.START.isoformat(), "end_utc_exclusive": initial.END.isoformat(),
              "prior_width_sweep_hours_excluded": excluded, "quiet_cutoff_bp": initial.QUIET_BP,
              "entry_minute": 1, "windows": counts, "two_sided_quotes": strict,
              "buy_side_quotes_sensitivity": buy_only,
              "matched_two_sided_quotes": summarize([row for row in rows if priced_at_both_widths(row)]),
              "matched_buy_side_quotes": summarize([row for row in buy_rows if priced_at_both_widths(row)])}
    temporary = RESULTS.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(RESULTS)
    for label, stats in (("Two-sided", strict), ("Buy-side sensitivity", buy_only)):
        for period, widths in stats.items():
            for width, item in widths.items():
                print(label, period, width, item["n"],
                      [round(item.get(metric, 0) * 100, 2) for metric in ("mean_net", "mean_net_stressed")])


if __name__ == "__main__":
    main()
