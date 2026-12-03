"""Replay saved hourly Kalshi quotes and audit every candidate decision."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_CEILING
from functools import lru_cache
import json
from pathlib import Path
from statistics import fmean
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from dashboard.research_data import default_research_root, spot_tape


SPREADS = Path("research_notes/Bitcoin candles and spreads")
GRID_QUOTES = SPREADS / "quiet_width_grid_quotes.jsonl"
VARIANT_QUOTES = SPREADS / "hourly_variants_quotes.jsonl"
CONFIRMATION_QUOTES = SPREADS / "quiet_width_confirmation_quotes.jsonl"
CONFIRMATION_MANIFEST = SPREADS / "quiet_width_confirmation_manifest.json"
WIDE_QUOTES = SPREADS / "wide_quiet_retest_quotes.jsonl"
WIDE_RESULTS = SPREADS / "wide_quiet_retest_results.json"
NONQUIET_QUOTES = SPREADS / "wide_nonquiet_retest_quotes.jsonl"
NONQUIET_RESULTS = SPREADS / "wide_nonquiet_retest_results.json"
FIFTEEN_MINUTES = Path("research_notes/Kalshi 15 minute strategy search/paper_strategy_results.json")
RESEARCH_CUTOFF = pd.Timestamp("2026-10-04", tz="UTC")
CT = ZoneInfo("America/Chicago")
PENNY = Decimal(".01")
FEE = Decimal(".07")
PRICE_TICK = Decimal(".0001")
MINIMUM_EDGE = .02
MINIMUM_TRADES = 60
MINIMUM_DAYS = 15


@dataclass(frozen=True)
class Replay:
    label: str
    source: Path
    widths: tuple[int, ...]
    side: str = "middle"
    regime: str | None = "quiet"
    model: str | None = None
    buy_quotes_only: bool = False


GRID = (10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 85, 100, 125)
RUNS = {
    "quiet-middle": Replay("Quiet-hour middle · all quoted pairs", GRID_QUOTES, GRID),
    "rolling-middle": Replay("Quiet-hour middle · rolling volatility price filter", GRID_QUOTES, GRID, model="rolling"),
    "garch-middle": Replay("Quiet-hour middle · GARCH price filter", GRID_QUOTES, GRID, model="garch"),
    "active-tails": Replay("Active-hour outside · all quoted pairs", VARIANT_QUOTES, (25, 50, 75), "tails", "active"),
}
WIDE_RUNS = {
    "wide-retest": Replay("Wide quiet-hour retest · two-sided quotes", WIDE_QUOTES, (100, 125)),
    "wide-buy-quotes": Replay("Wide quiet-hour retest · buy quotes only", WIDE_QUOTES, (100, 125), buy_quotes_only=True),
}
NONQUIET_RUNS = {
    "wide-active-outside": Replay("Wide active-hour retest · outside", NONQUIET_QUOTES, (100, 125), "tails", "active"),
    "wide-nonquiet-outside": Replay("Wide non-quiet retest · outside", NONQUIET_QUOTES, (100, 125), "tails", None),
    "wide-active-middle": Replay("Wide active-hour retest · middle", NONQUIET_QUOTES, (100, 125), regime="active"),
    "wide-nonquiet-middle": Replay("Wide non-quiet retest · middle", NONQUIET_QUOTES, (100, 125), regime=None),
}


def available_runs(workspace):
    runs = RUNS.copy()
    if (workspace / WIDE_RESULTS).is_file():
        runs.update(WIDE_RUNS)
    if (workspace / NONQUIET_RESULTS).is_file():
        runs.update(NONQUIET_RUNS)
    return runs


def read_rows(path):
    with path.open(encoding="utf-8") as stream:
        rows = {row["start_utc"]: row for row in map(json.loads, stream)}
    return sorted(rows.values(), key=lambda row: row["start_utc"])


def forecast_inputs(tape):
    """Use completed Binance bars for scales and pre-replay spot outcomes for calibration."""
    close = tape.close.asfreq("15min")
    change = np.log(close).diff()
    initial = change[change.index.year == 2021].pow(2).mean()
    if not np.isfinite(initial) or initial <= 0:
        raise ValueError("The 2021 spot tape is required to initialize the volatility model.")
    alpha, beta = .08, .90
    persistence = alpha + beta
    omega = (1 - persistence) * initial
    weights = sum(persistence ** step for step in range(4))
    next_variance = initial
    hourly_variance = []
    for value in change.to_numpy():
        if not np.isfinite(value):
            next_variance = initial
        else:
            next_variance = omega + alpha * value ** 2 + beta * next_variance
        hourly_variance.append(4 * initial + weights * (next_variance - initial))
    scales = pd.DataFrame({"rolling": np.sqrt(4 * change.pow(2).rolling(32).mean()),
                           "garch": np.sqrt(hourly_variance)}, index=close.index)
    ends = close.index + pd.Timedelta(minutes=15)
    recent = tape.close.div(tape.open).sub(1).abs().reindex(close.index).rolling(4).mean()
    full_hour = close.notna().rolling(5).sum().shift(-4).eq(5)
    calibration = ((ends.year >= 2022) & (ends + pd.Timedelta(hours=1) < RESEARCH_CUTOFF)
                   & (ends.minute == 0) & recent.le(.002) & full_hour)
    target = np.log(close.shift(-4) / close)
    residuals = {}
    for name in scales:
        valid = scales[name].gt(0) & calibration
        residuals[name] = np.sort((target[valid] / scales.loc[valid, name]).to_numpy())
        if len(residuals[name]) == 0:
            raise ValueError("The volatility calibration sample is empty.")
    scales.index = ends
    return scales.loc[(ends.minute == 0) & (ends >= RESEARCH_CUTOFF)], residuals


def probability(scale, residuals, sample, band):
    if not np.isfinite(scale) or scale <= 0:
        return None
    limits = np.log(np.array([band["lower_strike"], band["upper_strike"]]) / sample["anchor"]) / scale
    lower, upper = residuals.searchsorted(limits)
    return float((upper - lower) / len(residuals))


def leg_cost(price):
    return (price + FEE * price * (1 - price)).quantize(PRICE_TICK, rounding=ROUND_CEILING)


def decision(sample, width, run, models):
    band = sample["bands"].get(str(width), {})
    split = {"validation": "validation", "october": "validation",
             "confirmation": "confirmation"}.get(sample["split"], "evaluation")
    row = {key: sample.get(key) for key in ("start_utc", "close_utc", "quote_utc", "event", "anchor", "activity_bp")}
    status = band.get("status", sample["status"])
    if run.buy_quotes_only:
        status = band.get("buy_quote_status", status)
    row.update(split=split, width_bp=width, status=status)
    for key in ("lower_strike", "upper_strike", "lower_ticker", "upper_ticker", "lower_result", "upper_result",
                "lower_bp", "upper_bp", "lower_bid", "lower_ask", "upper_bid", "upper_ask"):
        if key in band:
            row[key] = band[key]
    if row["status"] != "scored":
        return row

    middle = run.side == "middle"
    prices = [Decimal(str(band["lower_ask"])), 1 - Decimal(str(band["upper_bid"]))] if middle else [
        1 - Decimal(str(band["lower_bid"])), Decimal(str(band["upper_ask"]))]
    debit = sum(map(leg_cost, prices))
    stressed = sum(leg_cost(min(price + PENNY, 1 - PRICE_TICK)) for price in prices)
    floor = int(middle)
    payout = floor + band["middle_extra_paid"] if middle else band["outside_paid"]
    forecast = None
    if run.model is not None:
        scales, residuals = models
        at = pd.Timestamp(sample["start_utc"])
        if at in scales.index:
            forecast = probability(scales.at[at, run.model], residuals[run.model], sample, band)
    row.update(lower_side="Yes" if middle else "No", upper_side="No" if middle else "Yes",
               lower_fill=float(prices[0]), upper_fill=float(prices[1]),
               fee=float(debit - sum(prices)), debit=float(debit), stressed_debit=float(stressed),
               break_even=float(debit - floor), stressed_break_even=float(stressed - floor),
               payout=payout, hit=bool(payout > floor), forecast=forecast,
               net=float(payout - debit), stressed_net=float(payout - stressed))
    if debit >= floor + 1:
        row["status"] = "cost_ge_maximum_payout"
    elif run.model is not None and forecast is None:
        row["status"] = "forecast_unavailable"
    elif forecast is not None and forecast < row["stressed_break_even"] + MINIMUM_EDGE:
        row["status"] = "insufficient_price_edge"
    else:
        row["status"] = "simulated_entry"
    return row


def metrics(rows):
    trades = [row for row in rows if row["status"] == "simulated_entry"]
    forecasts = [row for row in rows if row.get("forecast") is not None]
    result = {"windows": len(rows), "coverage": dict(Counter(row["status"] for row in rows)),
              "n": len(trades), "days": 0, "forecast_n": len(forecasts), "brier": None, "quote_brier": None}
    if forecasts:
        result["brier"] = fmean((row["forecast"] - row["hit"]) ** 2 for row in forecasts)
        result["quote_brier"] = fmean((min(1, row["break_even"]) - row["hit"]) ** 2 for row in forecasts)
    if not trades:
        return result
    daily = {}
    for row in trades:
        date = datetime.fromisoformat(row["start_utc"]).astimezone(CT).date()
        daily.setdefault(date, []).append(row["stressed_net"])
    size = np.array([len(values) for values in daily.values()])
    totals = np.array([sum(values) for values in daily.values()])
    days = len(daily)
    best = totals.argmax()
    interval, without_best = None, None
    if days > 1:
        weights = np.random.default_rng(582).multinomial(days, np.full(days, 1 / days), size=3000)
        interval = np.quantile((weights @ totals) / (weights @ size), [.05, .95]).tolist()
        without_best = float((totals.sum() - totals[best]) / (len(trades) - size[best]))
    result.update(days=days, wins=sum(row["hit"] for row in trades),
                  hit_rate=fmean(row["hit"] for row in trades), break_even=fmean(row["break_even"] for row in trades),
                  stressed_break_even=fmean(row["stressed_break_even"] for row in trades),
                  actual_width_bp=fmean((row["lower_bp"] + row["upper_bp"]) / 2 for row in trades),
                  fee=fmean(row["fee"] for row in trades), net=fmean(row["net"] for row in trades),
                  stressed_net=fmean(row["stressed_net"] for row in trades),
                  total_net=sum(row["net"] for row in trades), stressed_total=float(totals.sum()),
                  without_best_day=without_best, stressed_ci=interval)
    return result


def evidence_check(validation, evaluation, confirmation=None):
    if confirmation is not None:
        if any(part["n"] < 20 or part["days"] < 10 for part in (validation, evaluation)):
            return "Limited sample"
        if any(part["stressed_net"] <= 0 for part in (validation, evaluation)):
            return "Inconsistent across periods"
        if confirmation["n"] < MINIMUM_TRADES or confirmation["days"] < MINIMUM_DAYS:
            return "Limited confirmation sample"
        if confirmation["stressed_net"] <= 0 or confirmation["without_best_day"] <= 0:
            return "Confirmation lost after stress"
        if confirmation["stressed_ci"][0] <= 0:
            return "Confirmation remains uncertain"
        return "Historical evidence passes"
    if any(part["n"] < MINIMUM_TRADES or part["days"] < MINIMUM_DAYS for part in (validation, evaluation)):
        return "Limited sample"
    if any(part["net"] <= 0 for part in (validation, evaluation)):
        return "Negative after fees"
    if any(part["stressed_net"] <= 0 for part in (validation, evaluation)) or evaluation["without_best_day"] <= 0:
        return "Sensitive to fills or best day"
    if evaluation["stressed_ci"][0] <= 0:
        return "Uncertain after worse fills"
    return "Historical evidence passes"


@lru_cache(maxsize=2)
def build_scorecard(workspace, source_versions):
    """Cache calculations until the underlying saved research files change."""
    runs = available_runs(workspace)
    sources = {path: read_rows(workspace / path) for path in {run.source for run in runs.values()}}
    manifest = workspace / CONFIRMATION_MANIFEST
    confirmation = []
    if manifest.is_file():
        confirmation = read_rows(workspace / CONFIRMATION_QUOTES)
        if len(confirmation) != json.loads(manifest.read_text(encoding="utf-8"))["windows"]:
            raise ValueError("The saved confirmation tape and manifest disagree on coverage.")
    models = forecast_inputs(spot_tape(workspace))
    summary, audit = [], {}
    for name, run in runs.items():
        source = [row for row in sources[run.source] if run.regime is None or row.get("regime", "quiet") == run.regime]
        for width in run.widths:
            rows = [decision(sample, width, run, models) for sample in source]
            validation, evaluation = (metrics([row for row in rows if row["split"] == split])
                                      for split in ("validation", "evaluation"))
            check = None
            if name == "rolling-middle" and width == 15 and confirmation:
                new_rows = [decision(sample, width, run, models) for sample in confirmation]
                check = metrics(new_rows)
                rows = sorted(rows + new_rows, key=lambda row: row["start_utc"])
            audit[name, width] = rows
            summary.append({"run": name, "width_bp": width, "validation": validation, "evaluation": evaluation,
                            "confirmation": check, "evidence": evidence_check(validation, evaluation, check)})
    prior = json.loads((workspace / FIFTEEN_MINUTES).read_text(encoding="utf-8"))
    context = {"runs": {key: {"label": value.label, "widths": value.widths} for key, value in runs.items()},
               "summary": summary, "minimum_edge": MINIMUM_EDGE,
               "minimum_trades": MINIMUM_TRADES, "minimum_days": MINIMUM_DAYS,
               "calibration": {key: len(values) for key, values in models[1].items()},
               "prior_15m": {"strategies": prior["strategies"], "activation_rule": prior["activation_rule"]}}
    return context, audit


def scorecard_payload(workspace, run="quiet-middle", width=15):
    runs = available_runs(workspace)
    if run not in runs or width not in runs[run].widths:
        raise ValueError("Choose a listed replay and nominal width.")
    paths = [GRID_QUOTES, VARIANT_QUOTES, FIFTEEN_MINUTES]
    if (workspace / CONFIRMATION_MANIFEST).is_file():
        paths.extend((CONFIRMATION_QUOTES, CONFIRMATION_MANIFEST))
    if (workspace / WIDE_RESULTS).is_file():
        paths.extend((WIDE_QUOTES, WIDE_RESULTS))
    if (workspace / NONQUIET_RESULTS).is_file():
        paths.extend((NONQUIET_QUOTES, NONQUIET_RESULTS))
    versions = tuple((workspace / path).stat().st_mtime_ns for path in paths)
    context, audit = build_scorecard(workspace, versions)
    return {**context, "run": run, "width_bp": width, "decisions": audit[run, width]}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--research-root", type=Path, default=default_research_root())
    parser.add_argument("--run", choices=RUNS | WIDE_RUNS | NONQUIET_RUNS, default="quiet-middle")
    parser.add_argument("--width", type=int, default=15, help="Nominal half-width in basis points")
    args = parser.parse_args()
    print(json.dumps(scorecard_payload(args.research_root.resolve(), args.run, args.width), allow_nan=False))


if __name__ == "__main__":
    main()
