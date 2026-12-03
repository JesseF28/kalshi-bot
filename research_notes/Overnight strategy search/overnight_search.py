"""Search historical BTC/Kalshi entry rules with a separate final evaluation period."""

import argparse
from datetime import UTC, datetime, timedelta
from math import gcd, prod
from pathlib import Path
from time import monotonic, time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import csv
import gzip
import json

import numpy as np


CENTRAL = ZoneInfo("America/Chicago")
SPLIT = int(datetime(2026, 11, 6, tzinfo=UTC).timestamp())
RESERVED = int(datetime(2026, 11, 16, tzinfo=UTC).timestamp())
MINUTE = 60
DAY = 86_400
LAGS = (5, 9, 12)
FRED = {
    "WTI oil": ("DCOILWTICO", 8, False),
    "VIX": ("VIXCLS", 3, False),
    "2-year yield": ("DGS2", 3, True),
    "Broad dollar": ("DTWEXBGS", 8, False),
}
FAMILIES = {
    "quote_repricing": ("Quote repricing", ("Fair gap ", "Quote move ", "Mid vs strike", "Ask asymmetry")),
    "volatility_transition": ("Volatility transitions", ("BTC return ", "BTC efficiency ", "Range sweep", "Wick pressure", "Acceleration")),
    "spot_perpetual_flow": ("Spot and perpetual pressure", ("Taker flow ", "Perpetual premium ", "Perpetual basis ", "Flow disagreement ")),
    "cross_asset": ("Cross-asset divergences", ("BTC minus ETH ", "ETH return ", "Gold-relative BTC ", "PAXG return ")),
    "macro_regime": ("Macro conditions", ("BTC return ", "Fair gap ", "Range sweep", "Flow disagreement ")),
}
PRICE_CAPS = (28, 34, 40, 46, 52, 58, 64, 70, 76)
SIGNAL_QUANTILES = (0, .25, .45, .60, .75, .85)
GATE_QUANTILES = (.15, .30, .50, .70, .85)


def atomic_text(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def cached_data(path, offline, build):
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    if offline:
        return []
    try:
        result = build()
        if result:
            atomic_text(path, json.dumps(result, separators=(",", ":")))
        return result
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"{path.stem} unavailable: {error}", flush=True)
        return []


def download(url):
    request = Request(url, headers={"User-Agent": "KalshiPaperResearch/1.0"})
    with urlopen(request, timeout=12) as response:
        return response.read().decode("utf-8-sig")


def fred_series(code, start, end):
    bounds = urlencode({"id": code, "cosd": start, "coed": end})
    raw = list(csv.DictReader(download("https://fred.stlouisfed.org/graph/fredgraph.csv?" + bounds).splitlines()))
    return [
        [int(datetime.fromisoformat(row.get("observation_date") or row["DATE"]).replace(tzinfo=UTC).timestamp()),
         float(row[code])]
        for row in raw if row.get(code) not in (None, "", ".")
    ]


