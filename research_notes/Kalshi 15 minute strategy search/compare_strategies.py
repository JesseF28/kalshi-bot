"""Evaluate price and signal rules on held-out Kalshi settlements."""

from collections import Counter
from datetime import timedelta
import json
from math import erf, sqrt
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from collect_inputs import LAGS, OUT, START, END


workspace = OUT.parents[1]
app = workspace / "kalshi-bot"
sys.path.insert(0, str(app if app.is_dir() else workspace))
from core.decision import DecisionParams, compute_signals
from core.regime import classify_regime


TRAIN_END = pd.Timestamp("2026-11-06T00:00:00Z")
VALIDATION_END = pd.Timestamp("2026-11-16T00:00:00Z")
BUFFER = .01
MIN_ASK = .10
MAX_ASK = .95
EDGE_THRESHOLDS = (.03, .06, .10)
MOSS_MAX_ASKS = (.30, .50, .70)


def sigmoid(value):
    return 1 / (1 + np.exp(-np.clip(value, -12, 12)))


def logit(probability):
    safe = np.clip(probability, .001, .999)
    return np.log(safe / (1 - safe))


def fit_logistic(values, target, offset=0):
    weights = np.zeros(values.shape[1])
    penalty = np.diag([.2] + [6.0] * (values.shape[1] - 1))
    for _ in range(20):
        likelihood = sigmoid(offset + values @ weights)
        gradient = values.T @ (target - likelihood) - penalty @ weights
        curvature = likelihood * (1 - likelihood)
        delta = np.linalg.solve((values.T * curvature) @ values + penalty, gradient)
        weights += np.clip(delta, -1.0, 1.0)
        if np.max(np.abs(delta)) < 1e-8:
            break
    return weights


def completed_features():
    bars = pd.read_csv(OUT / "binance_btcusdt_1m.csv.gz", parse_dates=["timestamp"]).set_index("timestamp")
    bars.index = bars.index.tz_convert("UTC")
    if bars.index.has_duplicates or (bars[["open", "close"]] <= 0).any().any():
        raise ValueError("Invalid Binance one-minute input")
    bars = bars.reindex(pd.date_range(bars.index[0], bars.index[-1], freq="min"))
    price = bars.close.shift(1)
    log_price = np.log(price)
    sigma = log_price.diff().rolling(45).std().clip(lower=.0001)
    features = pd.DataFrame({"price": price, "sigma": sigma, "move3": log_price.diff(3),
                             "vol": np.log(sigma / .0005)})
    quarters = bars.resample("15min").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    valid = bars.close.resample("15min").count() == 15
    quarters = quarters.loc[valid]
    moss = compute_signals(quarters, DecisionParams(), classify_regime(quarters))
    return features, moss


def replay_rows():
    features, moss = completed_features()
    contracts = {row["ticker"]: row for row in map(json.loads, (OUT / "contract_quotes.jsonl").read_text(encoding="utf-8").splitlines())}
    missing = Counter()
    rows = []
    for market in contracts.values():
        start = pd.Timestamp(market["open_ts"], unit="s", tz="UTC")
        if not START <= start < END:
            continue
        for lag in LAGS:
            quote = market["quotes"].get(str(lag))
            if not quote or any(value is None for value in quote):
                missing[("quote", lag)] += 1
                continue
            bid, ask = map(float, quote)
            if not 0 < bid <= ask < 1:
                missing[("crossed_or_one_sided", lag)] += 1
                continue
            # The bar ending one minute before the quote is the last admissible BTC input.
            decision = start + timedelta(minutes=lag)
            asof = decision - timedelta(minutes=1)
            if asof not in features.index or features.loc[asof].isna().any():
                missing[("btc", lag)] += 1
                continue
            candle = features.loc[asof]
            standardized = np.clip(np.log(candle.price / market["strike"]) / (candle.sigma * sqrt(16 - lag)), -5, 5)
            recent = np.clip(candle.move3 / (candle.sigma * sqrt(3)), -4, 4)
            rows.append({"ticker": market["ticker"], "start": start, "lag": lag, "target": market["target"],
                         "yes": ask, "no": 1 - bid, "mid": (ask + bid) / 2, "z": standardized,
                         "recent": recent, "vol": np.clip(candle.vol, -3, 3),
                         "moss": moss.get(start - timedelta(minutes=15), 0)})
    data = pd.DataFrame(rows)
    if data.empty:
        raise ValueError("Historical quote batches contained no usable decision timestamps")
    data = data.sort_values(["start", "lag"]).reset_index(drop=True)
    data["day"] = data.start.dt.tz_convert("America/Chicago").dt.strftime("%Y-%m-%d")
    data["split"] = np.select([data.start < TRAIN_END, data.start < VALIDATION_END],
                              ["training", "validation"], default="holdout")
    return data, len(contracts), {f"{reason}_{lag}m": count for (reason, lag), count in missing.items()}


