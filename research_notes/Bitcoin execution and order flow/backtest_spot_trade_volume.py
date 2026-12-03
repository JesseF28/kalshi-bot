"""Replay signed Binance spot trade volume against official KXBTC15M settlements."""

from collections import Counter
import json
from pathlib import Path

import numpy as np
import pandas as pd


OUT = Path(__file__).resolve().parent
EARLIER = OUT.parent / "Kalshi 15 minute strategy search"
START = pd.Timestamp("2026-10-04T00:00:00Z")
TRAIN_END = pd.Timestamp("2026-11-06T00:00:00Z")
HOLDOUT_START = pd.Timestamp("2026-11-16T00:00:00Z")
END = pd.Timestamp("2026-12-02T00:00:00Z")
LAGS = (5, 9, 12)
PRIMARY_LAG = 9
EDGE = 0.03
STRESS = 0.01
FEATURE_SETS = {
    "calibrated_quote": ("quote_logit",),
    "calibrated_quote_plus_flow": ("quote_logit", "flow_share_3m", "flow_size_3m"),
    "quote_and_spot_price": ("quote_logit", "strike_distance", "recent_move", "spot_volatility"),
    "quote_and_spot_price_plus_flow": (
        "quote_logit", "strike_distance", "recent_move", "spot_volatility", "flow_share_3m", "flow_size_3m"
    ),
}
COMPARISONS = {
    "flow_vs_calibrated_quote": ("calibrated_quote", "calibrated_quote_plus_flow"),
    "flow_vs_quote_and_spot_price": ("quote_and_spot_price", "quote_and_spot_price_plus_flow"),
}


def load_spot_features():
    bars = pd.read_csv(OUT / "binance_btcusdt_spot_trade_volume_1m.csv.gz", parse_dates=["timestamp"])
    bars = bars.set_index("timestamp").asfreq("min")
    # Klines are open-stamped. A bar must end a full minute before the decision.
    price = bars.close.shift(2)
    log_price = np.log(price)
    volatility = log_price.diff().rolling(45).std().clip(lower=0.0001)
    volume = bars.volume.rolling(3).sum().shift(2)
    buy_volume = bars.taker_buy_volume.rolling(3).sum().shift(2)
    signed_volume = 2 * buy_volume - volume
    typical_volume = 3 * bars.volume.rolling(60).mean().shift(5)
    return pd.DataFrame({
        "spot_price": price,
        "volatility": volatility,
        "recent_move": (log_price.diff(3) / (volatility * np.sqrt(3))).clip(-4, 4),
        "spot_volatility": np.log(volatility / 0.0005).clip(-3, 3),
        "flow_share_3m": signed_volume / volume.where(volume > 0),
        "flow_size_3m": np.arcsinh(signed_volume / typical_volume.where(typical_volume > 0)),
    })


def replay_rows():
    markets = [json.loads(line) for line in (EARLIER / "contract_quotes.jsonl").read_text(encoding="utf-8").splitlines()]
    if len({row["ticker"] for row in markets}) != len(markets) or len({row["open_ts"] for row in markets}) != len(markets):
        raise ValueError("Duplicate Kalshi contract or start time")
    spot = load_spot_features()
    rows = []
    missing = Counter()
    for market in markets:
        start = pd.Timestamp(market["open_ts"], unit="s", tz="UTC")
        if not START <= start < END:
            continue
        if market["target"] not in (0, 1) or market["close_ts"] - market["open_ts"] != 900 or market["strike"] <= 0:
            raise ValueError(f"Invalid settled contract {market['ticker']}")
        for lag in LAGS:
            quote = market["quotes"].get(str(lag))
            if not quote or any(value is None for value in quote):
                missing[f"missing_quote_{lag}"] += 1
                continue
            bid, ask = map(float, quote)
            if not 0 < bid <= ask < 1:
                missing[f"outside_two_sided_quotes_{lag}"] += 1
                continue
            decision = start + pd.Timedelta(minutes=lag)
            if decision not in spot.index or spot.loc[decision].isna().any():
                missing[f"missing_spot_{lag}"] += 1
                continue
            row = spot.loc[decision].to_dict()
            strike_log_distance = np.log(row["spot_price"] / market["strike"])
            midpoint = (bid + ask) / 2
            rows.append({
                **row,
                "ticker": market["ticker"],
                "start": start,
                "lag": lag,
                "target": market["target"],
                "yes_ask": ask,
                "no_ask": round(1 - bid, 4),
                "midpoint": midpoint,
                "quote_logit": np.log(midpoint / (1 - midpoint)),
                "strike_distance": np.clip(strike_log_distance / (row["volatility"] * np.sqrt(16 - lag)), -5, 5),
            })
    decisions = pd.DataFrame(rows).sort_values(["start", "lag"]).reset_index(drop=True)
    decisions["day"] = decisions.start.dt.strftime("%Y-%m-%d")
    decisions["split"] = np.select([decisions.start < TRAIN_END, decisions.start < HOLDOUT_START],
                                   ["training", "validation"], default="holdout")
    return decisions, len(markets), dict(missing)


