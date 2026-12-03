"""Verify public Binance USD-M BTCUSDT futures and premium-index archives."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pandas as pd


OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent / "Kalshi 15 minute strategy search"))
from collect_inputs import read_url


ARCHIVE = "https://data.binance.vision/data/futures/um"
FILES = (("monthly", "2026-10"), ("monthly", "2026-11"), ("daily", "2026-12-01"))
SERIES = {"klines": "perpetual_close", "premiumIndexKlines": "premium_close"}


def download(spec):
    kind, mode, label = spec
    name = f"BTCUSDT-1m-{label}"
    url = f"{ARCHIVE}/{mode}/{kind}/BTCUSDT/1m/{name}.zip"
    content = read_url(url)
    expected = read_url(url + ".CHECKSUM").decode().split()[0].lower()
    if sha256(content).hexdigest() != expected:
        raise ValueError(f"Checksum mismatch for {url}")
    with ZipFile(BytesIO(content)) as archive, archive.open(name + ".csv") as source:
        bars = pd.read_csv(source, header=None, usecols=[0, 4, 6], dtype=str)
    bars.columns = ["timestamp", SERIES[kind], "close_time"]
    if bars.iloc[0].timestamp in {"open_time", "Open time", "Open Time", "openTime"}:
        bars = bars.iloc[1:].copy()
    epochs = pd.to_numeric(bars.timestamp)
    unit = "us" if epochs.iloc[0] >= 10**15 else "ms"
    opens = pd.DatetimeIndex(pd.to_datetime(epochs, unit=unit, utc=True))
    actual_close = pd.DatetimeIndex(pd.to_datetime(pd.to_numeric(bars.close_time), unit=unit, utc=True))
    expected_close = opens + pd.Timedelta(minutes=1) - pd.Timedelta(1, unit=unit)
    first = pd.Timestamp(label, tz="UTC")
    end = first + (pd.offsets.MonthBegin() if mode == "monthly" else pd.Timedelta(days=1))
    expected_times = pd.date_range(first, end, freq="min", inclusive="left")
    if not opens.equals(expected_times) or not actual_close.equals(expected_close):
        raise ValueError(f"Nonstandard one-minute bar timestamps in {url}")
    values = pd.to_numeric(bars[SERIES[kind]])
    if values.isna().any() or (kind == "klines" and values.le(0).any()):
        raise ValueError(f"Invalid closing values in {url}")
    result = pd.Series(values.to_numpy(), index=opens, name=SERIES[kind])
    manifest = {"url": url, "sha256": expected, "bars": len(result), "epoch_unit": unit}
    return kind, result, manifest


def main():
    files = [(kind, *spec) for kind in SERIES for spec in FILES]
    with ThreadPoolExecutor(max_workers=4) as pool:
        downloads = list(pool.map(download, files))
    series = [pd.concat([bars for field, bars, _ in downloads if field == kind]) for kind in SERIES]
    aligned = pd.concat(series, axis=1, verify_integrity=True)
    if aligned.isna().any().any() or aligned.index.has_duplicates:
        raise ValueError("Futures and premium minutes must match")
    aligned.to_csv(OUT / "btc_perpetual_minutes.csv.gz", index_label="timestamp")
    manifest = [record for _, _, record in downloads]
    (OUT / "btc_perpetual_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(aligned):,} aligned futures and premium minutes from {len(manifest)} files.")


if __name__ == "__main__":
    main()