def predictions(rows):
    predictions_by_model = {name: np.zeros(len(rows)) for name in ("Strike and volatility", "Calibrated Bitcoin", "Market-residual correction")}
    parameters = {}
    for lag in LAGS:
        chosen = rows.lag.eq(lag)
        window = rows.loc[chosen]
        train = window.split.eq("training").to_numpy()
        truth = window.target.to_numpy()
        z, recent, vol = (window[key].to_numpy() for key in ("z", "recent", "vol"))
        mid = logit(window.mid.to_numpy())
        probability = np.fromiter((.5 * (1 + erf(value / sqrt(2))) for value in z), float, len(z))
        predictions_by_model["Strike and volatility"][chosen] = probability
        bitcoin = np.column_stack([np.ones(len(z)), z, recent, vol])
        residual = np.column_stack([np.ones(len(z)), np.clip(logit(probability) - mid, -6, 6), recent, vol])
        btc_weight = fit_logistic(bitcoin[train], truth[train])
        residual_weight = fit_logistic(residual[train], truth[train], offset=mid[train])
        predictions_by_model["Calibrated Bitcoin"][chosen] = sigmoid(bitcoin @ btc_weight)
        predictions_by_model["Market-residual correction"][chosen] = sigmoid(mid + residual @ residual_weight)
        parameters[str(lag)] = {"calibrated_bitcoin": btc_weight.tolist(), "market_residual": residual_weight.tolist()}
    return predictions_by_model, parameters


def all_in(price):
    return np.ceil((price + .07 * price * (1 - price)) * 10_000 - 1e-8) / 10_000


def trades(rows, probability, setting):
    view = rows.loc[rows.lag.eq(setting["lag"])].copy()
    yes, no = view.yes.to_numpy(), view.no.to_numpy()
    if setting["name"] == "Binance-fed Moss":
        buy_yes = view.moss.eq(1).to_numpy()
        active = view.moss.ne(0).to_numpy()
        price = np.where(buy_yes, yes, no)
        allowed = active & (price >= setting.get("min_ask", MIN_ASK)) & (price <= setting["max_ask"])
    else:
        fair = probability[view.index]
        edge_yes, edge_no = fair - all_in(yes), (1 - fair) - all_in(no)
        edge_yes = np.where((yes >= MIN_ASK) & (yes <= MAX_ASK), edge_yes, -np.inf)
        edge_no = np.where((no >= MIN_ASK) & (no <= MAX_ASK), edge_no, -np.inf)
        buy_yes = edge_yes >= edge_no
        price = np.where(buy_yes, yes, no)
        allowed = np.maximum(edge_yes, edge_no) >= setting["edge"]
    view["side"] = np.where(buy_yes, "yes", "no")
    view["ask"] = price
    view["win"] = np.equal(view.target.to_numpy(), buy_yes).astype(int)
    view["net"] = view.win - all_in(price)
    view["stressed_net"] = view.win - all_in(np.minimum(price + BUFFER, .9999))
    return view.loc[allowed]


