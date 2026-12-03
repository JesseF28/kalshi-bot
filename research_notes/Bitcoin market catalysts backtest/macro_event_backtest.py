"""Compare BTCUSDT 15-minute event bars with nearby clock-matched bars."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
import json
from pathlib import Path
import re
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd


HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "Bitcoin 15 minute backtest" / "binance_btcusdt_spot_15m.csv.gz"
CALENDAR = HERE / "macro_event_calendar.csv"
EVENT_BARS = HERE / "macro_event_bars.csv"
RESULTS = HERE / "macro_event_results.json"
NY = "America/New_York"
START = "2021-04-01"
STOP = "2026-11-01"
FOMC_ARCHIVE = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
USMPD_URL = "https://www.frbsf.org/wp-content/uploads/USMPD.xlsx"
USMPD_FILE = HERE / "sf_fed_fomc_market_changes.xlsx"
CROSS_MARKET_BARS = HERE / "fomc_cross_market_bars.csv"
EVENT_ORDER = ("CPI", "Payrolls", "PPI", "FOMC statement", "FOMC press conference")
HORIZONS = {
    "preceding_15m": -15,
    "release_15m": 0,
    "next_15m": 15,
    "third_15m": 30,
}


def fetch(url):
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0",
        "Accept": "text/html,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    })
    with urlopen(request, timeout=25) as response:
        return response.read()


def stamp(date, clock):
    return pd.Timestamp(datetime.combine(date, clock), tz=NY)


def record(event_type, date, clock, source):
    return {
        "event_type": event_type,
        "release_et": stamp(date, clock).isoformat(),
        "release_utc": stamp(date, clock).tz_convert("UTC").isoformat(),
        "source": source,
    }


def read_bls_archive(event_type, path):
    url = f"https://www.bls.gov/bls/news-release/{path}.htm"
    archive = fetch(url).decode("utf-8")
    pattern = rf"(/news\.release/archives/{path}_(\d{{8}})\.htm)"
    matches = sorted(set(re.findall(pattern, archive, flags=re.IGNORECASE)))
    if len(matches) < 70:
        raise ValueError(f"Unexpectedly short release archive for {event_type}")
    events = []
    for relative_url, raw_date in matches:
        date = datetime.strptime(raw_date, "%m%d%Y").date()
        if START <= date.isoformat() < STOP:
            events.append(record(event_type, date, time(8, 30), urljoin(url, relative_url)))
    return events


def refresh_calendar():
    with ThreadPoolExecutor(max_workers=4) as pool:
        requests = [
            pool.submit(read_bls_archive, event, path)
            for event, path in (("CPI", "cpi"), ("Payrolls", "empsit"), ("PPI", "ppi"))
        ]
        fomc = fetch(FOMC_ARCHIVE).decode("utf-8")
        events = [row for request in requests for row in request.result()]

    statement_anchor = r'href="(/newsevents/pressreleases/monetary(\d{8})a\.htm)"[^>]*>\s*HTML\s*</a>'
    links = sorted(set(re.findall(statement_anchor, fomc)))
    for relative_url, raw_date in links:
        date = datetime.strptime(raw_date, "%Y%m%d").date()
        if START <= date.isoformat() < STOP:
            events.append(record("FOMC statement", date, time(14), urljoin(FOMC_ARCHIVE, relative_url)))
            events.append(record("FOMC press conference", date, time(14, 30), FOMC_ARCHIVE))
    calendar = pd.DataFrame(events).sort_values(["release_utc", "event_type"])
    if calendar.duplicated(["release_utc", "event_type"]).any():
        raise ValueError("Duplicate event in release calendar")
    calendar.to_csv(CALENDAR, index=False)


def bootstrap_ci(values, confidence=0.95):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return None
    draws = np.random.default_rng(20261202).choice(values, size=(10_000, len(values)))
    tail = (1 - confidence) / 2
    return np.quantile(draws.mean(axis=1), [tail, 1 - tail]).tolist()


def measure_events(calendar, bitcoin):
    calendar["release"] = pd.to_datetime(calendar["release_utc"], utc=True).dt.tz_convert(NY)
    event_days = set(calendar["release"].dt.date)
    values = []
    offsets = (-28, -21, -14, -7, 7, 14, 21, 28)
    for event in calendar.itertuples(index=False):
        release = event.release
        # Keep the same weekday and local clock across daylight-saving changes.
        controls = [release + pd.DateOffset(days=days) for days in offsets]
        controls = [date for date in controls if date.date() not in event_days]
        for horizon, minutes in HORIZONS.items():
            delta = pd.Timedelta(minutes=minutes)
            target = release + delta
            if target not in bitcoin.index:
                continue
            candidates = pd.DatetimeIndex([date + delta for date in controls]).tz_convert("UTC")
            comparison = bitcoin.reindex(candidates).dropna()
            if len(comparison) < 2:
                continue
            bar = bitcoin.loc[target]
            values.append({
                "event_type": event.event_type,
                "release_utc": event.release_utc,
                "release_et": event.release_et,
                "year": release.year,
                "horizon": horizon,
                "return_bp": bar["return_bp"],
                "abs_move_bp": abs(bar["return_bp"]),
                "volume_btc": bar["volume"],
                "control_abs_mean_bp": comparison["return_bp"].abs().mean(),
                "control_abs_50bp_share": (comparison["return_bp"].abs() >= 50).mean(),
                "control_volume_btc": comparison["volume"].mean(),
                "matched_controls": len(comparison),
            })
    return pd.DataFrame(values)


def window_summary(data):
    returns = data["return_bp"]
    magnitudes = data["abs_move_bp"]
    controls = data["control_abs_mean_bp"]
    return {
        "n": len(data),
        "signed_mean_bp": returns.mean(),
        "signed_mean_ci95_bp": bootstrap_ci(returns),
        "up_count": int((returns > 0).sum()),
        "zero_count": int((returns == 0).sum()),
        "abs_mean_bp": magnitudes.mean(),
        "abs_median_bp": magnitudes.median(),
        "control_abs_mean_bp": controls.mean(),
        "abs_ratio": magnitudes.mean() / controls.mean(),
        "paired_abs_lift_bp": (magnitudes - controls).mean(),
        "paired_abs_lift_ci95_bp": bootstrap_ci(magnitudes - controls),
        "abs_50bp_share": (magnitudes >= 50).mean(),
        "control_abs_50bp_share": data["control_abs_50bp_share"].mean(),
        "volume_ratio": data["volume_btc"].mean() / data["control_volume_btc"].mean(),
    }


def signed_rule_summary(direction, next_bar):
    active = direction.ne(0) & direction.notna() & next_bar.notna()
    pnl = direction[active] * next_bar[active]
    if pnl.empty:
        raise ValueError("No active samples for directional rule")
    return {
        "n": len(pnl),
        "wins": int((pnl > 0).sum()),
        "mean_bp": pnl.mean(),
        "ci95_bp": bootstrap_ci(pnl),
        "ci99_bp": bootstrap_ci(pnl, confidence=0.99),
        "net_2bp": pnl.mean() - 2,
        "net_5bp": pnl.mean() - 5,
        "gross_drop_best_bp": pnl.drop(pnl.idxmax()).mean() if len(pnl) > 1 else None,
    }


def split_events(data):
    return {
        "all": data,
        "earlier_2021_2024": data[data.year <= 2024],
        "holdout_2025_2026": data[data.year >= 2025],
        "2025": data[data.year == 2025],
        "2026_through_october": data[data.year == 2026],
    }


def summarize(events):
    grouped = {}
    for event in EVENT_ORDER:
        rows = events[events.event_type == event]
        grouped[event] = {}
        for split, data in split_events(rows).items():
            windows = {
                horizon: window_summary(data[data.horizon == horizon])
                for horizon in HORIZONS
            }
            realized = data.pivot(index="release_utc", columns="horizon", values="return_bp")
            direction = np.sign(realized["release_15m"])
            next_bar = realized["next_15m"]
            windows["follow_release_bar"] = signed_rule_summary(direction, next_bar)
            windows["fade_release_bar"] = signed_rule_summary(-direction, next_bar)
            if event == "FOMC statement":
                windows["buy_after_down_statement_bar"] = signed_rule_summary(
                    -direction.where(direction < 0), next_bar
                )
                windows["sell_after_up_statement_bar"] = signed_rule_summary(
                    -direction.where(direction > 0), next_bar
                )
            grouped[event][split] = windows
    return grouped


def fed_cross_market(calendar, bitcoin):
    markets = pd.read_excel(USMPD_FILE, sheet_name="Statements")
    market_times = pd.to_datetime(markets.pop("date_time")).dt.tz_localize(NY).dt.tz_convert("UTC")
    markets = markets.set_index(market_times)
    calendar_times = pd.DatetimeIndex(
        pd.to_datetime(calendar.loc[calendar.event_type.eq("FOMC statement"), "release_utc"], utc=True)
    )
    scheduled = markets.loc[markets.Unscheduled.eq(0)].index
    in_range = scheduled[(scheduled >= pd.Timestamp(START, tz="UTC")) & (scheduled < pd.Timestamp(STOP, tz="UTC"))]
    if set(calendar_times) != set(in_range):
        raise ValueError("Fed event-study workbook and scheduled FOMC calendar disagree")
    conferences = pd.read_excel(USMPD_FILE, sheet_name="Press Conferences", usecols=["date_time"])
    conferences_utc = pd.to_datetime(conferences.date_time).dt.tz_localize(NY).dt.tz_convert("UTC")
    if not set(calendar_times + pd.Timedelta(minutes=30)).issubset(set(conferences_utc)):
        raise ValueError("Fed event-study workbook and scheduled conference timestamps disagree")

    # USMPD's statement window ends at +20 minutes. Entry is at +30.
    panel = markets.loc[calendar_times, ["SPFUT", "DXY", "UST2Y"]].copy()
    panel["actual_window_bp"] = bitcoin["return_bp"].reindex(calendar_times + pd.Timedelta(minutes=30)).to_numpy()
    panel["year"] = panel.index.tz_convert(NY).year
    panel.to_csv(CROSS_MARKET_BARS, index_label="statement_utc")
    cross_results = {}
    for split, rows in split_events(panel).items():
        cross_results[split] = {
            "follow_sp500_futures": signed_rule_summary(np.sign(rows.SPFUT), rows.actual_window_bp),
            "fade_us_dollar": signed_rule_summary(-np.sign(rows.DXY), rows.actual_window_bp),
            "fade_2y_yield": signed_rule_summary(-np.sign(rows.UST2Y), rows.actual_window_bp),
        }
    return cross_results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-calendar", action="store_true")
    parser.add_argument("--fetch-fed-workbook", action="store_true")
    args = parser.parse_args()
    if args.refresh_calendar:
        refresh_calendar()
    if args.fetch_fed_workbook:
        USMPD_FILE.write_bytes(fetch(USMPD_URL))
    calendar = pd.read_csv(CALENDAR)
    bitcoin = pd.read_csv(DATA, usecols=["timestamp", "open", "close", "volume"])
    bitcoin = bitcoin.set_index(pd.to_datetime(bitcoin.pop("timestamp"), utc=True))
    if not bitcoin.index.is_unique or not bitcoin.index.is_monotonic_increasing:
        raise ValueError("Invalid Bitcoin bar index")
    bitcoin["return_bp"] = (bitcoin["close"] / bitcoin["open"] - 1) * 10_000
    event_bars = measure_events(calendar, bitcoin)
    event_bars.to_csv(EVENT_BARS, index=False)
    results = {
        "calendar_counts": calendar.groupby("event_type").size().to_dict(),
        "simultaneous_releases": calendar[calendar.duplicated("release_utc", keep=False)][
            ["event_type", "release_utc"]
        ].to_dict("records"),
        "event_results": summarize(event_bars),
        "cross_market_results": fed_cross_market(calendar, bitcoin),
    }
    RESULTS.write_text(json.dumps(results, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results["calendar_counts"]))


if __name__ == "__main__":
    main()
