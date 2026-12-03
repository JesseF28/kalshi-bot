"""Test lagged BTC perpetual data against actual Kalshi KXBTC15M quotes and settlements."""

import json
from math import erf, sqrt
from pathlib import Path
import sys

import numpy as np
import pandas as pd


OUT = Path(__file__).resolve().parent
INPUT = OUT.parent / "Kalshi 15 minute strategy search"
sys.path.insert(0, str(INPUT))
from compare_strategies import (
    BUFFER, EDGE_THRESHOLDS, LAGS, MAX_ASK, MIN_ASK, TRAIN_END, VALIDATION_END,
    all_in, fit_logistic, logit, replay_rows, sigmoid,
)


FAMILIES = {
    "spot_adjusted": (),
    "perpetual_basis": ("basis_deviation_bp", "basis_change_3m_bp"),
    "premium_index": ("premium_deviation_bp", "premium_change_3m_bp"),
}


def load_decisions():
    rows, markets, exclusions = replay_rows()
    rows["decision"] = rows.start + pd.to_timedelta(rows.lag, unit="min")
    rows["feature_bar_open"] = rows.decision - pd.Timedelta(minutes=2)
    rows["feature_bar_end"] = rows.decision - pd.Timedelta(minutes=1)
    rows["yes_bid"] = 1 - rows.no
    rows["day"] = rows.start.dt.strftime("%Y-%m-%d")

    spot = pd.read_csv(INPUT / "binance_btcusdt_1m.csv.gz", parse_dates=["timestamp"]).set_index("timestamp").close
    futures = pd.read_csv(OUT / "btc_perpetual_minutes.csv.gz", parse_dates=["timestamp"]).set_index("timestamp")
    spot = spot.reindex(futures.index)
    basis = (np.log(futures.perpetual_close) - np.log(spot)) * 10_000
    premium = futures.premium_close * 10_000
    features = pd.DataFrame({
        "basis_bp": basis,
        "premium_bp": premium,
        "basis_deviation_bp": basis - basis.rolling(60).median(),
        "basis_change_3m_bp": basis.diff(3),
        "premium_deviation_bp": premium - premium.rolling(60).median(),
        "premium_change_3m_bp": premium.diff(3),
    })
    decisions = rows.join(features, on="feature_bar_open")
    paired = decisions.dropna(subset=features.columns).copy()
    exclusions["missing_futures_or_premium_matched_decisions"] = len(rows) - len(paired)
    return paired, markets, exclusions


def fit_predictions(rows):
    output = rows.copy()
    parameters = {}
    for lag, window in rows.groupby("lag"):
        train = window.split.eq("training").to_numpy()
        actual = window.target.to_numpy()
        market = logit(window.mid.to_numpy())
        strike = np.fromiter((.5 * (1 + erf(z / sqrt(2))) for z in window.z), float, len(window))
        controls = np.column_stack([
            np.ones(len(window)), np.clip(logit(strike) - market, -6, 6), window.recent, window.vol,
        ])
        parameters[str(lag)] = {}
        for model, features in FAMILIES.items():
            raw = window[list(features)].to_numpy()
            center = np.median(raw[train], axis=0)
            q25, q75 = np.quantile(raw[train], [0.25, 0.75], axis=0)
            scale = np.maximum((q75 - q25) / 1.349, .25)
            normalized = np.clip((raw - center) / scale, -5, 5)
            design = np.column_stack([controls, normalized])
            coefficients = fit_logistic(design[train], actual[train], offset=market[train])
            output.loc[window.index, model] = sigmoid(market + design @ coefficients)
            parameters[str(lag)][model] = {
                "features": ["intercept", "spot_vs_market_logit", "spot_recent_3m", "spot_volatility", *features],
                "futures_feature_centers_bp": center.tolist(), "futures_feature_scales_bp": scale.tolist(),
                "coefficients": coefficients.tolist(),
            }
    return output, parameters


def interval(daily):
    if len(daily) < 2:
        return None
    weights = np.random.default_rng(515).multinomial(len(daily), np.full(len(daily), 1 / len(daily)), size=10_000)
    average = (weights @ daily["sum"].to_numpy()) / (weights @ daily["size"].to_numpy())
    return np.quantile(average, [.05, .95]).tolist()


def daily_totals(rows, column):
    return rows.groupby("day")[column].agg(["size", "sum"])


def prediction_scores(rows):
    target = rows.target.to_numpy()
    brier = {}
    loss = {}
    for name in ("mid", *FAMILIES):
        model = rows[name].to_numpy()
        clipped = np.clip(model, .001, .999)
        brier[name] = (model - target) ** 2
        loss[name] = -np.where(target, np.log(clipped), np.log1p(-clipped))
    scores = {"n": len(rows), "days": rows.day.nunique(),
              "brier": {name: float(values.mean()) for name, values in brier.items()},
              "log_loss": {name: float(values.mean()) for name, values in loss.items()}}
    scores["paired_brier_difference_90ci"] = {
        f"{model}_minus_{control}": interval(daily_totals(rows.assign(delta=brier[model] - brier[control]), "delta"))
        for model in FAMILIES for control in ("mid", "spot_adjusted") if model != control
    }
    return scores


