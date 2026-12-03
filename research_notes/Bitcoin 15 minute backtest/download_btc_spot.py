"""Download checksum-verified Binance BTCUSDT 15-minute spot bars."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

import pandas as pd


BASE = "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/15m"
OUTPUT = Path(__file__).resolve().parent
MONTHS = pd.period_range("2021-04", "2026-10", freq="M")


def get(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=20) as response:
                return response.read()
        except (OSError, URLError):
            if attempt == 2:
                raise
            sleep(attempt + 1)


def load_month(month):
    file = f"BTCUSDT-15m-{month}.zip"
    url = f"{BASE}/{file}"
    raw = get(url)
    digest = get(f"{url}.CHECKSUM").decode().split()[0].lower()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {url}")
    with ZipFile(BytesIO(raw)) as archive:
        with archive.open(f"BTCUSDT-15m-{month}.csv") as csv:
            frame = pd.read_csv(csv, header=None, usecols=range(6))
    frame.columns = ["timestamp", "open", "high", "low", "close", "volume"]
    numeric = pd.to_numeric(frame["timestamp"], errors="coerce")
    if pd.isna(numeric.iloc[0]):
        frame = frame.iloc[1:].copy()
        numeric = pd.to_numeric(frame["timestamp"], errors="raise")
    unit = "us" if month.year >= 2025 else "ms"
    frame["timestamp"] = pd.to_datetime(numeric, unit=unit, utc=True)
    if not frame["timestamp"].dt.strftime("%Y-%m").eq(str(month)).all():
        raise ValueError(f"Unexpected timestamps in {url}")
    frame[frame.columns[1:]] = frame[frame.columns[1:]].apply(pd.to_numeric, errors="raise")
    return frame, {"month": str(month), "url": url, "sha256": digest, "bars": len(frame)}


def main():
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(load_month, MONTHS))
    frames, records = zip(*results)
    data = pd.concat(frames, ignore_index=True)
    data.to_csv(OUTPUT / "binance_btcusdt_spot_15m.csv.gz", index=False)
    (OUTPUT / "binance_archive_manifest.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Verified {len(records)} archives, {len(data):,} bars")


if __name__ == "__main__":
    main()
