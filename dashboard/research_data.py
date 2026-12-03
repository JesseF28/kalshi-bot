"""Read saved spot studies and reconstruct historical Kalshi order replays."""

import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
import pandas as pd

from core.decision import DecisionParams, compute_signals
from core.regime import classify_regime


TIMING = "Bitcoin 15 minute backtest"
CATALYSTS = "Bitcoin market catalysts backtest"
OHLCV = ["open", "high", "low", "close", "volume"]
MOSS_RULES = ("Always Yes", "Always No", "Previous candle momentum", "Previous candle reversal", "Moss v1.0.28")
FED_RULE = "Fed statement fade"
BAR = pd.Timedelta(minutes=15)


def default_research_root():
    repository = Path(__file__).resolve().parents[1]
    if (repository.parent / "research_notes").is_dir():
        return repository.parent
    return repository


def notes(workspace, study):
    return workspace / "research_notes" / study


def read_json(folder, filename):
    return json.loads((folder / filename).read_text(encoding="utf-8"))


def read_csv(folder, filename):
    with (folder / filename).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


@lru_cache(maxsize=2)
def spot_tape(workspace):
    original = notes(workspace, TIMING) / "binance_btcusdt_spot_15m.csv.gz"
    supplement = notes(workspace, CATALYSTS) / "btc_nov_dec_2026_15m_spot.csv.gz"
    frames = [pd.read_csv(path, usecols=["timestamp", *OHLCV]) for path in (original, supplement)]
    tape = pd.concat(frames, ignore_index=True)
    tape["timestamp"] = pd.to_datetime(tape["timestamp"], utc=True)
    tape = tape.set_index("timestamp").sort_index()
    if tape.index.hasnans or tape.index.has_duplicates or not (tape.index == tape.index.floor("15min")).all():
        raise ValueError("The saved Binance tape has invalid or duplicate timestamps")
    if not np.isfinite(tape.to_numpy()).all() or (tape[OHLCV[:4]] <= 0).any().any() or (tape["volume"] < 0).any():
        raise ValueError("The saved Binance tape has invalid prices or volume")
    if (tape["high"] < tape[["open", "close", "low"]].max(axis=1)).any() or (
        tape["low"] > tape[["open", "close", "high"]].min(axis=1)
    ).any():
        raise ValueError("The saved Binance tape has invalid candle ranges")
    return tape


def candles(workspace: Path, center: datetime, hours: int = 3) -> list[dict]:
    """Return Binance spot candles within the supplied radius of a UTC instant."""
    if center.tzinfo is None or center.utcoffset() is None:
        raise ValueError("A candle chart needs a timestamp with a UTC offset")
    if not 1 <= hours <= 24:
        raise ValueError("The candle chart can span 1 to 24 hours on either side")
    tape = spot_tape(workspace.resolve())
    center_utc = center.astimezone(UTC)
    radius = timedelta(hours=hours)
    window = tape.loc[center_utc - radius:center_utc + radius].reset_index()
    window["timestamp_utc"] = window.pop("timestamp").map(lambda timestamp: timestamp.isoformat())
    return window.to_dict("records")


def absolute_activity(frame):
    if len(frame) != 4:
        return None
    return float((frame["close"].div(frame["open"]) - 1).abs().mean() * 10_000)


def quote_at(timestamp, yes_ask, yes_bid):
    if yes_ask is None or yes_bid is None:
        return None
    ask, bid = Decimal(yes_ask), Decimal(yes_bid)
    if not 0 < bid <= ask < 1:
        return None
    return {
        "observed_at_utc": datetime.fromtimestamp(timestamp, UTC).isoformat(),
        "yes_ask": float(ask),
        "no_ask": float(1 - bid),
    }


