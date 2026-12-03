"""Freeze execution comparisons, then collect only the required KacData files."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import gzip
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
from threading import Event
from time import sleep
from urllib.error import HTTPError, URLError
import sys

from kacdata_pilot import CONTRACTS, HOST, ROOT, download, local_key

workspace = ROOT.parents[1]
app = workspace / "kalshi-bot"
sys.path.insert(0, str(app if app.is_dir() else workspace))
from forward_signals import failed_sweep_side


PLAN = ROOT / "kacdata_execution_plan.json"
CONFIRMATION_PLAN = ROOT / "kacdata_execution_confirmation_plan.json"
ARCHIVE = ROOT / "kacdata_pilot"
PRICE_TAPE = CONTRACTS.with_name("binance_btcusdt_1m.csv.gz")
SAMPLING = 36
PERIODS = (("earlier", "2026-10-08", "2026-10-25"), ("later", "2026-10-31", "2026-11-13"))
CONFIRMATION_PERIODS = (("reserved_oct_04_07", "2026-10-04", "2026-10-08"),
                        ("reserved_oct_25_30", "2026-10-25", "2026-10-31"))


def spot_minutes():
    with gzip.open(PRICE_TAPE, mode="rt", encoding="utf-8") as stream:
        candles = {int(datetime.fromisoformat(row["timestamp"]).timestamp()):
                   tuple(Decimal(row[part]) for part in ("open", "high", "low", "close"))
                   for row in csv.DictReader(stream)}
    return candles


def quote(row, minute):
    pair = row["quotes"].get(str(minute))
    if not pair or not all(pair):
        return None
    bid, ask = map(Decimal, pair)
    return (bid, ask) if 0 < bid <= ask < 1 else None


def candidate_signals(row, spot):
    opened = row["open_ts"]
    five = quote(row, 5)
    if five:
        bid, ask = five
        if bid + ask != 1:
            favorite = "yes" if bid + ask > 1 else "no"
            cost = ask if favorite == "yes" else 1 - bid
            if Decimal(".70") <= cost < Decimal(".90"):
                yield "favorite", 5, favorite
    try:
        previous = [spot[opened + 60 * minute] for minute in range(-30, 0)]
        early = [spot[opened + 60 * minute] for minute in range(8)]
    except KeyError:
        return
    sweep = failed_sweep_side(previous[15:], early)
    nine = quote(row, 9)
    if sweep and nine:
        cost = nine[1] if sweep == "yes" else 1 - nine[0]
        if Decimal(".10") <= cost <= Decimal(".60"):
            yield "failed_breakout", 9, sweep


def freeze_plan(periods=PERIODS, strategies=("favorite", "failed_breakout")):
    tape = spot_minutes()
    groups = defaultdict(lambda: defaultdict(list))
    with CONTRACTS.open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            day = datetime.fromtimestamp(row["open_ts"], UTC).date().isoformat()
            split = next((period for period, first, end in periods if first <= day < end), None)
            if split is None:
                continue
            for name, minute, side in candidate_signals(row, tape):
                if name not in strategies:
                    continue
                entry = {key: row[key] for key in ("ticker", "open_ts", "close_ts", "target")}
                entry.update(strategy=name, minute=minute, side=side, period=split, day=day)
                groups[(split, name)][day].append(entry)
    samples, coverage = {}, {}
    for split, name in sorted(groups):
        by_day = groups[(split, name)]
        cohort = f"{split}_{name}"
        coverage[cohort] = sum(map(len, by_day.values()))
        order = sorted(by_day, key=lambda day: sha256(f"kacdata-day-v1:{day}".encode()).digest())
        daily = [sorted(by_day[day], key=lambda row: sha256(f"kacdata-market-v1:{row['ticker']}".encode()).digest())
                 for day in order]
        samples[cohort] = [row for wave in zip_longest(*daily) for row in wave if row is not None][:SAMPLING]
    return {"periods": periods, "selected_per_group": SAMPLING, "eligible_before_sampling": coverage,
            "entries": [row for wave in zip_longest(*samples.values()) for row in wave if row is not None]}


def fetch(plan):
    key = local_key()
    if not key:
        raise ValueError("The locally saved KacData key is required.")
    targets = dict.fromkeys((row["day"], row["ticker"]) for row in plan["entries"])
    limited = Event()

    def collect(target):
        day, ticker = target
        directory = ARCHIVE / day
        directory.mkdir(parents=True, exist_ok=True)
        for kind in ("l2", "trades"):
            if limited.is_set():
                return "quota_limited"
            path = directory / f"{ticker}-{kind}.parquet"
            if path.is_file():
                continue
            endpoint = f"{HOST}/v1/kalshi/{kind}/{day.replace('-', '/')}/{ticker}.parquet"
            for attempt in range(3):
                try:
                    download(path, endpoint, key)
                    break
                except HTTPError as error:
                    if error.code in (401, 429):
                        limited.set()
                        return f"http_{error.code}"
                    if error.code not in (500, 502, 503, 504) or attempt == 2:
                        return f"http_{error.code}"
                except (URLError, TimeoutError, ValueError):
                    if attempt == 2:
                        return "connection_or_format_error"
                sleep(1 + attempt)
        return "complete"

    results = Counter()
    print(f"Checking up to {len(targets)} known markets across both periods.", flush=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        for count, status in enumerate(pool.map(collect, targets), start=1):
            results[status] += 1
            if count % 20 == 0:
                print(f"Checked {count}/{len(targets)} markets: {dict(results)}", flush=True)
    print(f"KacData file pairs: {dict(results)}", flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--confirmation", action="store_true", help="Test the favorite on dates reserved from the initial replay")
    args = parser.parse_args()
    path = CONFIRMATION_PLAN if args.confirmation else PLAN
    if not path.is_file():
        plan = freeze_plan(CONFIRMATION_PERIODS, ("favorite",)) if args.confirmation else freeze_plan()
        path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    plan = json.loads(path.read_text(encoding="utf-8"))
    print(plan["eligible_before_sampling"], flush=True)
    if not args.plan_only:
        fetch(plan)


if __name__ == "__main__":
    main()
