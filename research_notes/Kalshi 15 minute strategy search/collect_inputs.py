"""Download public and checksum-verified inputs for a Kalshi paper strategy search."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from itertools import groupby
import json
from pathlib import Path
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pandas as pd


OUT = Path(__file__).resolve().parent
START = pd.Timestamp("2026-10-04T00:00:00Z")
END = pd.Timestamp("2026-12-02T00:00:00Z")
SERIES = "KXBTC15M"
KALSHI = "https://external-api.kalshi.com/trade-api/v2"
ARCHIVE = "https://data.binance.vision/data/spot"
LAGS = (5, 9, 12)
KALSHI_PACE = Lock()
next_kalshi_request = 0.0


def pace_kalshi(delay=0.65):
    global next_kalshi_request
    with KALSHI_PACE:
        when = max(monotonic(), next_kalshi_request)
        next_kalshi_request = when + delay
    sleep(max(0, when - monotonic()))


def read_url(url, **params):
    request = Request(url + ("?" + urlencode(params) if params else ""),
                      headers={"User-Agent": "Bitcoin public paper-strategy research", "Cache-Control": "no-cache"})
    for attempt in range(5):
        if url.startswith(KALSHI + "/"):
            pace_kalshi()
        try:
            with urlopen(request, timeout=20) as response:
                return response.read()
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
            retry = error.headers.get("Retry-After", "0")
            sleep(max(int(retry) if retry.isdecimal() else 0, 2 * (1 + attempt)))
        except (URLError, TimeoutError):
            if attempt == 4:
                raise
            sleep(1 + attempt)


def kalshi(path, **params):
    return json.loads(read_url(KALSHI + path, **params))


def binance_file(spec):
    mode, label = spec
    name = f"BTCUSDT-1m-{label}"
    url = f"{ARCHIVE}/{mode}/klines/BTCUSDT/1m/{name}.zip"
    archive = read_url(url)
    digest = read_url(url + ".CHECKSUM").decode().split()[0].lower()
    if digest != sha256(archive).hexdigest():
        raise ValueError(f"Checksum mismatch for {name}")
    with ZipFile(BytesIO(archive)) as source, source.open(name + ".csv") as stream:
        bars = pd.read_csv(stream, header=None, usecols=[0, 1, 2, 3, 4, 5])
    bars.columns = ["timestamp", "open", "high", "low", "close", "volume"]
    if pd.isna(pd.to_numeric(bars.iloc[0].timestamp, errors="coerce")):
        bars = bars.iloc[1:].copy()
    bars["timestamp"] = pd.to_datetime(pd.to_numeric(bars.timestamp), unit="us", utc=True)
    if not bars.timestamp.dt.strftime("%Y-%m" if mode == "monthly" else "%Y-%m-%d").eq(label).all():
        raise ValueError(f"Unexpected coverage for {name}")
    return bars, {"url": url, "sha256": digest, "bars": len(bars)}


def collect_bitcoin():
    jobs = [("monthly", "2026-10")]
    jobs += [("daily", day.strftime("%Y-%m-%d")) for day in pd.date_range("2026-11-01", "2026-12-01", freq="D")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        data = list(pool.map(binance_file, jobs))
    bars = pd.concat([frame for frame, _ in data], ignore_index=True).sort_values("timestamp")
    if bars.timestamp.duplicated().any() or not bars.timestamp.eq(bars.timestamp.dt.floor("min")).all():
        raise ValueError("The Bitcoin candle timestamps are invalid")
    bars.to_csv(OUT / "binance_btcusdt_1m.csv.gz", index=False)
    (OUT / "binance_minute_manifest.json").write_text(json.dumps([record for _, record in data], indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(bars):,} minute candles from {len(jobs)} Binance archives.", flush=True)


def unix(date):
    return int(pd.Timestamp(date).timestamp())


def markets_in_span():
    cursor = ""
    results = {}
    while True:
        page = kalshi("/markets", series_ticker=SERIES, min_close_ts=unix(START), max_close_ts=unix(END), limit=1000,
                      **({"cursor": cursor} if cursor else {}))
        for market in page["markets"]:
            opened, closes = unix(market["open_time"]), unix(market["close_time"])
            side = market.get("result")
            if not unix(START) <= opened < closes <= unix(END) or closes - opened != 900:
                continue
            if market.get("status") not in ("finalized", "settled") or side not in ("yes", "no"):
                continue
            if not market.get("floor_strike") or float(market["settlement_value_dollars"]) != int(side == "yes"):
                continue
            results[market["ticker"]] = {"ticker": market["ticker"], "open_ts": opened, "close_ts": closes,
                                         "strike": float(market["floor_strike"]), "target": int(side == "yes")}
        cursor = page.get("cursor") or ""
        if not cursor:
            break
    values = sorted(results.values(), key=lambda market: market["open_ts"])
    if len({row["open_ts"] for row in values}) != len(values):
        raise ValueError("More than one binary market for the same time window")
    return values


def extract_quotes(response, opened):
    return {str((bar["end_period_ts"] - opened) // 60): [
        bar.get("yes_bid", {}).get("close_dollars"), bar.get("yes_ask", {}).get("close_dollars")]
        for bar in response["candlesticks"] if (bar["end_period_ts"] - opened) in [lag * 60 for lag in LAGS]}


def batch_quotes(markets):
    opens = {market["ticker"]: market["open_ts"] for market in markets}
    response = kalshi("/markets/candlesticks", market_tickers=",".join(opens), start_ts=min(opens.values()) + 60,
                      end_ts=max(opens.values()) + 60 * max(LAGS), period_interval=1, include_latest_before_start="false")
    quotes = {row["market_ticker"]: extract_quotes(row, opens[row["market_ticker"]]) for row in response["markets"]}
    return [{**row, "quotes": quotes.get(row["ticker"], {})} for row in markets]


def collect_contracts():
    series = kalshi(f"/series/{SERIES}")["series"]
    if series["fee_type"] != "quadratic" or series["fee_multiplier"] != 1:
        raise ValueError("The saved replay expects the standard quadratic taker fee")
    markets = markets_in_span()
    print(f"Found {len(markets):,} official settlements.", flush=True)
    path = OUT / "contract_quotes.jsonl"
    previous = {row["ticker"] for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())} if path.exists() else set()
    groups = [list(batch) for _, batch in groupby([m for m in markets if m["ticker"] not in previous],
                                                   key=lambda market: market["open_ts"] // (6 * 3600))]
    count = len(previous)
    with path.open("a", encoding="utf-8") as stream, ThreadPoolExecutor(max_workers=2) as pool:
        for index, rows in enumerate(pool.map(batch_quotes, groups), 1):
            for row in rows:
                stream.write(json.dumps(row, allow_nan=False) + "\n")
            count += len(rows)
            if index % 25 == 0:
                stream.flush()
                print(f"Saved quote batches for {count:,} contracts.", flush=True)
    print(f"Processed quote requests for {count:,} contracts across {len(groups)} new batches.", flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("bitcoin", "kalshi"))
    args = parser.parse_args()
    (collect_bitcoin if args.source == "bitcoin" else collect_contracts)()


if __name__ == "__main__":
    main()
