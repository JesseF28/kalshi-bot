"""Chronological, next-bar backtest for BTC clock-time and lagged-price rules."""

import hashlib
import json
from math import erfc, sqrt
from pathlib import Path

import numpy as np
import pandas as pd


NOTES = Path(__file__).resolve().parent
SPOT = NOTES / "binance_btcusdt_spot_15m.csv.gz"
MOSS = NOTES.parents[1] / "moss-trade-bot-factory-1.0.27" / "scripts" / "data_cache" / "hyperliquid_BTCUSDC_15m.csv"
BAR = pd.Timedelta(minutes=15)
TRAIN_END = pd.Timestamp("2024-01-01", tz="UTC")
TEST_START = pd.Timestamp("2025-01-01", tz="UTC")
YEAR_2026 = pd.Timestamp("2026-01-01", tz="UTC")
COSTS = [0, 2, 5, 10, 20]
OHLCV = ["open", "high", "low", "close", "volume"]


def load(path):
    raw = pd.read_csv(path, parse_dates=["timestamp"])
    raw["timestamp"] = pd.to_datetime(raw["timestamp"], utc=True)
    index = pd.DatetimeIndex(raw["timestamp"])
    if index.hasnans or not (index == index.floor("15min")).all():
        raise ValueError(f"Invalid timestamps in {path.name}")
    if not np.isfinite(raw[OHLCV]).all().all():
        raise ValueError(f"Invalid prices or volume in {path.name}")
    high = raw[["open", "close", "low"]].max(axis=1)
    low = raw[["open", "close", "high"]].min(axis=1)
    if (raw[["open", "high", "low", "close"]] <= 0).any().any() or (raw["volume"] < 0).any():
        raise ValueError(f"Non-positive price or negative volume in {path.name}")
    if (raw["high"] < high).any() or (raw["low"] > low).any():
        raise ValueError(f"Impossible OHLC range in {path.name}")
    duplicate_count = int(index.duplicated().sum())
    if duplicate_count:
        raise ValueError(f"{duplicate_count} duplicate candle timestamps in {path.name}")

    bars = raw.sort_values("timestamp").set_index("timestamp")
    local = bars.index.tz_convert("America/Chicago")
    bars["hour"] = local.hour
    bars["slot"] = local.hour * 4 + local.minute // 15
    bars["weekday"] = local.dayofweek < 5
    bars["week"] = bars.index.tz_localize(None).to_period("W-SUN")
    bars["r"] = (bars["close"] / bars["open"] - 1) * 10_000
    timestamps = bars.index.to_series()
    adjacent = timestamps.diff() == BAR
    bars["r_cc"] = ((bars["close"] / bars["close"].shift(1) - 1) * 10_000).where(adjacent)
    bars["prior_15"] = bars["r"].shift(1).where(adjacent)
    prior_hour_complete = timestamps.diff(4) == 4 * BAR
    bars["prior_60"] = ((bars["close"].shift(1) / bars["open"].shift(4) - 1) * 10_000).where(prior_hour_complete)

    metadata = {
        "bars": len(bars),
        "start_utc": bars.index[0].isoformat(),
        "end_utc": bars.index[-1].isoformat(),
        "duplicates": duplicate_count,
        "missing_expected_bars_in_range": int((bars.index[-1] - bars.index[0]) // BAR + 1 - len(bars)),
        "gaps": int((timestamps.diff().dropna() != BAR).sum()),
        "sha256_local_file": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    return bars, metadata


def partitions(bars):
    return {
        "train": bars.loc[bars.index < TRAIN_END],
        "validation": bars.loc[(bars.index >= TRAIN_END) & (bars.index < TEST_START)],
        "holdout": bars.loc[bars.index >= TEST_START],
        "holdout_2025": bars.loc[(bars.index >= TEST_START) & (bars.index < YEAR_2026)],
        "holdout_2026": bars.loc[bars.index >= YEAR_2026],
    }


def summarize(values, weekly_clusters, include_costs=False):
    data = pd.DataFrame({"r": values, "week": weekly_clusters}).dropna()
    count = len(data)
    if not count:
        return {"n": 0}
    mean = float(data["r"].mean())
    totals = data.groupby("week")["r"].agg(["sum", "size"])
    clusters = len(totals)
    metrics = {
        "n": count,
        "weeks": clusters,
        "gross_bp": mean,
        "win_pct": float(data["r"].gt(0).mean() * 100),
        "flat_pct": float(data["r"].eq(0).mean() * 100),
        "abs_bp": float(data["r"].abs().mean()),
    }
    if clusters > 1:
        scores = totals["sum"] - mean * totals["size"]
        se = sqrt(float((scores**2).sum()) * clusters / (clusters - 1)) / count
        metrics["ci_95_bp"] = [mean - 1.96 * se, mean + 1.96 * se]
        metrics["p_gross_zero"] = erfc(abs(mean / se) / sqrt(2)) if se else float(mean == 0)
    if include_costs:
        metrics["net_bp"] = {str(cost): mean - cost for cost in COSTS}
    return metrics


def stats(bars, signed=None, include_costs=False):
    values = bars["r"] if signed is None else bars["r"] * signed
    return summarize(values, bars["week"], include_costs=include_costs)


def name_slot(column, slot):
    if column == "hour":
        return f"{slot:02}:00–{slot:02}:59"
    return f"{slot // 4:02}:{slot % 4 * 15:02}"


def scan_times(splits, column):
    training = splits["train"]
    training_means = training.groupby(column)["r"].mean()
    winner = int(training_means.idxmax())
    top = sorted(training_means.index, key=lambda i: (-training_means[i], i))[:5]
    ranks = pd.DataFrame({name: frame.groupby(column)["r"].mean() for name, frame in splits.items()})
    ranked_correlations = ranks.rank().corr().loc["train"].drop("train")
    all_slots = {}
    # The 24 hourly and 96 quarter-hour screens are one 120-test family.
    total_slots = 24 + 96
    for slot in training_means.index:
        label = name_slot(column, int(slot))
        all_slots[label] = {
            name: stats(part.loc[part[column] == slot], include_costs=slot == winner)
            for name, part in splits.items()
        }
        training_p = all_slots[label]["train"]["p_gross_zero"]
        all_slots[label]["train"]["p_bonferroni_120"] = min(1.0, training_p * total_slots)
    frozen = name_slot(column, winner)
    sensitivity = {}
    for name, frame in splits.items():
        sub = frame.loc[frame[column] == winner]
        sensitivity[name] = summarize(sub["r_cc"], sub["week"])
    return {
        "winner_frozen_after_train": frozen,
        "winner_stats": all_slots[frozen],
        "winner_close_to_close_sensitivity": sensitivity,
        "top5_frozen_after_train": [name_slot(column, int(slot)) for slot in top],
        "rank_correlations_to_train": ranked_correlations.to_dict(),
        "all_slots": all_slots,
    }


def trend_rules(bars):
    last = bars["prior_15"]
    hour = bars["prior_60"]
    active_session = bars["weekday"] & bars["slot"].ge(8 * 4 + 2) & bars["slot"].lt(15 * 4)
    # Position for each prospective bar. Zero abstains, and no current-bar prices are inputs.
    return {
        "long_after_up_15m": last.gt(0).astype(int),
        "long_after_down_15m": last.lt(0).astype(int),
        "follow_15m": np.sign(last).fillna(0),
        "fade_15m": -np.sign(last).fillna(0),
        "follow_60m": np.sign(hour).fillna(0),
        "fade_60m": -np.sign(hour).fillna(0),
        "follow_15m_move_ge_25bp": np.sign(last).where(last.abs().ge(25), 0),
        "fade_15m_move_ge_25bp": -np.sign(last).where(last.abs().ge(25), 0),
        "follow_15m_move_ge_25bp_us_hours": np.sign(last).where(active_session & last.abs().ge(25), 0),
        "fade_15m_move_ge_25bp_us_hours": -np.sign(last).where(active_session & last.abs().ge(25), 0),
    }


def trend_study(splits):
    results = {}
    for name, frame in splits.items():
        for rule, side in trend_rules(frame).items():
            selected = side.ne(0)
            result = stats(frame.loc[selected], signed=side.loc[selected], include_costs=True)
            result["coverage_pct"] = float(selected.mean() * 100)
            if result["n"]:
                result["gross_bp_per_bar"] = result["gross_bp"] * result["coverage_pct"] / 100
            results.setdefault(rule, {})[name] = result
    winner = max(results, key=lambda rule: results[rule]["train"]["gross_bp"])
    return {"winner_frozen_after_train": winner, "strategies": results}


def fixed_comparisons(splits):
    report = {}
    for name, bars in splits.items():
        weekday = bars["weekday"]
        during_us_open = bars["slot"].between(34, 39)
        report[name] = {
            "always_long": stats(bars, include_costs=True),
            "weekdays_0830_to_0959_ct": stats(bars.loc[weekday & during_us_open]),
            "weekdays_other_times": stats(bars.loc[weekday & ~during_us_open]),
            "weekends": stats(bars.loc[~weekday]),
        }
    return report


def compare_moss(spot, moss):
    paired = spot[["open", "close", "r"]].join(moss[["open", "close", "r"]], how="inner", rsuffix="_moss")
    report = {}
    for year, bars in paired.groupby(paired.index.year):
        report[str(year)] = {
            "aligned_bars": len(bars),
            "exact_close_match_pct": float(bars["close"].eq(bars["close_moss"]).mean() * 100),
            "sub_1bp_close_match_pct": float((bars["close_moss"].div(bars["close"]).sub(1).abs() < 0.0001).mean() * 100),
            "pct_move_correlation": float(bars["r"].corr(bars["r_moss"])),
        }
    return report


def main():
    spot, spot_metadata = load(SPOT)
    moss, moss_metadata = load(MOSS)
    spot_splits = partitions(spot)
    moss_splits = partitions(moss)
    hour = scan_times(spot_splits, "hour")
    quarter = scan_times(spot_splits, "slot")
    hour_id = int(hour["winner_frozen_after_train"][:2])
    quarter_label = quarter["winner_frozen_after_train"]
    h, m = map(int, quarter_label.split(":"))
    quarter_id = h * 4 + m // 15
    moss_selected = {
        name: {
            "spot_selected_hour": stats(frame.loc[frame["hour"] == hour_id]),
            "spot_selected_quarter_hour": stats(frame.loc[frame["slot"] == quarter_id]),
        }
        for name, frame in moss_splits.items()
    }
    output = {
        "spot": spot_metadata,
        "moss_labeled_series": moss_metadata,
        "spot_vs_moss_overlap": compare_moss(spot, moss),
        "time_zone": "America/Chicago for clock-time and weekend labels. Date splits and Monday weekly clusters use UTC.",
        "training_end_exclusive": TRAIN_END.isoformat(),
        "validation_end_exclusive": TEST_START.isoformat(),
        "time_of_day_hour": hour,
        "time_of_day_quarter_hour": quarter,
        "fixed_comparisons": fixed_comparisons(spot_splits),
        "trend_rules": trend_study(spot_splits),
        "spot_time_rules_on_moss_labeled_series": moss_selected,
    }
    (NOTES / "btc_timing_results.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Spot candles:", spot_metadata)
    print("Moss-labeled candles:", moss_metadata)
    print("Frozen hour:", hour["winner_frozen_after_train"], hour["winner_stats"])
    print("Frozen quarter-hour:", quarter_label, quarter["winner_stats"])


if __name__ == "__main__":
    main()