def crypto_series(symbol, start, end):
    cursor = start
    points = []
    period = 15 * MINUTE
    while cursor < end:
        query = urlencode({"symbol": symbol, "interval": "15m", "startTime": cursor * 1000,
                           "endTime": end * 1000 - 1, "limit": 1000})
        response = json.loads(download("https://data-api.binance.vision/api/v3/klines?" + query))
        if not response:
            break
        points.extend([[int(row[6]) // 1000 + 1, float(row[4])] for row in response])
        next_cursor = int(response[-1][0]) // 1000 + period
        if next_cursor <= cursor:
            raise ValueError("Binance timestamps did not advance")
        cursor = next_cursor
    return points


def timestamp(text):
    return int(datetime.fromisoformat(text).timestamp())


def read_tape(path, columns):
    with gzip.open(path, "rt", encoding="utf-8-sig") as stream:
        rows = np.asarray([[timestamp(row["timestamp"]), *(float(row[field]) for field in columns)]
                           for row in csv.DictReader(stream)], dtype=np.float64)
    if not len(rows) or np.any(np.diff(rows[:, 0]) <= 0):
        raise ValueError(f"Empty or unordered tape: {path.name}")
    return rows


def window_values(values, ends, width):
    first = ends - width + 1
    return values[np.maximum(first, 0)[:, None] + np.arange(width)]


def last_value(tape, at, field):
    if not len(tape):
        return np.full(len(at), np.nan)
    idx = np.searchsorted(tape[:, 0], at, side="right") - 1
    result = np.full(len(at), np.nan)
    valid = (idx >= 0) & (at - tape[np.maximum(idx, 0), 0] < DAY * 12)
    result[valid] = tape[idx[valid], field]
    return result


def close_changes(tape, cut, periods, scale=10000):
    result = {}
    for minutes in periods:
        before = last_value(tape, cut - minutes * MINUTE, 1)
        after = last_value(tape, cut, 1)
        current_time = last_value(np.column_stack((tape, tape[:, 0])), cut, 2)
        old_time = last_value(np.column_stack((tape, tape[:, 0])), cut - minutes * MINUTE, 2)
        change = (after / before - 1) * scale
        change[(cut - current_time >= 15 * MINUTE) | (current_time - old_time != minutes * MINUTE)] = np.nan
        result[minutes] = change
    return result


def feature_data(notes, output, offline):
    prior = notes / "Kalshi 15 minute strategy search"
    with (prior / "contract_quotes.jsonl").open(encoding="utf-8") as stream:
        markets = sorted((json.loads(line) for line in stream), key=lambda row: row["open_ts"])
    if len({row["ticker"] for row in markets}) != len(markets):
        raise ValueError("Duplicate Kalshi contract")
    opens = np.asarray([row["open_ts"] for row in markets], dtype=np.int64)
    marks = np.asarray([row["strike"] for row in markets])
    outcome = np.asarray([row["target"] == 1 for row in markets])
    spot = read_tape(prior / "binance_btcusdt_1m.csv.gz", ("open", "high", "low", "close", "volume"))
    flow_root = notes / "Bitcoin execution and order flow"
    flow = read_tape(flow_root / "binance_btcusdt_spot_trade_volume_1m.csv.gz", ("volume", "taker_buy_volume"))
    perp = read_tape(flow_root / "btc_perpetual_minutes.csv.gz", ("perpetual_close", "premium_close"))
    if not np.array_equal(spot[:, 0], flow[:, 0]) or not np.array_equal(spot[:, 0], perp[:, 0]):
        raise ValueError("Spot, signed-volume and perpetual timestamps are misaligned")
    if np.any(np.diff(spot[:, 0]) != MINUTE):
        raise ValueError("Missing Binance BTC minute")
    macro_root = notes / "Bitcoin market catalysts backtest"
    with (macro_root / "macro_event_calendar.csv").open(encoding="utf-8-sig") as handle:
        macro = sorted(timestamp(row["release_utc"]) for row in csv.DictReader(handle))
    geo_rows = json.loads((macro_root / "geopolitical_events.json").read_text(encoding="utf-8"))
    geo = sorted(timestamp(row["timestamp_utc"]) for row in geo_rows)
    at_start = datetime.fromtimestamp(int(opens.min()), UTC)
    first = (at_start - timedelta(days=30)).date().isoformat()
    last = datetime.fromtimestamp(int(opens.max()), UTC).date().isoformat()
    daily = {}
    for name, (code, lag, absolute) in FRED.items():
        rows = cached_data(output / f"{code}.json", offline, lambda: fred_series(code, first, last))
        if len(rows) < 5:
            continue
        dates, values = np.asarray(sorted(rows)).T
        changes = np.diff(values) * 100 if absolute else (values[1:] / values[:-1] - 1) * 100
        daily[name] = np.column_stack((dates[1:] + lag * DAY, changes))
    crypto = {}
    earliest = int(opens.min()) - 3 * DAY
    latest = int(opens.max()) + 15 * MINUTE
    for name, symbol in (("ETH", "ETHUSDT"), ("PAXG", "PAXGUSDT")):
        rows = cached_data(output / f"{symbol}.json", offline, lambda: crypto_series(symbol, earliest, latest))
        if rows:
            crypto[name] = np.asarray(rows)

    quotes = {}
    for lag in LAGS:
        values = [row["quotes"].get(str(lag), [None, None]) for row in markets]
        quotes[lag] = np.asarray([[float(x) if x else np.nan for x in row] for row in values])
    features = {}
    for lag in LAGS:
        decision = opens + lag * MINUTE
        cutoff = decision - MINUTE
        last_minute = np.searchsorted(spot[:, 0], cutoff) - 1
        if not np.all(spot[last_minute, 0] == cutoff - MINUTE) or last_minute.min() < 240:
            raise ValueError("BTC tape does not cover a decision")
        close = spot[last_minute, 4]
        previous = np.searchsorted(spot[:, 0], opens) - 1
        previous_high = window_values(spot[:, 2], previous, 15).max(axis=1)
        previous_low = window_values(spot[:, 3], previous, 15).min(axis=1)
        early_high = window_values(spot[:, 2], last_minute, lag - 1).max(axis=1)
        early_low = window_values(spot[:, 3], last_minute, lag - 1).min(axis=1)
        swept_high = early_high >= previous_high * 1.0002
        swept_low = early_low <= previous_low * .9998
        back_inside = (close > previous_low) & (close < previous_high)
        bid, ask = quotes[lag].T
        midpoint = (ask + bid) / 2
        distance = (close / marks - 1) * 10000
        f = {"Strike distance bp": distance, "Quote spread cents": (ask - bid) * 100,
             "Midpoint confidence": np.abs(midpoint - .5) * 100,
             "Mid vs strike": (midpoint - .5) * np.sign(distance) * 100,
             "Ask asymmetry": (midpoint - .5) * 100,
             "Range sweep": np.where(back_inside & (swept_high != swept_low),
                                     swept_low.astype(float) - swept_high.astype(float), 0.),
             "Prior range location": (close - previous_low) / np.maximum(previous_high - previous_low, .01),
             "Wick pressure": (early_high + early_low - 2 * close) / np.maximum(early_high - early_low, .01),
             "Macro release within 90m": near_event(cutoff, macro, 90),
             "Macro release within 1d": near_event(cutoff, macro, 1440),
             "Geopolitical event within 1d": near_event(cutoff, geo, 1440)}
        returns = np.r_[0., np.diff(np.log(spot[:, 4]))] * 10000
        for width in (2, 4, 8, 15, 30, 60, 120, 240):
            f[f"BTC return {width}m"] = (close / spot[last_minute - width, 4] - 1) * 10000
            path = window_values(returns, last_minute, width)
            f[f"BTC efficiency {width}m"] = path.sum(axis=1) / np.maximum(np.abs(path).sum(axis=1), .01)
            f[f"BTC volatility {width}m"] = np.sqrt(np.mean(path ** 2, axis=1))
        f["Acceleration"] = f["BTC return 4m"] - f["BTC return 30m"] * (4/30)
        for width in (15, 30, 60, 120):
            expected = np.maximum(f[f"BTC volatility {width}m"] * np.sqrt(15 - lag), .01)
            for drift in (-.3, 0., .3):
                standardized = (distance + drift * f["BTC return 8m"]) / expected
                probability = 1 / (1 + np.exp(-1.7 * np.clip(standardized, -25, 25)))
                f[f"Fair gap {width}m drift {drift:+.1f}"] = (probability - midpoint) * 100
        for earlier in LAGS[:LAGS.index(lag)]:
            former = quotes[earlier].mean(axis=1)
            f[f"Quote move {earlier}m"] = (midpoint - former) * 100
            f[f"Quote move {earlier}m vs spot"] = (midpoint - former) * 100 - f["BTC return 4m"]
        for width in (3, 6, 12, 30, 60):
            base_volume = window_values(flow[:, 1], last_minute, width).sum(axis=1)
            buy_volume = window_values(flow[:, 2], last_minute, width).sum(axis=1)
            imbalance = 2 * buy_volume / np.maximum(base_volume, 1e-12) - 1
            basis = (perp[:, 1] / spot[:, 4] - 1) * 10000
            f[f"Taker flow {width}m"] = imbalance
            f[f"Flow disagreement {width}m"] = imbalance - np.tanh(f["BTC return 8m"] / 18)
            f[f"Perpetual premium {width}m"] = window_values(perp[:, 2], last_minute, width).mean(axis=1) * 10000
            f[f"Perpetual basis {width}m"] = window_values(basis, last_minute, width).mean(axis=1)
            f[f"Relative volume {width}m"] = base_volume / np.maximum(
                window_values(flow[:, 1], last_minute, 120).mean(axis=1) * width, 1e-12)
        for name, direction in (("ETH", "BTC minus ETH"), ("PAXG", "Gold-relative BTC")):
            if name in crypto:
                for width, change in close_changes(crypto[name], cutoff, (15, 30, 60, 120, 240)).items():
                    f[f"{name} return {width}m"] = change
                    f[f"{direction} {width}m"] = f[f"BTC return {width}m"] - change
        for name, values in daily.items():
            f[f"{name} lagged daily move"] = last_value(values, cutoff, 1)
        f["Chicago hour"] = np.array([datetime.fromtimestamp(int(t), CENTRAL).hour for t in decision])
        features[lag] = {"features": f, "quote": quotes[lag], "outcome": outcome, "opens": opens,
                         "eligible": np.isfinite(ask) & (bid > 0) & (bid <= ask) & (ask < 1)}

    metadata = {"contracts": len(markets), "external_daily_series": list(daily),
                "external_crypto_series": list(crypto),
                "macro_events_in_sample": sum(int(opens.min()) <= event <= int(opens.max()) for event in macro),
                "geopolitical_events_in_sample": sum(int(opens.min()) <= event <= int(opens.max()) for event in geo)}
    return features, metadata


def near_event(cutoff, events, minutes):
    events = np.asarray(events, dtype=np.int64)
    if not len(events):
        return np.zeros(len(cutoff))
    idx = np.searchsorted(events, cutoff, side="right") - 1
    return ((idx >= 0) & (cutoff - events[np.maximum(idx, 0)] <= minutes * MINUTE)).astype(float)


def net_units(win, ask):
    fee = (7 * ask * (10000 - ask) + 999999) // 1000000
    return 10000 * win.astype(np.int32) - ask - fee


class Rulespace:
    def __init__(self, family, lag, data, seed):
        self.family = family
        self.lag = lag
        self.data = data
        f = data["features"]
        training = (data["opens"] < SPLIT) & data["eligible"]
        shared_gates = data.setdefault("shared_gates", {})
        shared_signals = data.setdefault("shared_signals", {})
        self.gates = {"all": shared_gates.setdefault("all", np.ones(len(training), dtype=bool))}
        self.secondary = ["all"]
        first_names = [] if family == "macro_regime" else ["all"]
        for name, values in f.items():
            sparse_event = "within" in name
            macro = "lagged daily" in name or sparse_event
            if name == "Chicago hour":
                for hour in range(0, 24, 3):
                    label = f"Chicago {hour:02d}–{hour+3:02d}"
                    self.gates[label] = shared_gates.setdefault(label, (values >= hour) & (values < hour + 3))
                    self.secondary.append(label)
                continue
            if family == "macro_regime" and not macro:
                continue
            if sparse_event:
                if np.any(values):
                    self.gates[name] = shared_gates.setdefault(name, values > 0)
                    first_names.append(name)
                continue
            baseline = values[training & np.isfinite(values)]
            if not len(baseline) or np.min(baseline) == np.max(baseline):
                continue
            secondary = name.startswith(("Quote spread", "Midpoint confidence", "Relative volume 6m"))
            for threshold in np.unique(np.quantile(baseline, GATE_QUANTILES)):
                for operator, mask in ((">", values > threshold), ("<", values < threshold)):
                    label = f"{name} {operator} {threshold:.8g}"
                    self.gates[label] = shared_gates.setdefault(label, mask)
                    if secondary:
                        self.secondary.append(label)
                    else:
                        first_names.append(label)

        self.signals = {}
        bid, yes = data["quote"].T
        no = 1 - bid
        for name, values in f.items():
            if not name.startswith(FAMILIES[family][1]):
                continue
            absolute = np.abs(values)
            baseline = absolute[training & np.isfinite(values)]
            if len(baseline) < 30 or np.max(baseline) == 0:
                continue
            thresholds = sorted(set(np.quantile(baseline, SIGNAL_QUANTILES)))
            for sign in (1, -1):
                first_key = (name, sign, float(thresholds[0]))
                if first_key in shared_signals:
                    for threshold in thresholds:
                        key = (name, sign, float(threshold))
                        self.signals[key] = shared_signals[key]
                    continue
                ascending = values * sign > 0
                side_ask = np.where(ascending, yes, no)
                prices = np.nan_to_num(np.rint(side_ask * 10000), nan=0).astype(np.int32)
                won = ascending == data["outcome"]
                stressed = net_units(won, prices + 200)
                for threshold in thresholds:
                    key = (name, sign, float(threshold))
                    mask = data["eligible"] & np.isfinite(values) & (absolute > threshold) & (prices >= 500)
                    shared_signals[key] = self.signals[key] = (mask, prices, won, stressed)
        self.axes = [list(self.signals), first_names, self.secondary, PRICE_CAPS]
        self.total = prod(map(len, self.axes))
        self.offset = seed % max(self.total, 1)
        self.stride = 153_953 + seed * 2
        while self.total and gcd(self.stride, self.total) != 1:
            self.stride += 1
        opens = data["opens"]
        self.day = opens // DAY - opens.min() // DAY
        self.train = opens < SPLIT
        self.validation = (opens >= SPLIT) & (opens < RESERVED)
        self.reserved = opens >= RESERVED

    def spec(self, step):
        value = (self.offset + step * self.stride) % self.total
        chosen = []
        for axis in self.axes:
            value, digit = divmod(value, len(axis))
            chosen.append(axis[digit])
        return chosen

    def positions(self, spec):
        signal, first, second, cap = spec
        mask, prices, wins, stressed = self.signals[tuple(signal)]
        selected = mask & self.gates[first] & self.gates[second] & (prices <= cap * 100)
        return selected, prices, wins, stressed

    def screen(self, step):
        spec = self.spec(step)
        positions, _, _, stressed = self.positions(spec)
        take = positions & self.validation
        nval = int(take.sum())
        if nval < 24 or stressed[take].sum() <= 0 or len(np.unique(self.day[take])) < 5:
            return None
        train = positions & self.train
        ntrain = int(train.sum())
        if ntrain < 50 or stressed[train].sum() <= 0 or len(np.unique(self.day[train])) < 9:
            return None
        validation_edge = float(stressed[take].mean()) / 100
        training_edge = float(stressed[train].mean()) / 100
        score = min(training_edge, validation_edge) * (nval / (nval + 40))
        return {"family": self.family, "lag": self.lag, "spec": spec, "screen_score": score,
                "training_n": ntrain, "training_2c": training_edge,
                "validation_n": nval, "validation_2c": validation_edge}

    def evaluate(self, candidate, adjusted_alpha, seed):
        selected, prices, wins, stressed = self.positions(candidate["spec"])
        mask = selected & self.reserved
        day = self.day[mask]
        n = int(mask.sum())
        prices, wins, profit = prices[mask], wins[mask], stressed[mask]
        result = dict(candidate, reserved_n=n, reserved_days=len(np.unique(day)), passes=False)
        if not n:
            return result
        counts = np.bincount(day)
        pnl = np.bincount(day, weights=profit)
        paid = counts > 0
        counts, pnl = counts[paid], pnl[paid]
        best_day = int(pnl.argmax())
        reduced = float((pnl.sum() - pnl[best_day]) / (n - counts[best_day]) / 100) if n > counts[best_day] else None
        lower = None
        if len(counts) >= 2:
            generator = np.random.default_rng(seed)
            weights = generator.multinomial(len(counts), np.full(len(counts), 1 / len(counts)), size=6000)
            lower = float(np.quantile((weights @ pnl) / (weights @ counts) / 100, adjusted_alpha))
        result.update(reserved_win_rate=float(wins.mean()), reserved_at_ask=float(net_units(wins, prices).mean()) / 100,
                      reserved_1c=float(net_units(wins, prices + 100).mean()) / 100,
                      reserved_2c=float(profit.mean()) / 100, reserved_2c_without_best_day=reduced,
                      adjusted_day_bootstrap_lower=lower)
        result["passes"] = bool(n >= 30 and len(counts) >= 7 and reduced is not None and reduced > 0
                                and lower is not None and lower > 0 and result["reserved_2c"] > 0)
        return result


def publish(work, report, state, metadata, deadline, finalists=None):
    atomic_text(work / "checkpoint.json", json.dumps(state, indent=2))
    ends = datetime.fromtimestamp(deadline, CENTRAL).strftime("%b %d at %I:%M %p Central")
    now = datetime.now(CENTRAL).strftime("%b %d at %I:%M:%S %p Central")
    count = sum(state["counts"].values())
    rows = [
        "# Overnight Bitcoin strategy search", "",
        f"**{'Completed' if finalists is not None else 'Running'}** · {now} · {count:,} configurations tested", "",
        f"The search uses {metadata['contracts']:,} settled Kalshi 15-minute contracts and is scheduled through {ends}.",
        "Signals use completed Bitcoin candles before the entry quote at minute 5, 9, or 12.",
        "Every proposed trade uses the chosen side's historical ask, the official settlement result, and the modeled taker fee.",
        "The quote archive does not contain depth, so these results use one-contract fill proxies.", "",
        "## Data and test periods", "",
        "- October 4 to November 5 UTC trains gates and signals. November 6 to 15 selects the finalists. November 16 to December 1 is evaluated once after selection.",
        "- The later period was used in previous project research. A result here needs a fresh-date replay even if it passes the screen.",
        f"- Lagged daily context with usable observations: {', '.join(metadata['external_daily_series']) or 'none'}. WTI and dollar are delayed eight calendar days, VIX and yields three. Daily levels are historical series, with vintage revisions possible.",
        f"- Intraday outside BTC inputs: {', '.join(metadata['external_crypto_series']) or 'none'}. PAXG is a tokenized-gold proxy.",
        f"- {metadata['macro_events_in_sample']} timestamped macro releases and {metadata['geopolitical_events_in_sample']} timestamped geopolitical events in the contract archive. Event-specific results need enough independent dates.",
        "", "## Configurations tested", "",
        "| Family | Tested |", "| --- | ---: |",
    ]
    for family, (label, _) in FAMILIES.items():
        total = sum(value for key, value in state["counts"].items() if key.startswith(family + ":"))
        rows.append(f"| {label} | {total:,} |")
    if finalists is not None:
        rows += ["", "## Later-period results", "",
                 "| Finalist | Trades | At ask | 1¢ worse | 2¢ worse | 2¢ worse without best day |",
                 "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for result in finalists:
            signal = result["spec"][0][0]
            def format_cents(value):
                return f"{value:+.2f}¢" if value is not None else "—"
            figures = [format_cents(result.get(key)) for key in
                       ("reserved_at_ask", "reserved_1c", "reserved_2c", "reserved_2c_without_best_day")]
            rows.append(f"| {FAMILIES[result['family']][0]} · {signal} · +{result['lag']}m | "
                        f"{result['reserved_n']} | " + " | ".join(figures) + " |")
        passed = sum(result["passes"] for result in finalists)
        rows += ["", f"**{passed} of {len(finalists)} finalists passed** the later-period screen.",
                 "The screen requires 30 trades on at least seven dates, a positive average after 2¢ worse fills, a positive result without the best day, and a positive day-bootstrap lower bound adjusted across finalists."]
        atomic_text(work / "results.json", json.dumps({"metadata": metadata, "state": state, "finalists": finalists}, indent=2))
    rows += ["", "[Binance market data](https://github.com/binance/binance-public-data) · "
             "[Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)"]
    atomic_text(report, "\n".join(rows) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--until", required=True, type=datetime.fromisoformat)
    parser.add_argument("--max-rules", type=int, default=200_000_000)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.until.tzinfo is None or args.max_rules <= 0:
        parser.error("Specify a timezone-aware end time and a positive rule count")
    work, report = args.output, args.report
    work.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    if (work / "results.json").is_file():
        print("Search already completed.", flush=True)
        return
    deadline = args.until.timestamp()
    features, metadata = feature_data(args.workspace / "research_notes", work, args.offline)
    print(f"Loaded research inputs: {metadata}", flush=True)
    spaces = {f"{family}:{lag}": Rulespace(family, lag, data, 17 + idx * 19 + lag)
              for idx, family in enumerate(FAMILIES) for lag, data in features.items()}
    spaces = {key: space for key, space in spaces.items() if space.total}
    limits = {key: space.total for key, space in spaces.items()}
    configuration = {"deadline": deadline, "max_rules": args.max_rules, "limits": limits, "metadata": metadata}
    checkpoint = work / "checkpoint.json"
    state = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.is_file() else {
        "configuration": configuration, "counts": dict.fromkeys(spaces, 0), "best": {},
    }
    previous = state["configuration"]
    if {**previous, "max_rules": args.max_rules} != configuration or args.max_rules < previous["max_rules"]:
        raise ValueError("Input coverage or run configuration changed since the checkpoint")
    state["configuration"] = configuration
    tested = sum(state["counts"].values())
    publish(work, report, state, metadata, deadline)
    next_save = monotonic() + 45
    print(f"Running {len(spaces)} family and entry-time searches; {metadata}", flush=True)
    while tested < args.max_rules and time() < deadline:
        advanced = False
        for key, space in spaces.items():
            start = state["counts"][key]
            stop = min(start + 128, space.total, start + args.max_rules - tested)
            if stop <= start or time() >= deadline:
                continue
            advanced = True
            best = state["best"].get(space.family)
            for step in range(start, stop):
                candidate = space.screen(step)
                if candidate and (best is None or candidate["screen_score"] > best["screen_score"]):
                    best = candidate
            if best:
                state["best"][space.family] = best
            state["counts"][key] = stop
            tested += stop - start
        if monotonic() >= next_save:
            publish(work, report, state, metadata, deadline)
            print(f"Checkpoint: {tested:,} configurations", flush=True)
            next_save = monotonic() + 45
        if not advanced:
            break
    finalists = [
        spaces[f"{family}:{result['lag']}"].evaluate(result, .05 / max(len(state["best"]), 1), 915 + idx)
        for idx, (family, result) in enumerate(sorted(state["best"].items()))
    ]
    publish(work, report, state, metadata, deadline, finalists)
    print(f"Completed: {tested:,} configurations, {len(finalists)} finalists, "
          f"{sum(result['passes'] for result in finalists)} passed.", flush=True)


if __name__ == "__main__":
    main()