def trades(rows, model, threshold):
    yes, no, fair = (rows[column].to_numpy() for column in ("yes", "no", model))
    yes_edge = np.where((yes >= MIN_ASK) & (yes <= MAX_ASK), fair - all_in(yes), -np.inf)
    no_edge = np.where((no >= MIN_ASK) & (no <= MAX_ASK), 1 - fair - all_in(no), -np.inf)
    up = yes_edge >= no_edge
    ask = np.where(up, yes, no)
    edge = np.maximum(yes_edge, no_edge)
    win = np.equal(up, rows.target.to_numpy()).astype(int)
    stressed_cost = all_in(ask + BUFFER)
    cent_cost = np.ceil(stressed_cost * 100 - 1e-8) / 100
    scored = rows.assign(side=np.where(up, "yes", "no"), ask=ask, edge=edge, win=win,
                         net=win - all_in(ask), stressed=win - stressed_cost, stressed_whole_cent=win - cent_cost)
    return scored.loc[edge >= threshold, ["day", "side", "ask", "edge", "win", "net", "stressed", "stressed_whole_cent"]]


def trade_summary(entries):
    if entries.empty:
        return {"n": 0, "days": 0, "stressed_total": 0.0}
    daily = daily_totals(entries, "stressed")
    worst = daily["sum"].idxmin()
    best = daily["sum"].idxmax()
    return {"n": len(entries), "days": len(daily), "wins": int(entries.win.sum()),
            "yes": int(entries.side.eq("yes").sum()), "mean_ask": float(entries.ask.mean()),
            "net_per_trade": float(entries.net.mean()), "stressed_per_trade": float(entries.stressed.mean()),
            "stressed_total": float(entries.stressed.sum()), "stressed_day_block_90ci": interval(daily),
            "stressed_whole_cent_per_trade": float(entries.stressed_whole_cent.mean()),
            "best_day": best, "best_day_stressed_total": float(daily.loc[best, "sum"]),
            "worst_day": worst, "worst_day_stressed_total": float(daily.loc[worst, "sum"]),
            "stressed_without_best_day": float(entries.loc[entries.day.ne(best), "stressed"].mean()) if len(daily) > 1 else None}


def compare_trading(rows):
    validation = rows.loc[rows.split.eq("validation")]
    holdout = rows.loc[rows.split.eq("holdout")]
    records = {}
    for model in ("spot_adjusted", "perpetual_basis"):
        sweep = []
        for lag in LAGS:
            window = validation.loc[validation.lag.eq(lag)]
            for threshold in EDGE_THRESHOLDS:
                summary = trade_summary(trades(window, model, threshold))
                sweep.append({"lag": lag, "edge": threshold, **summary})
        eligible = [item for item in sweep if item["n"] >= 20 and item["days"] >= 5]
        if not eligible:
            records[model] = {"validation_sweep": sweep, "selected": None}
            continue
        selected = max(eligible, key=lambda item: item["stressed_total"])
        window = holdout.loc[holdout.lag.eq(selected["lag"])]
        control = "spot_adjusted" if model == "perpetual_basis" else "mid"
        chosen = trades(window, model, selected["edge"])
        reference = trades(window, control, selected["edge"])
        per_opportunity = chosen.stressed.reindex(window.index, fill_value=0) - reference.stressed.reindex(window.index, fill_value=0)
        records[model] = {"validation_sweep": sweep, "selected": selected,
                          "holdout": trade_summary(chosen), "paired_control_model": control,
                          "paired_control_holdout": trade_summary(reference), "paired_holdout_opportunities": len(window),
                          "paired_stressed_pnl_diff_per_opportunity": float(per_opportunity.mean()),
                          "paired_stressed_pnl_diff_90ci": interval(daily_totals(window.assign(delta=per_opportunity), "delta"))}
    return records


def edge_floor_audit(rows):
    threshold = min(EDGE_THRESHOLDS)
    records = {}
    audit = rows.loc[rows.split.ne("training")].drop(columns="moss").copy()
    audit["diagnostic_entry_threshold"] = threshold
    for split, periods in audit.groupby("split"):
        records[split] = {}
        for lag, window in periods.groupby("lag"):
            records[split][str(lag)] = {}
            for model in ("mid", *FAMILIES):
                entries = trades(window, model, threshold)
                records[split][str(lag)][model] = trade_summary(entries)
                prefix = "market_mid" if model == "mid" else model
                for column, values in entries.drop(columns="day").items():
                    audit.loc[window.index, f"{prefix}_{column}"] = values.reindex(window.index)
    return records, audit


def main():
    rows, markets, exclusions = load_decisions()
    rows, parameters = fit_predictions(rows)
    predictions = {split: {str(lag): prediction_scores(window) for lag, window in data.groupby("lag")}
                   for split, data in rows.groupby("split")}
    trading = compare_trading(rows)
    floor_results, decisions = edge_floor_audit(rows)
    result = {"official_markets_in_quote_file": markets, "exclusions": exclusions,
              "train_end_exclusive": str(TRAIN_END), "validation_end_exclusive": str(VALIDATION_END),
              "last_feature_bar_ends_minutes_before_quote": 1, "split_day_timezone": "UTC",
              "predictions_by_lag": predictions, "trading": trading, "parameters": parameters,
              "unselected_diagnostics_at_lowest_edge_threshold": floor_results}
    (OUT / "perpetual_basis_results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    decisions.to_csv(OUT / "perpetual_basis_decisions.csv.gz", index=False)
    print(f"Scored {len(rows):,} matched decisions covering {rows.ticker.nunique():,} official settlements.")
    print(f"Wrote {len(decisions):,} validation and holdout decision audit rows.")


if __name__ == "__main__":
    main()
