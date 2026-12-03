"""Compare taker and conservative resting fills on the frozen KacData sample."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from os import environ
from pathlib import Path
import sys

import numpy as np

from kacdata_execution_inputs import ARCHIVE, CONFIRMATION_PLAN, PLAN, ROOT


SCALE = 10_000  # Integer price and size units, each with four decimal places.
LATENCY_US = 250_000
REST_US = 60_000_000
RESULTS = ROOT / "kacdata_execution_results.json"
CONFIRMATION_RESULTS = ROOT / "kacdata_execution_confirmation_results.json"
LIMITS = {"failed_breakout": (1000, 6000), "favorite": (7000, 8999)}


def database():
    if runtime := environ.get("KACDATA_PARQUET_RUNTIME"):
        sys.path.insert(0, runtime)
    import duckdb
    return duckdb.connect()


def opposite(side):
    return "no" if side == "yes" else "yes"


def levels(prices, sizes):
    if prices is None or sizes is None or len(prices) != len(sizes):
        raise ValueError("Malformed order book snapshot")
    if any(not 0 < p < SCALE or size <= 0 for p, size in zip(prices, sizes)):
        raise ValueError("Invalid snapshot price or size")
    book = dict(zip(prices, sizes))
    if len(book) != len(prices):
        raise ValueError("Duplicate snapshot price level")
    return book


def top(book, side):
    bid = max(book[side], default=0)
    other = max(book[opposite(side)], default=0)
    return bid, SCALE - other, book[opposite(side)].get(other, 0)


def replay_book(db, source, decision, arrival):
    """Use the longest fully received file prefix at each cutoff."""
    decision_stop, arrival_stop = db.execute("""
        SELECT COALESCE(min(file_row_number) FILTER (WHERE epoch_us(local_timestamp) > ?), max(file_row_number) + 1),
               COALESCE(min(file_row_number) FILTER (WHERE epoch_us(local_timestamp) > ?), max(file_row_number) + 1)
        FROM read_parquet(?, file_row_number=true)
    """, [decision, arrival, str(source)]).fetchone()
    snapshot = db.execute("""
        SELECT max(file_row_number) FROM read_parquet(?, file_row_number=true)
        WHERE event_type = 'orderbook_snapshot' AND file_row_number < ?
    """, [str(source), decision_stop]).fetchone()[0]
    if snapshot is None:
        return None, None, {"missing_snapshot": 1}
    with source.open("rb") as stream:
        if stream.read(4) != b"PAR1":
            raise ValueError("Invalid KacData order book file")
    cursor = db.execute("""
        SELECT file_row_number, epoch_us(local_timestamp), event_type,
            list_transform(yes_prices, lambda value: CAST(value * 10000 AS INTEGER)),
            list_transform(yes_sizes, lambda value: CAST(value * 10000 AS BIGINT)),
            list_transform(no_prices, lambda value: CAST(value * 10000 AS INTEGER)),
            list_transform(no_sizes, lambda value: CAST(value * 10000 AS BIGINT)),
            CAST(delta_price * 10000 AS INTEGER), CAST(delta_size * 10000 AS BIGINT), delta_side
        FROM read_parquet(?, file_row_number=true)
        WHERE file_row_number >= ? AND file_row_number < ?
        ORDER BY file_row_number
    """, [str(source), snapshot, arrival_stop])
    book, decision_book = None, None
    previous = None
    quality = Counter()
    while batch := cursor.fetchmany(8192):
        for row_number, received, kind, yp, ys, np_, ns, price, size, side in batch:
            if previous is not None and received < previous:
                quality["receive_time_inversions"] += 1
                quality["maximum_time_inversion_us"] = max(quality["maximum_time_inversion_us"], previous - received)
            previous = received if previous is None else max(previous, received)
            if row_number >= decision_stop and decision_book is None:
                decision_book = {outcome: ladder.copy() for outcome, ladder in book.items()}
            if kind == "orderbook_snapshot":
                book = {"yes": levels(yp, ys), "no": levels(np_, ns)}
            elif kind == "orderbook_delta" and side in book and price is not None and 0 < price < SCALE:
                level = book[side].get(price, 0) + size
                if level < 0:
                    quality["negative_updates_clamped"] += 1
                if level > 0:
                    book[side][price] = level
                else:
                    book[side].pop(price, None)
            else:
                raise ValueError("Unexpected depth message")
    return decision_book if decision_book is not None else book, book, dict(quality)


def queue_volume(db, trades, side, price, arrival, deadline):
    """Confirmed opposite aggressive volume at the passive limit, in size units."""
    price_column = "yes_price" if side == "yes" else "no_price"
    return db.execute(f"""
        SELECT COALESCE(sum(CAST(count * 10000 AS BIGINT)), 0) FROM (
            SELECT trade_id, max(count) AS count FROM read_parquet(?)
            WHERE NOT is_block_trade AND taker_outcome_side = ?
              AND CAST({price_column} * 10000 AS INTEGER) = ?
              AND epoch_us(timestamp) > ? AND epoch_us(local_timestamp) > ?
              AND epoch_us(timestamp) <= ? AND epoch_us(local_timestamp) <= ?
            GROUP BY trade_id
        )
    """, [str(trades), opposite(side), price, arrival, arrival, deadline, deadline]).fetchone()[0]


def cross_fee(price):
    # Ceiling the standard 7% quadratic fee to the centicent for one contract.
    numerator = 7 * price * (SCALE - price)
    return (numerator + 999_999) // 1_000_000


def execution(early, ready, row, volume):
    side = row["side"]
    low, high = LIMITS[row["strategy"]]
    bid, ask, _ = top(early, side)
    before = {"decision_bid": bid, "decision_ask": ask, "marketable_fill": None, "resting_fill": None}
    if not 0 < bid <= ask < SCALE or not low <= ask <= high:
        return {**before, "status": "decision_quote_outside_rule"}
    if row["strategy"] == "favorite" and bid + ask <= SCALE:
        return {**before, "status": "favorite_changed"}
    live_bid, live_ask, ask_size = top(ready, side)
    cross = live_ask if 0 < live_bid <= live_ask <= high and ask_size >= SCALE else None
    ahead = ready[side].get(bid, 0)
    passive_status = "posted"
    traded = 0
    maker = None
    if not 0 < live_bid <= live_ask < SCALE or live_ask <= bid:
        passive_status = "post_only_rejected"
    else:
        traded = volume(side, bid)
        if traded >= ahead + SCALE:
            maker = bid
            passive_status = "full_fill"
        elif traded > ahead:
            passive_status = "partial_excluded"
        else:
            passive_status = "expired_no_full_fill"
    return {**before, "status": "eligible", "arrival_bid": live_bid, "arrival_ask": live_ask,
            "marketable_fill": cross, "resting_fill": maker, "resting_status": passive_status,
            "resting_queue_units": ahead, "resting_trade_units": traded}


def run_decision(db, row, *, override=None):
    folder = ARCHIVE / row["day"]
    base = row["ticker"]
    files = override or (folder / f"{base}-l2.parquet", folder / f"{base}-trades.parquet")
    if not all(file.is_file() for file in files):
        return {**row, "status": "missing_file_pair"}
    decision = (row["open_ts"] + row["minute"] * 60) * 1_000_000
    arrival = decision + LATENCY_US
    deadline = min(arrival + REST_US, row["close_ts"] * 1_000_000 - 1)
    early, ready, quality = replay_book(db, files[0], decision, arrival)
    if not early or not ready:
        return {**row, "status": "order_book_unverified", "quality": quality}

    def observed_volume(side, price):
        return queue_volume(db, files[1], side, price, arrival, deadline)

    result = execution(early, ready, row, observed_volume)
    cross, maker = (result[f"{route}_fill"] for route in ("marketable", "resting"))
    payout = SCALE * (row["target"] == (row["side"] == "yes"))
    stress_price = min(cross + 100, SCALE - 1) if cross else 0
    return {**row, **result, "quality": quality,
            "marketable_net": payout - cross - cross_fee(cross) if cross else 0,
            "marketable_net_1c_stress": payout - stress_price - cross_fee(stress_price) if cross else 0,
            "resting_net": payout - maker if maker else 0}


def summarize(rows):
    eligible = [row for row in rows if row["status"] == "eligible"]
    result = {"planned": len(rows), "coverage": dict(Counter(row["status"] for row in rows)),
              "eligible": len(eligible), "eligible_days": len({row["day"] for row in eligible})}
    if not eligible:
        return result
    for route in ("marketable", "marketable_1c_stress", "resting"):
        fills = [row for row in eligible if row[f"{route.removesuffix('_1c_stress')}_fill"] is not None]
        net_key = "marketable_net_1c_stress" if route.endswith("_1c_stress") else f"{route}_net"
        net = sum(row[net_key] for row in fills)
        by_day = defaultdict(int)
        for row in fills:
            by_day[row["day"]] += row[net_key]
        best = max(by_day, key=by_day.get) if by_day else None
        remainder = [row for row in eligible if row["day"] != best]
        result[route] = {"fills": len(fills), "filled_days": len(by_day), "total_dollars": net / SCALE,
                         "cents_per_attempt": net / len(eligible) / 100,
                         "cents_per_fill": net / len(fills) / 100 if fills else None,
                         "cents_per_attempt_without_best": sum(row[net_key] for row in remainder) / len(remainder) / 100
                         if remainder else None}
    daily = defaultdict(lambda: [0, 0])
    for row in eligible:
        daily[row["day"]][0] += row["resting_net"] - row["marketable_net"]
        daily[row["day"]][1] += 1
    if len(daily) > 1:
        differences, sizes = np.array(list(daily.values())).T
        weights = np.random.default_rng(219).multinomial(len(daily), np.full(len(daily), 1 / len(daily)), size=5000)
        result["resting_minus_marketable_90pct_cents_per_attempt"] = np.quantile(
            (weights @ differences) / (weights @ sizes) / 100, [.05, .95]).tolist()
    return result


def self_test(db):
    entry = {"side": "yes", "strategy": "failed_breakout"}
    early, arrived = {"yes": {4000: 25000}, "no": {5800: 15000}}, {"yes": {4000: 33000}, "no": {5800: 15000}}
    assert execution(early, arrived, entry, lambda *_: 42999)["resting_fill"] is None
    assert execution(early, arrived, entry, lambda *_: 43000)["resting_fill"] == 4000
    assert execution(early, {"yes": {4000: 4000}, "no": {6000: 15000}}, entry,
                     lambda *_: 99999)["resting_status"] == "post_only_rejected"
    assert execution(early, arrived, entry, lambda *_: 0)["marketable_fill"] == 4200
    assert cross_fee(5000) == 175
    public = ARCHIVE / "public_samples"
    end = 1792070100000000 + 6 * 60_000_000
    before, after, quality = replay_book(db, public / "l2.parquet", end, end + LATENCY_US)
    assert before is not None and after is not None and all(top(after, "yes"))
    assert quality.get("receive_time_inversions", 0) > 0
    print(f"Synthetic execution checks and public book replay passed. Top of book (YES): {top(after, 'yes')}.")
    print(f"Receive timestamps were checked without sorting vendor message order: {quality}.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--confirmation", action="store_true")
    args = parser.parse_args()
    db = database()
    if args.self_test:
        self_test(db)
        return
    input_path, output_path = (CONFIRMATION_PLAN, CONFIRMATION_RESULTS) if args.confirmation else (PLAN, RESULTS)
    plan = json.loads(input_path.read_text(encoding="utf-8"))
    audit = []
    for count, row in enumerate(plan["entries"], start=1):
        audit.append(run_decision(db, row))
        if count % 20 == 0:
            print(f"Replayed {count}/{len(plan['entries'])} scheduled strategy decisions.", flush=True)
    groups = sorted({(row["period"], row["strategy"]) for row in audit})
    summary = {f"{period}_{strategy}": summarize([row for row in audit if row["period"] == period and row["strategy"] == strategy])
               for period, strategy in groups}
    summary["all"] = summarize(audit)
    output_path.write_text(json.dumps({"latency_ms": LATENCY_US / 1000, "rest_seconds": REST_US / 1_000_000,
                                      "summary": summary, "decisions": audit}, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