def read_moss_replay(folder):
    results = read_json(folder, "kalshi_replay_results.json")
    inputs = read_json(folder, "kalshi_replay_inputs.json")
    source = inputs["kraken"]
    if source["error"]:
        raise ValueError("The saved Kraken replay inputs contain an exchange error")
    (all_rows,) = (rows for key, rows in source["result"].items() if key != "last")
    committed = all_rows[:-1]
    if not np.all(np.diff([row[0] for row in committed]) == 900):
        raise ValueError("The saved Kraken replay inputs are missing consecutive candles")
    frame = pd.DataFrame([[*row[1:5], row[6]] for row in committed], columns=OHLCV, dtype=float)
    signal = compute_signals(frame, DecisionParams(), classify_regime(frame))
    momentum = np.sign(frame["close"] - frame["open"])
    signal_rows = {row[0] + 900: index for index, row in enumerate(committed)}
    trades = []
    for market in inputs["markets"]:
        opened = datetime.fromisoformat(market["open_time"])
        closed = datetime.fromisoformat(market["close_time"])
        position = signal_rows.get(int(opened.timestamp()))
        result = market["result"]
        if (position is None or position < 50 or closed - opened != timedelta(minutes=15)
                or market["status"] != "finalized" or result not in ("yes", "no")
                or Decimal(market["settlement_value_dollars"]) != int(result == "yes")):
            continue
        ticker = market["ticker"]
        quotes = {}
        for lag, quote in inputs["quotes"].get(ticker, {}).items():
            timestamp = int(opened.timestamp()) + int(lag) * 60
            if quote["end_period_ts"] != timestamp:
                raise ValueError("Saved quote time does not match the replay entry delay")
            parsed = quote_at(timestamp, quote["yes_ask"], quote["yes_bid"])
            if parsed is not None:
                quotes[lag] = parsed
        if not quotes:
            continue
        move = int(momentum.iloc[position])
        direction = {1: "yes", -1: "no", 0: None}
        choices = (1, -1, move, -move, int(signal.iloc[position]))
        trades.append({
            "ticker": ticker, "open_utc": opened.isoformat(), "close_utc": closed.isoformat(), "result": result,
            "signals": {rule: direction[choice] for rule, choice in zip(MOSS_RULES, choices)},
            "quotes": quotes, "activity_bp": absolute_activity(frame.iloc[position - 3:position + 1]),
            "signal_basis_bp": float((frame["close"].iloc[position] / frame["open"].iloc[position] - 1) * 10_000),
        })
    return {
        "label": "Six-day Kalshi replay", "start_utc": results["period"][0],
        "end_utc_exclusive": results["period"][1], "signal_source": "Kraken BTC/USD 15-minute candles",
        "quote_source": "Archived Kalshi quote closes at +1 and +5 minutes",
        "fee_rate": 0.07, "fee_rounding_dollars": 0.0001,
        "rules": results["rules"], "trades": sorted(trades, key=lambda trade: trade["open_utc"]),
        "market_count": results["market_count"], "missing_windows": results["missing_window_opens_utc"],
    }


def read_fed_replay(folder, tape):
    results = read_json(folder, "fomc_kalshi_results.json")
    inputs = read_json(folder, "fomc_kalshi_inputs.json")
    inputs_by_ticker = {record["market"]["ticker"]: record for record in inputs.values()}
    trades = []
    for row in results["trades"]:
        record = inputs_by_ticker[row["ticker"]]
        quote_timestamp = row["open_ts"] + 60
        bar = next(bar for bar in record["quote"]["candlesticks"] if bar["end_period_ts"] == quote_timestamp)
        ask = bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close"))
        bid = bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close"))
        quote = quote_at(quote_timestamp, ask, bid)
        if quote is None or quote[f"{row['side']}_ask"] != float(row["ask"]):
            raise ValueError("The saved Fed replay quote does not match the scored trade")
        opened = datetime.fromtimestamp(row["open_ts"], UTC)
        previous_four = tape.reindex(pd.date_range(end=pd.Timestamp(opened) - BAR, periods=4, freq=BAR)).dropna()
        trades.append({
            "ticker": row["ticker"], "open_utc": opened.isoformat(),
            "close_utc": datetime.fromtimestamp(row["close_ts"], UTC).isoformat(),
            "result": row["official_result"], "signals": {FED_RULE: row["side"]}, "quotes": {"1": quote},
            "activity_bp": absolute_activity(previous_four), "signal_basis_bp": row["first_bar_bp"],
            "target_usd": record["market"].get("floor_strike"),
            "recorded_net": float(row["net"]),
        })
    trades.sort(key=lambda trade: trade["open_utc"])
    return {
        "label": "Fed-day Kalshi replay", "start_utc": trades[0]["open_utc"],
        "end_utc_exclusive": trades[-1]["close_utc"], "signal_source": "Binance BTCUSDT 15-minute spot candles",
        "quote_source": "Archived Kalshi quote close at +1 minute",
        "fee_rate": 0.07, "fee_rounding_dollars": 0.0001,
        "rules": {"1": {FED_RULE: results["all_scored"]}}, "trades": trades,
        "scheduled_events": results["scheduled_events"], "unscored": results["unscored"],
    }


