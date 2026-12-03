"""Compare immediate and delayed quoted-ask entry on official KXBTC15M settlements.

Frozen before scoring. At minute +5 choose the midpoint favorite when its ask
is 70 to under 90 cents. The immediate comparator buys that side at +5. The
delayed rule buys the same side at the first of +9 and +12 when it remains the
midpoint favorite and the ask is at least 2 cents below the original ask.
An unavailable or failing later quote is skipped, with zero P&L if neither
observation qualifies. Use one contract per market and hold to settlement.

No parameter selection. Compare before and from 2026-11-16 UTC. For follow-up,
require positive fee-plus-one-cent P&L and superiority to immediate entry in
both periods, at least 20 entries across five days in each, and positive later
P&L after the best day is removed. This is a quoted execution approximation.
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from random import Random
from statistics import mean


OUT = Path(__file__).resolve().parent
SOURCE = OUT.parent / "Kalshi 15 minute strategy search" / "contract_quotes.jsonl"
LATER = "2026-11-16"
SCALE = 10_000
STRESS = 100


def read_quote(record, minute):
    bid, ask = record["quotes"].get(str(minute), (None, None))
    if bid is None or ask is None:
        return None
    bid, ask = (int(Decimal(price) * SCALE) for price in (bid, ask))
    if 0 < bid <= ask < SCALE:
        return bid, ask
    return None


def all_in(ask):
    # Dollar 0.07 * P * (1-P), then round debit to 0.01 cent.
    fee_numerator = 7 * ask * (SCALE - ask)
    return ask + (fee_numerator + 100 * SCALE - 1) // (100 * SCALE)


def pnl(entry, stress=0):
    return entry[1] - all_in(min(entry[0] + stress, SCALE - 1))


def cents(value):
    return round(value / 100, 4)


def describe(entries, opportunity_count):
    daily = defaultdict(int)
    for entry in entries:
        daily[entry[2]] += pnl(entry, STRESS)
    total = sum(pnl(entry) for entry in entries)
    stressed = sum(daily.values())
    return {
        "entries": len(entries),
        "utc_days": len(daily),
        "wins": sum(entry[1] == SCALE for entry in entries),
        "average_ask_cents": cents(mean(entry[0] for entry in entries)),
        "average_fee_plus_stress_cost_cents": cents(mean(all_in(entry[0] + STRESS) for entry in entries)),
        "net_per_entry_cents": cents(total / len(entries)),
        "stressed_net_per_entry_cents": cents(stressed / len(entries)),
        "net_per_opportunity_cents": cents(total / opportunity_count),
        "stressed_net_per_opportunity_cents": cents(stressed / opportunity_count),
        "stressed_pnl_dollars": round(stressed / SCALE, 4),
        "stressed_pnl_excluding_best_day_dollars": round((stressed - max(daily.values())) / SCALE, 4),
    }


def day_bootstrap(paired_entries):
    daily = defaultdict(lambda: [0, 0, 0])
    for immediate, delayed, _ in paired_entries:
        group = daily[immediate[2]]
        deferred_pnl = pnl(delayed, STRESS) if delayed else 0
        group[0] += deferred_pnl
        group[1] += deferred_pnl - pnl(immediate, STRESS)
        group[2] += 1
    days = list(daily.values())
    rng = Random(19)
    absolute, relative = [], []
    for _ in range(5000):
        sample = rng.choices(days, k=len(days))
        count = sum(day[2] for day in sample)
        absolute.append(sum(day[0] for day in sample) / count)
        relative.append(sum(day[1] for day in sample) / count)
    return {
        key: [cents(sorted(values)[index]) for index in (124, 4874)]
        for key, values in (("delayed_stressed_net", absolute), ("delayed_minus_immediate_stressed_net", relative))
    }


def compare(pairs):
    immediate = [first for first, _, _ in pairs]
    delayed = [later for _, later, _ in pairs if later]
    entry_minutes = [minute for _, _, minute in pairs if minute]
    delayed_net = sum(pnl(entry, STRESS) for entry in delayed)
    immediate_net = sum(pnl(entry, STRESS) for entry in immediate)
    return {
        "initial_eligible": len(pairs),
        "immediate": describe(immediate, len(pairs)),
        "delayed": describe(delayed, len(pairs)),
        "delayed_entries_by_minute": {minute: entry_minutes.count(minute) for minute in (9, 12)},
        "skipped": len(pairs) - len(delayed),
        "average_ask_reduction_on_delayed_entries_cents": cents(mean(first[0] - later[0] for first, later, _ in pairs if later)),
        "immediate_on_delayed_entries_ex_post": describe([first for first, later, _ in pairs if later], len(delayed)),
        "stressed_delayed_minus_immediate_per_opportunity_cents": cents((delayed_net - immediate_net) / len(pairs)),
        "day_bootstrap_percentile_95_ci_per_opportunity_cents": day_bootstrap(pairs),
    }


def main():
    content = SOURCE.read_bytes()
    records = sorted(map(json.loads, content.decode().splitlines()), key=lambda row: row["open_ts"])
    if len({row["ticker"] for row in records}) != len(records) or len({row["open_ts"] for row in records}) != len(records):
        raise ValueError("Duplicate ticker or opening timestamp")

    periods = {"earlier": [], "later": []}
    coverage = {period: dict(markets=0, valid={minute: 0 for minute in (5, 9, 12)}) for period in periods}
    for record in records:
        if record["target"] not in (0, 1) or record["close_ts"] - record["open_ts"] != 900:
            raise ValueError(f"Unexpected contract {record['ticker']}")
        day = datetime.fromtimestamp(record["open_ts"], timezone.utc).date().isoformat()
        period = "earlier" if day < LATER else "later"
        coverage[period]["markets"] += 1
        quotes = {minute: read_quote(record, minute) for minute in (5, 9, 12)}
        for minute, quote in quotes.items():
            coverage[period]["valid"][minute] += int(quote is not None)
        first = quotes[5]
        if first is None or sum(first) == SCALE:
            continue
        yes = sum(first) > SCALE
        first_ask = first[1] if yes else SCALE - first[0]
        if not 7000 <= first_ask < 9000:
            continue
        payout = SCALE if record["target"] == yes else 0
        immediate = first_ask, payout, day
        delayed, selected_minute = None, None
        for minute in (9, 12):
            quote = quotes[minute]
            if quote is None:
                continue
            bid, ask = quote if yes else (SCALE - quote[1], SCALE - quote[0])
            if bid + ask > SCALE and ask <= first_ask - 200:
                delayed, selected_minute = (ask, payout, day), minute
                break
        periods[period].append((immediate, delayed, selected_minute))

    results = {name: compare(pairs) for name, pairs in periods.items()}
    passed = all(
        result["delayed"]["entries"] >= 20
        and result["delayed"]["utc_days"] >= 5
        and result["delayed"]["stressed_pnl_dollars"] > 0
        and result["stressed_delayed_minus_immediate_per_opportunity_cents"] > 0
        for result in results.values()
    ) and results["later"]["delayed"]["stressed_pnl_excluding_best_day_dollars"] > 0
    output = {
        "rule": __doc__.split("Frozen before scoring. ")[1].strip(),
        "input_sha256": hashlib.sha256(content).hexdigest(),
        "markets": len(records),
        "first_market_open_utc": datetime.fromtimestamp(records[0]["open_ts"], timezone.utc).isoformat(),
        "last_market_close_utc": datetime.fromtimestamp(records[-1]["close_ts"], timezone.utc).isoformat(),
        "later_start_utc": LATER,
        "coverage": coverage,
        "follow_up_hurdle_met": passed,
        **results,
    }
    (OUT / "delayed_favorite_replay_results.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