def sigmoid(log_odds):
    return 1 / (1 + np.exp(-np.clip(log_odds, -30, 30)))


def fit_probabilities(frame, columns):
    train = frame.split.eq("training").to_numpy()
    features = frame[list(columns)].to_numpy()
    means = features[train].mean(axis=0)
    scales = features[train].std(axis=0)
    design = np.column_stack((np.ones(len(frame)), (features - means) / scales))
    x = design[train]
    y = frame.target.to_numpy()[train]
    weights = np.zeros(x.shape[1])
    penalty = np.diag([0.2] + [6.0] * len(columns))
    for _ in range(50):
        p = sigmoid(x @ weights)
        gradient = x.T @ (y - p) - penalty @ weights
        curvature = (x.T * (p * (1 - p))) @ x + penalty
        step = np.linalg.solve(curvature, gradient)
        weights += np.clip(step, -1.0, 1.0)
        if np.max(np.abs(step)) < 1e-8:
            return sigmoid(design @ weights), dict(zip(("intercept", *columns), weights.tolist(), strict=True))
    raise RuntimeError(f"Logistic model failed to converge: {columns}")


def all_in(price, precision=10_000):
    return np.ceil((price + 0.07 * price * (1 - price)) * precision - 1e-8) / precision


def trading_outcomes(frame, probability):
    yes = frame.yes_ask.to_numpy()
    no = frame.no_ask.to_numpy()
    yes_edge = np.where((yes >= 0.10) & (yes <= 0.95), probability - all_in(yes), -np.inf)
    no_edge = np.where((no >= 0.10) & (no <= 0.95), 1 - probability - all_in(no), -np.inf)
    buy_yes = yes_edge >= no_edge
    traded = np.maximum(yes_edge, no_edge) >= EDGE
    fill = np.where(buy_yes, yes, no)
    win = (buy_yes == frame.target.to_numpy()).astype(int)
    stressed_fill = np.minimum(fill + STRESS, 0.9999)
    return pd.DataFrame({
        "traded": traded,
        "side": np.where(buy_yes, "yes", "no"),
        "win": win,
        "ask": fill,
        "net": np.where(traded, win - all_in(fill), 0.0),
        "stressed_net": np.where(traded, win - all_in(stressed_fill), 0.0),
        "stressed_cent_rounded_net": np.where(traded, win - all_in(stressed_fill, 100), 0.0),
    }, index=frame.index)


def day_bootstrap(values, counts, days):
    daily = pd.DataFrame({"value": values, "count": counts, "day": days}).groupby("day").sum()
    n = len(daily)
    weights = np.random.default_rng(431).multinomial(n, np.full(n, 1 / n), size=10_000)
    sample_sizes = weights @ daily["count"].to_numpy()
    nonempty = sample_sizes > 0
    samples = (weights[nonempty] @ daily["value"].to_numpy()) / sample_sizes[nonempty]
    return np.quantile(samples, [0.05, 0.95]).tolist()


