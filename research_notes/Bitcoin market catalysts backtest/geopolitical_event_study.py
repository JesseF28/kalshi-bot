"""Compare sourced news landmarks with aligned Binance spot BTCUSDT candles."""

from pathlib import Path
import json

import pandas as pd


HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "Bitcoin 15 minute backtest" / "binance_btcusdt_spot_15m.csv.gz"
CENTRAL = "America/Chicago"
BAR = pd.Timedelta(minutes=15)
BASIS_POINTS = 10_000


def return_bp(open_price, close_price):
    return float((close_price / open_price - 1) * BASIS_POINTS)


def measure(candles, anchor):
    starts = [anchor + offset * BAR for offset in range(-4, 5)]
    bars = candles.reindex(starts)
    if bars.isna().any().any():
        return None
    event_bar = bars.iloc[4]
    after_bar = bars.iloc[5]
    return {
        "prior_hour_bp": return_bp(bars.iloc[0].open, bars.iloc[3].close),
        "event_bar_bp": return_bp(event_bar.open, event_bar.close),
        "event_range_bp": return_bp(event_bar.low, event_bar.high),
        "event_volume_btc": float(event_bar.volume),
        "next_bar_bp": return_bp(after_bar.open, after_bar.close),
        "next_hour_bp": return_bp(after_bar.open, bars.iloc[8].close),
    }


def match(candles, anchor, landmarks):
    local_start = anchor.tz_convert(CENTRAL).tz_localize(None)
    controls = []
    for week in range(-8, 9):
        if not week:
            continue
        local_control = (local_start + pd.DateOffset(weeks=week)).tz_localize(
            CENTRAL, ambiguous="NaT", nonexistent="NaT"
        )
        if pd.isna(local_control):
            continue
        control = local_control.tz_convert("UTC")
        if any(abs(control - event) < pd.Timedelta(days=1) for event in landmarks):
            continue
        observed = measure(candles, control)
        if observed is not None:
            controls.append(observed)
    return pd.DataFrame(controls)


def event_details(candles, timestamp, landmarks):
    anchor = timestamp.floor("15min")
    comparison = match(candles, anchor, landmarks)
    actual = measure(candles, anchor)
    if actual is None or len(comparison) < 8:
        raise ValueError(f"Insufficient matched candles near {timestamp}")

    comparison["abs_event_bar_bp"] = comparison.event_bar_bp.abs()
    comparison["abs_next_bar_bp"] = comparison.next_bar_bp.abs()
    return {
        "candle_open_utc": anchor.isoformat(),
        "timestamp_central": timestamp.tz_convert(CENTRAL).isoformat(),
        "matched_windows": len(comparison),
        "observed": actual,
        "matched_control_medians": comparison.median().to_dict(),
        "matched_abs_event_top_rank": int(
            1 + (comparison.abs_event_bar_bp > abs(actual["event_bar_bp"])).sum()
        ),
        "matched_abs_next_top_rank": int(
            1 + (comparison.abs_next_bar_bp > abs(actual["next_bar_bp"])).sum()
        ),
    }


def summarize(events):
    observed = pd.DataFrame(event["primary"]["observed"] for event in events)
    control = pd.DataFrame(event["primary"]["matched_control_medians"] for event in events)
    follow = observed.next_bar_bp.where(observed.event_bar_bp > 0, -observed.next_bar_bp)
    return {
        "events": len(observed),
        "median_event_bar_bp": float(observed.event_bar_bp.median()),
        "median_absolute_event_bar_bp": float(observed.event_bar_bp.abs().median()),
        "median_matched_absolute_event_bar_bp": float(control.abs_event_bar_bp.median()),
        "median_absolute_next_bar_bp": float(observed.next_bar_bp.abs().median()),
        "median_matched_absolute_next_bar_bp": float(control.abs_next_bar_bp.median()),
        "event_bar_up_count": int((observed.event_bar_bp > 0).sum()),
        "next_bar_up_count": int((observed.next_bar_bp > 0).sum()),
        "event_larger_than_control_median_count": int(
            (observed.event_bar_bp.abs() > control.abs_event_bar_bp).sum()
        ),
        "next_larger_than_control_median_count": int(
            (observed.next_bar_bp.abs() > control.abs_next_bar_bp).sum()
        ),
        "after_bar_momentum_wins": int((follow > 0).sum()),
        "after_bar_momentum_mean_bp": float(follow.mean()),
        "after_bar_momentum_median_bp": float(follow.median()),
        "after_bar_momentum_net_mean_at_2bp": float(follow.mean() - 2),
        "after_bar_reversal_wins": int((follow < 0).sum()),
        "after_bar_reversal_net_mean_at_2bp": float(-follow.mean() - 2),
        "after_bar_momentum_leave_one_out_mean_range_bp": [
            float(((follow.sum() - follow) / (len(follow) - 1)).min()),
            float(((follow.sum() - follow) / (len(follow) - 1)).max()),
        ],
    }


def main():
    events = json.loads((HERE / "geopolitical_events.json").read_text(encoding="utf-8"))
    tape = pd.read_csv(DATA, parse_dates=["timestamp"]).set_index("timestamp")
    landmarks = [pd.Timestamp(event["timestamp_utc"]) for event in events]
    for event, timestamp in zip(events, landmarks, strict=True):
        event["primary"] = event_details(tape, timestamp, landmarks)
        if "alternate_utc" in event:
            alternate = pd.Timestamp(event["alternate_utc"])
            event["alternate"] = event_details(tape, alternate, landmarks)
    summary = {
        group: summarize([event for event in events if event["category"] == group])
        for group in ("escalation", "relief")
    }
    summary["all"] = summarize(events)
    summary["all_with_alternate_anchors"] = summarize([
        {"primary": event.get("alternate", event["primary"])} for event in events
    ])
    result = {"summary": summary, "events": events}
    (HERE / "geopolitical_event_results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    rows = []
    for event in events:
        primary = event["primary"]
        rows.append({
            "event": event["event"],
            "utc": event["timestamp_utc"],
            **primary["observed"],
            "control_abs_event_bp": primary["matched_control_medians"]["abs_event_bar_bp"],
            "control_abs_next_bp": primary["matched_control_medians"]["abs_next_bar_bp"],
            "event_abs_rank": primary["matched_abs_event_top_rank"],
            "n_controls": primary["matched_windows"],
            "alternate_event_bp": event.get("alternate", {}).get("observed", {}).get("event_bar_bp"),
            "alternate_next_bp": event.get("alternate", {}).get("observed", {}).get("next_bar_bp"),
        })
    print(pd.DataFrame(rows).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
