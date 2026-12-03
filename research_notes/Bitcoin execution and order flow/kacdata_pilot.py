"""Download a small KacData execution sample without sharing a key in chat."""

from argparse import ArgumentParser
from datetime import UTC, date, datetime
from getpass import getpass
import json
import os
from pathlib import Path
from shutil import which
from subprocess import TimeoutExpired, run
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
CONTRACTS = ROOT.parent / "Kalshi 15 minute strategy search" / "contract_quotes.jsonl"
WORKSPACE = ROOT.parents[1]
APP = WORKSPACE / "kalshi-bot"
PROTECTED_KEY = (APP if APP.is_dir() else WORKSPACE) / ".paper-book" / "kacdata-api-key.dpapi"
HOST = "https://api.kacdata.com"
TYPES = ("l2", "trades")


def tickers_for(day, limit, requested=()):
    with CONTRACTS.open(encoding="utf-8") as stream:
        markets = {row["ticker"]: row["open_ts"] for row in map(json.loads, stream)
                   if datetime.fromtimestamp(row["open_ts"], UTC).date() == day}
    ordered = sorted(markets, key=markets.__getitem__)
    if not ordered:
        raise ValueError("No saved Kalshi tickers for this UTC date. Choose a day in the Oct–Dec quote archive.")
    if requested:
        selected = list(dict.fromkeys(requested))
        if any(ticker not in markets for ticker in selected):
            raise ValueError("Each requested ticker must be a saved Kalshi market that opened on the selected UTC date.")
        if len(selected) > limit:
            raise ValueError("The number of requested markets exceeds --limit.")
        return selected
    count = min(limit, len(ordered))
    return [ordered[index * len(ordered) // count] for index in range(count)]


def local_key():
    key = os.environ.get("KACDATA_API_KEY", "").strip()
    if key or os.name != "nt" or not PROTECTED_KEY.is_file():
        return key
    result = run([
        which("pwsh.exe") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "$ErrorActionPreference='Stop'; "
        "$savedKey = (Get-Content -Raw -LiteralPath $env:KACDATA_PROTECTED_KEY_PATH).Trim(); "
        "$protectedKey = ConvertTo-SecureString -String $savedKey; "
        "[Console]::Write([System.Net.NetworkCredential]::new('', $protectedKey).Password)",
    ], env={**os.environ, "KACDATA_PROTECTED_KEY_PATH": str(PROTECTED_KEY)},
        capture_output=True, text=True, timeout=10, check=False)
    if result.returncode != 0 or not result.stdout.strip():
        raise ValueError("Windows could not open the protected KacData key for this user.")
    return result.stdout.strip()


def download(path, url, key):
    if path.is_file():
        with path.open("rb") as stream:
            if stream.read(4) != b"PAR1":
                raise ValueError(f"Existing file has an invalid Parquet header: {path.name}")
        return "cached"
    request = Request(url)
    if key:
        request.add_unredirected_header("api_key", key)
    temporary = None
    try:
        with urlopen(request, timeout=30) as response, NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            header = response.read(4)
            if header != b"PAR1":
                raise ValueError(f"Expected a Parquet file for {path.name}.")
            stream.write(header)
            while chunk := response.read(1024 * 1024):
                stream.write(chunk)
        with temporary.open("rb") as stream:
            stream.seek(-4, os.SEEK_END)
            if stream.read(4) != b"PAR1":
                raise ValueError(f"Incomplete Parquet file: {path.name}")
        temporary.replace(path)
        return f"{path.stat().st_size:,} bytes"
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, help="Account download date (UTC). Omit to use public samples.")
    parser.add_argument("--limit", type=int, default=4, help="Maximum markets to download, two files per market")
    parser.add_argument("--ticker", action="append", default=[], help="Request a saved market explicitly; repeat for multiple markets")
    args = parser.parse_args()
    if not 1 <= args.limit <= 96:
        parser.error("--limit must be 1–96 markets")
    if args.ticker and not args.date:
        parser.error("--ticker requires --date")

    if args.date:
        try:
            tickers = tickers_for(args.date, args.limit, args.ticker)
        except ValueError as error:
            parser.error(str(error))
        directory = ROOT / "kacdata_pilot" / args.date.isoformat()
        date_path = args.date.strftime("%Y/%m/%d")
        jobs = [(f"{ticker}-{kind}.parquet", f"{HOST}/v1/kalshi/{kind}/{date_path}/{ticker}.parquet")
                for ticker in tickers for kind in TYPES]
        try:
            key = local_key()
        except (ValueError, OSError, TimeoutExpired) as error:
            parser.error(str(error))
        if not key:
            if not sys.stdin.isatty():
                parser.error("Set KACDATA_API_KEY locally or run from an interactive terminal for a hidden prompt.")
            key = getpass("KacData API key (hidden): ").strip()
            if not key:
                parser.error("A KacData key is required for account downloads.")
    else:
        directory = ROOT / "kacdata_pilot" / "public_samples"
        jobs = [(f"{kind}.parquet", f"{HOST}/examples/kalshi/{kind}") for kind in TYPES]
        key = None

    directory.mkdir(parents=True, exist_ok=True)
    print(f"Saving up to {len(jobs)} files in {directory}", flush=True)
    available = 0
    for name, url in jobs:
        try:
            print(f"{name}: {download(directory / name, url, key)}", flush=True)
            available += 1
        except HTTPError as error:
            if error.code == 404:
                print(f"{name}: no file available", flush=True)
                continue
            raise SystemExit(f"KacData returned HTTP {error.code} for {name}. Finished files are saved.") from None
        except (URLError, TimeoutError, ValueError) as error:
            raise SystemExit(f"Download stopped for {name}: {error}") from None
    if not available:
        raise SystemExit("KacData returned no files for this pilot.")


if __name__ == "__main__":
    main()
