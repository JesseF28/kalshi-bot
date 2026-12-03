"""Compare the activity flag's next-bar hit rate across Central Time hours."""

import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

from btc_market_activity import BASE, FEATURES, completed_features

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


NOTES = Path(__file__).resolve().parent
REPORTS = NOTES.parents[1] / "reports"
START = pd.Timestamp("2025-12-02", tz="UTC")
END = pd.Timestamp("2026-12-02", tz="UTC")
HALF = START + (END - START) / 2
BIG_MOVE_BP = 50
HOURS = np.arange(24)


def read_windows():
    original, _ = BASE.load(BASE.SPOT)
    supplement, _ = BASE.load(NOTES / "btc_nov_dec_2026_15m_spot.csv.gz")
    candles = pd.concat([original, supplement]).sort_index()
    if candles.index.has_duplicates:
        raise ValueError("The combined archive contains duplicate candles")
    if candles.index[-1] + BASE.BAR != END:
        raise ValueError("The combined archive does not reach the requested endpoint")

    prior = json.loads((NOTES / "btc_market_activity_results.json").read_text(encoding="utf-8"))
    threshold = prior["training_thresholds"]["prior_hour_abs_90th"]
    frame = candles.join(completed_features(candles)).dropna(subset=list(FEATURES))
    frame = frame.loc[(frame.index >= START) & (frame.index < END)].copy()
    frame["active"] = frame["prior_hour_abs"].ge(threshold)
    frame["abs_move_bp"] = frame["r"].abs()
    frame["large_move"] = frame["abs_move_bp"].ge(BIG_MOVE_BP)

    local = frame.index.tz_convert("America/Chicago")
    strata = [local.strftime("%Y-%m"), local.dayofweek, local.hour, local.minute]
    controls = frame["large_move"].where(~frame["active"]).groupby(strata)
    frame["matched_inactive_rate"] = controls.transform("mean").astype(float)
    return frame, threshold


def hourly_measures(frame):
    outcomes = frame.groupby(["hour", "active"])["large_move"].agg(["size", "sum", "mean"])
    active = outcomes.xs(True, level="active").reindex(HOURS)
    inactive = outcomes.xs(False, level="active").reindex(HOURS)
    return pd.DataFrame({
        "active_n": active["size"],
        "active_large_n": active["sum"],
        "active_rate": active["mean"],
        "inactive_n": inactive["size"],
        "inactive_large_n": inactive["sum"],
        "inactive_rate": inactive["mean"],
        "lift": active["mean"] - inactive["mean"],
    })


def week_intervals(frame):
    """Resample whole UTC weeks so neighboring windows move together."""
    counts = frame.groupby(["week", "hour", "active"])["large_move"].agg(["size", "sum"])
    columns = pd.MultiIndex.from_product([HOURS, [False, True]])
    tables = [counts[key].unstack(["hour", "active"]).reindex(columns=columns).fillna(0)
              for key in ("size", "sum")]
    weeks = len(tables[0])
    rng = np.random.default_rng(20261202)
    weight = rng.multinomial(weeks, np.full(weeks, 1 / weeks), size=12_000)
    totals, big_moves = [(weight @ table.to_numpy()).reshape(-1, 24, 2) for table in tables]
    with np.errstate(divide="ignore", invalid="ignore"):
        rates = big_moves / totals
    lifts = rates[:, :, 1] - rates[:, :, 0]
    return np.nanpercentile(lifts, [2.5, 97.5], axis=0), weeks


