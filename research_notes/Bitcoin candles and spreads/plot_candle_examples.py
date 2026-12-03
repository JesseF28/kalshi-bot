"""Plot the first later-sample example of each frozen Bitcoin candle pattern."""

from pathlib import Path
from zoneinfo import ZoneInfo

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
import pandas as pd

from candle_pattern_replay import candle_data, PATTERNS


HERE = Path(__file__).resolve().parent
CHICAGO = ZoneInfo("America/Chicago")
UP = "#0b766e"
DOWN = "#ac404a"
INK = "#202c3f"
MUTED = "#506075"
BLUE = "#345aba"
SURFACE = "#f4f7fc"


def draw_candle(axis, x, width, row):
    opened, high, low, closed = (float(row[key]) for key in ("open", "high", "low", "close"))
    color = UP if closed >= opened else DOWN
    axis.vlines(x, low, high, color=color, lw=1.25, zorder=3)
    if abs(closed - opened) > .03:
        axis.add_patch(Rectangle((x - width / 2, min(opened, closed)), width, abs(closed - opened),
                                 facecolor=color, edgecolor=color, lw=.6, zorder=3))
    else:
        axis.hlines(closed, x-width/2, x+width/2, lw=1.4, color=color, zorder=3)


def panel(axis, row, candles):
    start = row.start
    past = candles.loc[start - pd.Timedelta(minutes=30):start - pd.Timedelta(minutes=1)]
    prior = past.resample("15min").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
    during = candles.loc[start:start + pd.Timedelta(minutes=14)]
    feature = int((row.feature_end - start).total_seconds() / 60)
    prices = pd.concat([prior, during])
    lower, upper = prices.low.min(), prices.high.max()
    padding = max((upper-lower)*.12, 4)
    axis.set_ylim(lower-padding, upper+padding)
    axis.axvspan(0, feature, color="#d9f0ec", alpha=.8, zorder=0)
    axis.axvspan(feature, 15, color="#ebeff5", alpha=.48, zorder=0)
    for x, (_, bar) in zip((-22.5, -7.5), prior.iterrows(), strict=True):
        draw_candle(axis, x, 7.2, bar)
    for minute, (_, bar) in enumerate(during.iterrows()):
        draw_candle(axis, minute+.5, .60, bar)
    if row.pattern in ("Inside bar breakout", "Failed range sweep"):
        for barrier in (prior.iloc[-1].high, prior.iloc[-1].low):
            axis.axhline(barrier, color="#a37c45", lw=1, ls=(0, (3, 3)), alpha=.8, zorder=1)
    axis.axvline(0, color=INK, lw=1.0, alpha=.55)
    axis.axvline(row.lag, color=BLUE, lw=1.65, ls=(0, (4, 2)))
    axis.set_xlim(-30, 15)
    axis.set_xticks([-30, -15, 0, 5, 10, 15], ["−30", "−15", "0", "+5", "+10", "+15"])
    axis.tick_params(axis="both", length=0, labelcolor=MUTED, labelsize=9)
    axis.grid(axis="y", color="#dbe3ef", alpha=.8, lw=.75)
    for spine in axis.spines.values():
        spine.set_visible(False)
    local = start.tz_convert(CHICAGO).strftime("%b %d at %I:%M %p").replace(" at 0", " at ")
    axis.set_title(row.pattern, loc="left", color=INK, fontsize=13, fontweight="bold", pad=25)
    outcome = "hit" if row.win else "miss"
    net_cents = row.net / 100
    axis.text(0, 1.025, f"{local} CT  ·  {row.side} at {row.price / 100:g}¢  ·  {outcome}  ·  {net_cents:+.2f}¢ after fee",
              transform=axis.transAxes, fontsize=9, color=MUTED, ha="left", va="bottom")


def main():
    data = pd.read_csv(HERE / "candle_pattern_holdout_trades.csv", parse_dates=["start", "feature_end", "quote_at"])
    tape = candle_data()
    figure, grid = plt.subplots(2, 2, figsize=(13.4, 8.2), facecolor=SURFACE)
    for axis, name in zip(grid.flat, PATTERNS[:-1], strict=True):
        axis.set_facecolor("white")
        subset = data.loc[data.pattern.eq(name)].sort_values("start")
        if subset.empty:
            axis.text(.5, .5, "No eligible holdout entries", transform=axis.transAxes, ha="center", va="center")
            continue
        panel(axis, next(subset.itertuples(index=False)), tape)
    figure.subplots_adjust(left=.09, right=.965, top=.77, bottom=.12, hspace=.53, wspace=.24)
    figure.text(.09, .938, "Four candlestick rules on actual Bitcoin charts", fontsize=23, fontweight="bold", color=INK)
    figure.text(.09, .896, "First chronological holdout trigger for each rule · Binance BTCUSDT candles · Kalshi outcomes and historical quotes",
                fontsize=10.5, color=MUTED)
    legend = [Line2D([0],[0], color=INK, alpha=.55, lw=1.5, label="Contract opens"),
              Line2D([0],[0], color=BLUE, ls="--", lw=1.5, label="Kalshi entry quote"),
              Rectangle((0,0),1,1, facecolor="#d9f0ec", edgecolor="none", label="Eligible early-window candles")]
    figure.legend(handles=legend, loc="upper left", bbox_to_anchor=(.083, .882), frameon=False, ncol=3, fontsize=9,
                  labelcolor=MUTED)
    figure.text(.09, .052, "Minutes from contract open  ·  Two 15-minute pre-open candles and one-minute candles during the contract  ·  Prices in USDT",
                fontsize=9.4, color=MUTED)
    figure.savefig(HERE / "candle_pattern_examples.png", dpi=155, facecolor=figure.get_facecolor())
    plt.close(figure)


if __name__ == "__main__":
    main()