def describe(rows):
    if not len(rows):
        return {"n": 0, "days": 0}
    daily = rows.groupby("day").stressed_net.agg(["size", "sum"])
    days = len(daily)
    distribution = None
    without_best = None
    biggest = daily["sum"].idxmax()
    if days > 1:
        weights = np.random.default_rng(431).multinomial(days, np.full(days, 1 / days), size=10000)
        distribution = (weights @ daily["sum"].to_numpy()) / (weights @ daily["size"].to_numpy())
        without_best = float(rows.loc[rows.day.ne(biggest), "stressed_net"].mean())
    return {"n": len(rows), "days": days, "wins": int(rows.win.sum()), "mean_ask": float(rows.ask.mean()),
            "net": float(rows.net.mean()), "stressed_net": float(rows.stressed_net.mean()),
            "stressed_total": float(rows.stressed_net.sum()), "without_best_day": without_best,
            "day_block_90_ci_stressed": np.quantile(distribution, [.05, .95]).tolist() if distribution is not None else None}


def select_candidate(rows, probability, name, tests):
    best = None
    for lag in LAGS:
        for test in tests:
            setup = {"name": name, "lag": lag, **test}
            validated = trades(rows, probability, setup)
            summary = describe(validated[validated.split.eq("validation")])
            if summary["n"] < 20 or summary["days"] < 5:
                continue
            rank = summary["stressed_total"]
            if best is None or rank > best[0]:
                best = (rank, setup, summary)
    return best


def compare():
    rows, market_count, missing = replay_rows()
    model_predictions, parameters = predictions(rows)
    reference = rows.assign(sq=(rows.mid - rows.target) ** 2).groupby("split").sq.mean().to_dict()
    studies = {}
    shortlisted = {}
    for name in (*model_predictions.keys(), "Binance-fed Moss"):
        probability = model_predictions.get(name)
        settings = ([{"max_ask": ask} for ask in MOSS_MAX_ASKS] if probability is None
                    else [{"edge": edge} for edge in EDGE_THRESHOLDS])
        shortlisted[name] = select_candidate(rows, probability, name, settings)

    # Select every setting above using validation only. Score later dates once settings are frozen.
    for name, match in shortlisted.items():
        if match is None:
            studies[name] = {"activation": False, "reason": "Too few validation entries across days"}
            continue
        _, setting, validation = match
        portfolio = trades(rows, model_predictions.get(name), setting)
        held = portfolio.loc[portfolio.split.eq("holdout")]
        summary = describe(held)
        enough = summary["n"] >= 20 and summary["days"] >= 5
        activation = bool(enough and validation.get("stressed_net", 0) > 0 and summary.get("stressed_net", 0) > 0
                          and (summary.get("without_best_day") or 0) > 0)
        studies[name] = {"parameters": setting, "validation": validation, "holdout": summary, "activation": activation}
        if len(held):
            columns = ["ticker", "start", "lag", "side", "ask", "target", "net", "stressed_net"]
            export = name.lower().replace(" ", "_") + "_holdout.csv"
            held[columns].to_csv(OUT / export, index=False)
    feature_counts = rows.groupby(["split", "lag"]).size().rename("count").reset_index().to_dict("records")
    moss_baseline = trades(rows, None, {"name": "Binance-fed Moss", "lag": 5, "max_ask": 1, "min_ask": 0})
    result = {"start_utc": START.isoformat(), "end_utc_exclusive": END.isoformat(), "train_end_utc": TRAIN_END.isoformat(),
              "holdout_start_utc": VALIDATION_END.isoformat(), "official_settlements": market_count,
              "usable_decisions": feature_counts, "exclusions": missing, "market_mid_brier": reference,
              "fitted_parameters": parameters, "strategies": studies,
              "activation_rule": "Positive validation and holdout after modeled fees and one cent price stress, with 20+ entries across 5+ days in each and positive holdout after removing its best day.",
              "unfiltered_moss_plus_5m_baseline": describe(moss_baseline[moss_baseline.split.eq("holdout")])}
    (OUT / "paper_strategy_results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "fitted_parameters"}, indent=2))


if __name__ == "__main__":
    compare()