def make_chart(hourly, threshold, windows):
    active_color = "#156775"
    inactive_color = "#B7C5CE"
    ink = "#172A3A"
    accent = "#B95531"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "text.color": ink,
                         "axes.labelcolor": ink, "xtick.color": ink, "ytick.color": ink})
    figure, (rates, effects) = plt.subplots(2, 1, figsize=(14, 8), sharex=True,
                                          gridspec_kw={"height_ratios": [1.12, 1]})
    figure.subplots_adjust(left=0.084, right=0.98, top=0.815, bottom=0.15, hspace=0.24)
    figure.text(0.084, 0.955, "When Bitcoin volatility carries forward", fontsize=25, weight="bold")
    figure.text(0.084, 0.912,
                f"Dec 2, 2025 – Dec 1, 2026 UTC  •  {windows:,} Binance BTCUSDT spot windows  •  Hours shown in Central Time",
                fontsize=12)
    figure.text(0.084, 0.876,
                f"An active hour means the prior four closed candles averaged at least {threshold / 100:.3f}% absolute movement.",
                color="#425967", fontsize=11)

    rates.bar(HOURS - 0.18, hourly["inactive_rate"], 0.34, color=inactive_color, label="Inactive prior hour")
    rates.bar(HOURS + 0.18, hourly["active_rate"], 0.34, color=active_color, label="Active prior hour")
    rates.set_title("Chance of a 0.50% move or larger in either direction", fontsize=14, loc="left", weight="bold")
    rates.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    peak = hourly["active_rate"].idxmax()
    best = hourly.loc[peak, "active_rate"]
    rates.text(peak + 0.18, best + 0.012, f"{best:.1%}", ha="center", color=active_color, weight="bold")
    rates.set_ylim(0, best + 0.085)
    rates.legend(loc="upper left", ncol=2, frameon=False, fontsize=10)

    lift_peak = hourly["lift"].idxmax()
    colors = [accent if hour == lift_peak else active_color for hour in HOURS]
    effects.bar(HOURS, hourly["lift"] * 100, color=colors, width=0.56)
    effects.vlines(HOURS, hourly["lift_low"] * 100, hourly["lift_high"] * 100, color=ink, linewidth=1.2)
    effects.hlines(hourly["lift_low"] * 100, HOURS - 0.095, HOURS + 0.095, color=ink, linewidth=1.2)
    effects.hlines(hourly["lift_high"] * 100, HOURS - 0.095, HOURS + 0.095, color=ink, linewidth=1.2)
    effects.set_title("Lift over the inactive baseline at the same hour", fontsize=14, loc="left", weight="bold")
    effects.set_ylabel("Percentage points", fontsize=11)
    effects.axhline(0, color="#6C7E8A", linewidth=0.75)
    effects.set_xticks(HOURS, [f"{hour % 12 or 12}{'a' if hour < 12 else 'p'}" for hour in HOURS])
    effects.set_xlabel("Start of the next 15-minute window, Central Time", fontsize=11, labelpad=8)
    effects.set_ylim(min(-1.5, hourly["lift_low"].min() * 100 - 1), hourly["lift_high"].max() * 100 + 3)

    for axis in (rates, effects):
        axis.set_xlim(-0.65, 23.65)
        axis.set_axisbelow(True)
        axis.yaxis.grid(True, color="#E3E9EC")
        axis.tick_params(length=0)
        for spine in axis.spines.values():
            spine.set_visible(False)
    figure.text(0.084, 0.035,
                "Error bars show week-resampled 95% intervals for each hour’s lift. Each move uses the candle’s open and close.",
                fontsize=10, color="#425967")
    figure.savefig(REPORTS / "bitcoin_hourly_volatility_last_year.png", dpi=155, facecolor="white")
    plt.close(figure)


def main():
    frame, threshold = read_windows()
    hourly = hourly_measures(frame)
    intervals, weeks = week_intervals(frame)
    hourly["lift_low"], hourly["lift_high"] = intervals

    matched = frame.loc[frame["active"]].dropna(subset=["matched_inactive_rate"]).copy()
    matched["matched_lift"] = matched["large_move"] - matched["matched_inactive_rate"]
    hourly["matched_n"] = matched.groupby("hour").size()
    hourly["matched_lift"] = matched.groupby("hour")["matched_lift"].mean()
    hourly["first_half_lift"] = hourly_measures(frame.loc[frame.index < HALF])["lift"]
    hourly["second_half_lift"] = hourly_measures(frame.loc[frame.index >= HALF])["lift"]
    hourly["pearson_magnitude"] = pd.Series({hour: group["prior_hour_abs"].corr(group["abs_move_bp"])
                                             for hour, group in frame.groupby("hour")})
    if hourly.isna().any().any() or hourly[["active_n", "inactive_n"]].sum().sum() != len(frame):
        raise ValueError("The 24-hour breakdown is incomplete")

    make_chart(hourly, threshold, len(frame))
    results = {
        "start_utc": START.isoformat(), "end_utc_exclusive": END.isoformat(),
        "timezone": "America/Chicago", "windows": len(frame), "weeks": weeks,
        "activity_threshold_bp": threshold, "next_move_threshold_bp": BIG_MOVE_BP,
        "hourly": hourly.rename_axis("hour_ct").reset_index().to_dict("records"),
    }
    (NOTES / "btc_hourly_volatility_last_year.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(hourly.round(4).to_string())
    print(f"Measured {len(frame):,} windows over {weeks} UTC week blocks.")


if __name__ == "__main__":
    main()
