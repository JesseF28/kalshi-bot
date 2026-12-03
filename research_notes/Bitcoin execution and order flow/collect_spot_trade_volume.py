"""Recover taker-buy base volume from the project's checksum-pinned Binance archives."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd


OUT = Path(__file__).resolve().parent
EARLIER = OUT.parent / "Kalshi 15 minute strategy search"
ARCHIVE = "https://data.binance.vision/data/spot/"


def load_archive(entry):
    url = entry["url"]
    if not url.startswith(ARCHIVE) or not url.endswith(".zip"):
        raise ValueError(f"Unexpected archive URL: {url}")
    with urlopen(url, timeout=30) as response:
        content = response.read()
    if sha256(content).hexdigest() != entry["sha256"]:
        raise ValueError(f"Manifest checksum mismatch: {url}")
    csv_name = Path(url.rsplit("/", 1)[-1]).with_suffix(".csv").name
    with ZipFile(BytesIO(content)) as archive, archive.open(csv_name) as stream:
        bars = pd.read_csv(stream, header=None, usecols=[0, 1, 2, 3, 4, 5, 9])
    bars.columns = ["timestamp", "open", "high", "low", "close", "volume", "taker_buy_volume"]
    if len(bars) != entry["bars"]:
        raise ValueError(f"Manifest row-count mismatch: {url}")
    bars["timestamp"] = pd.to_datetime(bars.timestamp, unit="us", utc=True)
    return bars


def main():
    manifest = json.loads((EARLIER / "binance_minute_manifest.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=6) as pool:
        bars = pd.concat(pool.map(load_archive, manifest), ignore_index=True).sort_values("timestamp")
    expected = pd.date_range("2026-10-01", "2026-12-02", inclusive="left", freq="min", tz="UTC")
    if not pd.DatetimeIndex(bars.timestamp).as_unit("us").equals(expected.as_unit("us")):
        raise ValueError("Binance archives must provide one complete UTC row per minute")
    prior = pd.read_csv(EARLIER / "binance_btcusdt_1m.csv.gz", parse_dates=["timestamp"])
    same_time = pd.DatetimeIndex(prior.timestamp).as_unit("us").equals(expected.as_unit("us"))
    prices_and_volume = prior.columns.drop("timestamp")
    if not same_time or not np.allclose(prior[prices_and_volume], bars[prices_and_volume], rtol=1e-12, atol=1e-10):
        raise ValueError("Recovered archive rows disagree with the project's cached OHLCV")
    values = bars[["volume", "taker_buy_volume"]]
    if (not np.isfinite(values).all().all() or (values < 0).any().any()
            or bars.taker_buy_volume.gt(bars.volume + 1e-10).any()):
        raise ValueError("Taker-buy quantities must be finite and between zero and total volume")
    bars[["timestamp", "close", "volume", "taker_buy_volume"]].to_csv(
        OUT / "binance_btcusdt_spot_trade_volume_1m.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
    )
    print(f"Verified {len(bars):,} minute bars against {len(manifest)} pinned archives and the existing OHLCV cache.")


if __name__ == "__main__":
    main()
