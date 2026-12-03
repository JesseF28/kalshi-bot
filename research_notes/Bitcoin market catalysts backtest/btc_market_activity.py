"""Causal next-window tests for visible BTC activity and ETH lead/lag."""

from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

import numpy as np
import pandas as pd


NOTES = Path(__file__).resolve().parent
PRIOR = NOTES.parent / "Bitcoin 15 minute backtest"
SPEC = spec_from_file_location("btc_base", PRIOR / "btc_timing_backtest.py")
BASE = module_from_spec(SPEC)
SPEC.loader.exec_module(BASE)
ETH = NOTES / "binance_ethusdt_spot_15m.csv.gz"
RELATIVE_VOLUME_LOOKBACK = 7 * 24 * 4
LARGE_MOVE_BP = 50
FEATURES = ("prior_hour_abs", "prior_abs", "relative_volume")


def completed_features(bars):
    grid = bars.reindex(pd.date_range(bars.index.min(), bars.index.max(), freq=BASE.BAR))
    past = grid["r"].shift(1)
    trailing_volume_median = grid["volume"].shift(2).rolling(RELATIVE_VOLUME_LOOKBACK).median()
    return pd.DataFrame({
        "prior_r": past,
        "prior_abs": past.abs(),
        "prior_hour_abs": past.abs().rolling(4).mean(),
        "prior_hour_net": past.rolling(4).sum(),
        "relative_volume": grid["volume"].shift(1).div(trailing_volume_median.where(trailing_volume_median > 0)),
    }).reindex(bars.index)


def match_abs(frame, selected):
    """Control with the same year-month, local weekday and starting quarter-hour."""
    clock = frame.index.tz_convert("America/Chicago")
    cell = [clock.strftime("%Y-%m"), clock.dayofweek, clock.hour, clock.minute]
    magnitude = frame["r"].abs()
    control = magnitude.where(~selected).groupby(cell).transform("mean")
    matched = selected & control.notna()
    return {
        "n": int(matched.sum()),
        "selected_abs_bp": float(magnitude[matched].mean()),
        "comparison_abs_bp": float(control[matched].mean()),
    }


def activity_stats(frame, selected):
    stats = BASE.stats(frame.loc[selected], include_costs=True)
    stats["pct_at_least_50_bp"] = float(frame.loc[selected, "r"].abs().ge(LARGE_MOVE_BP).mean() * 100)
    if not selected.all():
        stats["matched_controls"] = match_abs(frame, selected)
    return stats


def get_eth(btc):
    raw = pd.read_csv(ETH, parse_dates=["timestamp"])
    utc = pd.DatetimeIndex(pd.to_datetime(raw["timestamp"], utc=True))
    if utc.has_duplicates or not (utc == utc.floor("15min")).all():
        raise ValueError("Invalid ETH timestamps")
    if not np.isfinite(raw[["open", "close"]]).all().all() or (raw[["open", "close"]] <= 0).any().any():
        raise ValueError("Invalid ETH prices")
    returns = pd.Series((raw["close"] / raw["open"] - 1).to_numpy() * 10_000, index=utc)
    train = btc.loc[btc.index < BASE.TRAIN_END, "r"].rename("btc").to_frame().join(returns.rename("eth")).dropna()
    beta = float(train["eth"].cov(train["btc"]) / train["btc"].var())
    adjusted = returns.sub(btc["r"] * beta)
    eth_prior = returns.reindex(btc.index - BASE.BAR).set_axis(btc.index)
    adjusted_prior = adjusted.reindex(btc.index - BASE.BAR).set_axis(btc.index)
    btc["eth_prior_r"] = eth_prior.where(btc["prior_r"].notna())
    btc["eth_prior_residual"] = adjusted_prior.where(btc["prior_r"].notna())
    threshold = float(btc.loc[btc.index < BASE.TRAIN_END, "eth_prior_residual"].abs().quantile(0.90))
    return {"eth_bars": len(returns), "beta_train": beta, "residual_abs_90th_bp": threshold}


def measure(frame, thresholds, eth_params):
    high_activity = frame["prior_hour_abs"].ge(thresholds["prior_hour_abs_90th"])
    quiet = frame["prior_hour_abs"].le(thresholds["prior_hour_abs_10th"])
    price_shock = frame["prior_abs"].ge(thresholds["prior_abs_90th"])
    volume_shock = frame["relative_volume"].ge(thresholds["relative_volume_90th"])
    combined = price_shock & volume_shock
    active_windows = {
        "all_available": pd.Series(True, index=frame.index),
        "high_prior_hour_activity": high_activity,
        "quiet_prior_hour": quiet,
        "large_prior_bar": price_shock,
        "high_prior_relative_volume": volume_shock,
        "large_prior_bar_and_volume": combined,
    }
    signals = {
        "high_prior_hour_activity": (high_activity, frame["prior_hour_net"]),
        "large_prior_bar": (price_shock, frame["prior_r"]),
        "high_prior_relative_volume": (volume_shock, frame["prior_r"]),
        "large_prior_bar_and_volume": (combined, frame["prior_r"]),
    }
    diagnostics = {}
    if eth_params:
        eth_move = frame["eth_prior_r"]
        residual = frame["eth_prior_residual"]
        eligible = residual.abs().ge(eth_params["residual_abs_90th_bp"])
        signals["previous_eth_bar"] = (eth_move.notna(), eth_move)
        signals["large_eth_residual"] = (eligible, residual)
        diagnostics["eth_prior_15m_vs_btc_next_15m_r"] = float(eth_move.corr(frame["r"]))
        diagnostics["eth_residual_vs_btc_next_15m_r"] = float(residual.corr(frame["r"]))
    direction = {}
    for label, (mask, signal) in signals.items():
        eligible = mask & signal.notna() & signal.ne(0)
        sample = frame.loc[eligible]
        sign = np.sign(signal.loc[eligible])
        direction[f"{label}_follow"] = BASE.stats(sample, sign, include_costs=True)
        direction[f"{label}_fade"] = BASE.stats(sample, -sign, include_costs=True)
    return {
        "activity": {label: activity_stats(frame, selected) for label, selected in active_windows.items()},
        "direction": direction,
        "diagnostics": diagnostics,
    }


def main():
    btc, provenance = BASE.load(BASE.SPOT)
    features = completed_features(btc)
    btc = btc.join(features).dropna(subset=list(FEATURES))
    eth_params = get_eth(btc) if ETH.exists() else None
    split = BASE.partitions(btc)
    training = split["train"]
    thresholds = {f"{feature}_90th": float(training[feature].quantile(0.90)) for feature in FEATURES}
    thresholds["prior_hour_abs_10th"] = float(training["prior_hour_abs"].quantile(0.10))
    measured = {name: measure(frame, thresholds, eth_params) for name, frame in split.items()}
    ranked = sorted(measured["train"]["direction"], key=lambda rule: measured["train"]["direction"][rule]["gross_bp"], reverse=True)
    output = {
        "btc_provenance": provenance,
        "eth_params": eth_params,
        "training_thresholds": thresholds,
        "directional_rules_ranked_by_training_gross_only": ranked,
        "results": measured,
    }
    (NOTES / "btc_market_activity_results.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Evaluated {len(btc):,} eligible BTC windows. Training-leading direction: {ranked[0]}.")


if __name__ == "__main__":
    main()
