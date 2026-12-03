"""Download and verify the ETHUSDT spot bars used in the BTC lead/lag check."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pandas as pd


NOTES = Path(__file__).resolve().parent
SOURCE = NOTES.parent / "Bitcoin 15 minute backtest" / "download_btc_spot.py"
SPEC = spec_from_file_location("binance_downloader", SOURCE)
UPSTREAM = module_from_spec(SPEC)
SPEC.loader.exec_module(UPSTREAM)
BASE = "https://data.binance.vision/data/spot/monthly/klines/ETHUSDT/15m"


def load_month(month):
    stem = f"ETHUSDT-15m-{month}"
    url = f"{BASE}/{stem}.zip"
    payload = UPSTREAM.get(url)
    digest = UPSTREAM.get(f"{url}.CHECKSUM").decode().split()[0].lower()
    if sha256(payload).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {url}")
    with ZipFile(BytesIO(payload)) as archive:
        with archive.open(f"{stem}.csv") as csv:
            bars = pd.read_csv(csv, header=None, usecols=[0, 1, 4])
    bars.columns = ["timestamp", "open", "close"]
    unit = "us" if month.year >= 2025 else "ms"
    bars["timestamp"] = pd.to_datetime(bars["timestamp"], unit=unit, utc=True)
    if not bars["timestamp"].dt.strftime("%Y-%m").eq(str(month)).all():
        raise ValueError(f"Unexpected timestamps in {url}")
    return bars, {"month": str(month), "url": url, "sha256": digest, "bars": len(bars)}


def main():
    with ThreadPoolExecutor(max_workers=8) as executor:
        frames, records = zip(*executor.map(load_month, UPSTREAM.MONTHS))
    data = pd.concat(frames, ignore_index=True)
    if data["timestamp"].duplicated().any():
        raise ValueError("Duplicate ETH timestamps")
    data.to_csv(NOTES / "binance_ethusdt_spot_15m.csv.gz", index=False)
    (NOTES / "eth_archive_manifest.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Verified {len(records)} ETH archives, {len(data):,} bars")


if __name__ == "__main__":
    main()