def trade_summary(outcomes, days):
    entered = outcomes.loc[outcomes.traded].copy()
    if entered.empty:
        return {"trades": 0, "days": 0, "stressed_total_usd": 0.0}
    entered["day"] = days.loc[entered.index]
    daily = entered.groupby("day").stressed_net.sum()
    best_day = daily.idxmax()
    without_best = entered.loc[entered.day.ne(best_day), "stressed_net"]
    return {
        "trades": len(entered),
        "days": len(daily),
        "wins": int(entered.win.sum()),
        "mean_ask_usd": float(entered.ask.mean()),
        "net_usd_per_trade": float(entered.net.mean()),
        "stressed_usd_per_trade": float(entered.stressed_net.mean()),
        "stressed_total_usd": float(entered.stressed_net.sum()),
        "stressed_cent_rounded_usd_per_trade": float(entered.stressed_cent_rounded_net.mean()),
        "stressed_usd_per_trade_without_best_day": float(without_best.mean()) if len(without_best) else None,
        "best_day_utc": best_day,
        "best_day_stressed_total_usd": float(daily.loc[best_day]),
        "day_block_90_ci_stressed_usd_per_trade": day_bootstrap(outcomes.stressed_net, outcomes.traded, days),
    }


def score_sample(frame, probabilities, outcomes):
    score = {"eligible_contracts": len(frame), "days": frame.day.nunique(), "models": {}, "paired_differences": {}}
    brier_losses = {}
    for name, probability in probabilities.items():
        p = probability.loc[frame.index].clip(1e-10, 1 - 1e-10)
        loss = (p - frame.target) ** 2
        brier_losses[name] = loss
        score["models"][name] = {
            "brier": float(loss.mean()),
            "log_loss": float(-np.mean(frame.target * np.log(p) + (1 - frame.target) * np.log1p(-p))),
            "execution": trade_summary(outcomes[name].loc[frame.index], frame.day),
        }
    for comparison, (baseline, new_model) in COMPARISONS.items():
        brier_delta = brier_losses[new_model] - brier_losses[baseline]
        pnl_delta = (outcomes[new_model].stressed_net - outcomes[baseline].stressed_net).loc[frame.index]
        score["paired_differences"][comparison] = {
            "brier_delta": float(brier_delta.mean()),
            "day_block_90_ci_brier_delta": day_bootstrap(brier_delta, 1, frame.day),
            "stressed_delta_total_usd": float(pnl_delta.sum()),
            "stressed_delta_usd_per_eligible_contract": float(pnl_delta.mean()),
            "day_block_90_ci_stressed_delta_usd_per_eligible_contract": day_bootstrap(pnl_delta, 1, frame.day),
        }
    return score


def main():
    decisions, settlements, missing = replay_rows()
    report = {
        "training_start_utc": START.isoformat(),
        "validation_start_utc": TRAIN_END.isoformat(),
        "holdout_start_utc": HOLDOUT_START.isoformat(),
        "end_exclusive_utc": END.isoformat(),
        "primary_lag_minutes": PRIMARY_LAG,
        "primary_comparison": "flow_vs_quote_and_spot_price",
        "minimum_estimated_edge_usd": EDGE,
        "adverse_fill_stress_usd": STRESS,
        "settlements": settlements,
        "excluded_decisions": missing,
        "lags": {},
    }
    for lag in LAGS:
        frame = decisions.loc[decisions.lag.eq(lag)]
        probabilities = {"midpoint": frame.midpoint}
        weights = {}
        for name, columns in FEATURE_SETS.items():
            probability, weights[name] = fit_probabilities(frame, columns)
            probabilities[name] = pd.Series(probability, index=frame.index)
        outcomes = {name: trading_outcomes(frame, p.to_numpy()) for name, p in probabilities.items()}
        report["lags"][str(lag)] = {
            "training_n": int(frame.split.eq("training").sum()),
            "model_weights_standardized": weights,
            **{split: score_sample(frame.loc[frame.split.eq(split)], probabilities, outcomes)
               for split in ("validation", "holdout")},
        }
    (OUT / "spot_trade_volume_results.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report["lags"][str(PRIMARY_LAG)]["holdout"], indent=2))


if __name__ == "__main__":
    main()
