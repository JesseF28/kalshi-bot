"""Choose a quiet-hour middle spread width on October and check fresh November windows."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pandas as pd

import hourly_spread_variants as base


OUT = Path(__file__).resolve().parent
START = pd.Timestamp("2026-10-04T00:00:00Z")
SPLIT = pd.Timestamp("2026-11-01T00:00:00Z")
END = pd.Timestamp("2026-12-02T00:00:00Z")
WIDTHS_BP = (10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 85, 100, 125)
QUIET_BP = 20
DAILY_SAMPLE = 5


def prior_replay_hours():
    files = [(OUT / "hourly_variants_quotes.jsonl", "start_utc"), (OUT / "range_parity_rows.jsonl", "start"),
             (OUT.parent / "Bitcoin hourly Kalshi spread" / "hourly_spread_rows.jsonl", "start_utc")]
    return {pd.Timestamp(row[key]) for path, key in files
            for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def schedule(*, confirmation=False):
    prices = base.PRIOR.spot_tape(base.PRIOR.WORKSPACE).reindex(pd.date_range(
        START - timedelta(hours=1), END - timedelta(minutes=15), freq="15min"))
    activity = (prices.close / prices.open - 1).abs().shift(1).rolling(4).mean() * 10_000
    hours = pd.DataFrame({"activity_bp": activity, "anchor": prices.close.shift(1)})
    quiet = hours.loc[(hours.index >= START) & (hours.index.minute == 0) & hours.activity_bp.le(QUIET_BP)].copy()
    prior = prior_replay_hours()
    if confirmation:
        prior.update(pd.Timestamp(row["start_utc"]) for row in schedule()[0])
    old = quiet.index.isin(prior) & (quiet.index >= SPLIT)
    excluded = int(old.sum())
    quiet = quiet.loc[~old]
    if confirmation:
        quiet = quiet.loc[quiet.index >= SPLIT]
        quiet["split"] = "confirmation"
    else:
        quiet["split"] = ["validation" if start < SPLIT else "fresh_holdout" for start in quiet.index]
    dates = quiet.index.tz_convert("America/Chicago").date
    result = []
    for _, day in quiet.groupby([quiet.split, dates]):
        chosen = sorted(day.index, key=lambda at: sha256(f"quiet-width-v1:{at.isoformat()}".encode()).digest())
        chosen = chosen[:10 if confirmation else DAILY_SAMPLE]
        for at, row in day.loc[chosen].iterrows():
            result.append({"start_utc": at.isoformat(), "anchor": float(row.anchor),
                           "activity_bp": float(row.activity_bp), "split": row.split})
    return sorted(result, key=lambda row: row["start_utc"]), excluded


def read_quotes(jobs, *, cached, confirmation=False):
    cache = OUT / ("quiet_width_confirmation_quotes.jsonl" if confirmation else "quiet_width_grid_quotes.jsonl")
    found = {item["start_utc"]: item for item in map(json.loads, cache.read_text(encoding="utf-8").splitlines())} if cache.exists() else {}
    pending = [row for row in jobs if row["start_utc"] not in found or found[row["start_utc"]]["status"] == "network_error"]
    print(f"{len(jobs)} preselected quiet windows, {len(pending)} quote lookups pending.", flush=True)
    if pending and cached:
        raise ValueError("Cached quote panel is incomplete")
    if pending:
        widths = (15,) if confirmation else WIDTHS_BP
        base.WIDTHS = {str(width): (Decimal(width) / 10000,
                       Decimal(width + (20 if width <= 25 else 30)) / 10000) for width in widths}
        base.PRIOR.get = base.shared_pace_get
        series = base.PRIOR.get("/series/KXBTCD")["series"]
        if (series["fee_type"], series["fee_multiplier"]) != ("quadratic", 1):
            raise ValueError("Unexpected Kalshi fee model")
        cutoff = pd.Timestamp(base.PRIOR.get("/historical/cutoff")["market_settled_ts"])

        def fetch(row):
            try:
                return base.collect(row, cutoff)
            except (HTTPError, URLError, TimeoutError) as error:
                return {**row, "status": "network_error", "bands": {}, "error": str(error)}

        with cache.open("a", encoding="utf-8") as stream, ThreadPoolExecutor(max_workers=4) as pool:
            for index, row in enumerate(pool.map(fetch, pending), 1):
                found[row["start_utc"]] = row
                stream.write(json.dumps(row, allow_nan=False) + "\n")
                if index % 30 == 0:
                    stream.flush()
                    print(f"Completed {index} of {len(pending)} lookups.", flush=True)
    return [found[row["start_utc"]] for row in jobs]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--confirmation", action="store_true", help="Collect separate later windows at ±15 bp")
    args = parser.parse_args()
    if args.confirmation:
        jobs, excluded = schedule(confirmation=True)
        if args.cached and not jobs:
            raise ValueError("The confirmation schedule is empty")
        rows = read_quotes(jobs, cached=args.cached, confirmation=True)
        if any(row["status"] == "network_error" for row in rows):
            raise ValueError("Some confirmation quote lookups failed. Rerun to resume them.")
        manifest = {"windows": len(rows), "earliest_utc": SPLIT.isoformat(),
                    "end_utc_exclusive": END.isoformat(), "excluded_hours": excluded}
        (OUT / "quiet_width_confirmation_manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {len(rows)} confirmation windows after excluding {excluded} used later hours.")
        return
    jobs, excluded = schedule()
    rows = read_quotes(jobs, cached=args.cached)
    early = [row for row in rows if row["split"] == "validation"]
    later = [row for row in rows if row["split"] == "fresh_holdout"]
    validation = {width: base.describe(early, str(width), "middle") for width in WIDTHS_BP}
    available = [width for width, value in validation.items() if value["n"] >= 60 and value.get("days", 0) >= 15]
    selected = max(available, key=lambda width: validation[width]["mean_net_stressed"]) if available else None
    holdout = {width: base.describe(later, str(width), "middle") for width in WIDTHS_BP}
    latest = holdout.get(selected, {})
    passed = bool(selected is not None and validation[selected]["mean_net_stressed"] > 0
                  and latest["n"] >= 60 and latest.get("days", 0) >= 15
                  and latest.get("mean_net_stressed", 0) > 0 and (latest.get("stressed_without_best_day") or 0) > 0)
    results = {"nominal_widths_bp": WIDTHS_BP, "quiet_cutoff_bp": QUIET_BP, "entry_offset_minutes": 1,
               "first_utc": START.isoformat(), "holdout_start_utc": SPLIT.isoformat(), "end_utc_exclusive": END.isoformat(),
               "prior_replay_hours_excluded_from_holdout": excluded,
               "selected_sample_counts": dict(Counter(row["split"] for row in rows)),
               "selected_width_bp": selected, "frozen_width_passed": passed,
               "validation": validation, "fresh_holdout_descriptive_sweep": holdout}
    (OUT / "quiet_width_grid_results.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Picked {selected} bp on October only; passes fresh sample: {passed}. Excluded {excluded} previously replayed hours.")
    for width in WIDTHS_BP:
        def brief(value):
            return [value["n"], round(value.get("mean_net", 0) * 100, 2), round(value.get("mean_net_stressed", 0) * 100, 2)]
        print(width, brief(validation[width]), brief(holdout[width]))


if __name__ == "__main__":
    main()