def optional_number(row, key):
    value = row.get(key)
    return float(value) if value else None


def read_macro(folder):
    results = read_json(folder, "macro_event_results.json")
    calendar = read_csv(folder, "macro_event_calendar.csv")
    bars = read_csv(folder, "macro_event_bars.csv")
    counts = results["calendar_counts"]
    indexed_bars = {(bar["event_type"], bar["release_utc"], bar["horizon"]): bar for bar in bars}
    events = []
    for item in calendar:
        kind, timestamp = item["event_type"], item["release_utc"]
        previous = indexed_bars.get((kind, timestamp, "preceding_15m"), {})
        current = indexed_bars.get((kind, timestamp, "release_15m"), {})
        following = indexed_bars.get((kind, timestamp, "next_15m"), {})
        events.append({
            "event_type": kind, "title": kind, "timestamp_utc": timestamp, "source": item["source"],
            "preceding_bp": optional_number(previous, "return_bp"), "event_bp": optional_number(current, "return_bp"),
            "next_bp": optional_number(following, "return_bp"),
            "event_control_bp": optional_number(current, "control_abs_mean_bp"),
            "next_control_bp": optional_number(following, "control_abs_mean_bp"),
        })
    summary = []
    for kind, study in results["event_results"].items():
        holdout = study["holdout_2025_2026"]
        release, following = holdout["release_15m"], holdout["next_15m"]
        summary.append({
            "event_type": kind, "n": release["n"],
            "release_abs_bp": release["abs_mean_bp"], "release_control_bp": release["control_abs_mean_bp"],
            "release_ratio": release["abs_ratio"], "next_abs_bp": following["abs_mean_bp"],
            "next_control_bp": following["control_abs_mean_bp"], "next_ratio": following["abs_ratio"],
        })
    return {"calendar_counts": counts, "events": events, "summary": summary, "results": results}


def read_geopolitical(folder):
    results = read_json(folder, "geopolitical_event_results.json")
    for event in results["events"]:
        primary = event["primary"]
        observed = primary["observed"]
        controls = primary["matched_control_medians"]
        event.update({
            "title": event["event"], "event_bp": observed["event_bar_bp"], "next_bp": observed["next_bar_bp"],
            "event_control_bp": controls["abs_event_bar_bp"], "next_control_bp": controls["abs_next_bar_bp"],
            "prior_hour_bp": observed["prior_hour_bp"],
        })
    return results


@lru_cache(maxsize=2)
def research_payload(workspace: Path) -> dict:
    """Normalize the existing reports and saved replays for the dashboard."""
    workspace = workspace.resolve()
    original, extension = notes(workspace, TIMING), notes(workspace, CATALYSTS)
    hourly = read_json(extension, "btc_hourly_volatility_last_year.json")
    spot = read_json(original, "btc_timing_results.json")
    spot["provenance"] = spot["spot"]
    return {
        "hourly": hourly.pop("hourly"), "hourly_summary": hourly, "spot": spot,
        "activity": read_json(extension, "btc_market_activity_results.json"),
        "macro": read_macro(extension), "geopolitical": read_geopolitical(extension),
        "replays": {"moss": read_moss_replay(original), "fomc": read_fed_replay(extension, spot_tape(workspace))},
    }
