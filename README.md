# Moss signals for Kalshi Bitcoin

Run a read-only snapshot of the active Kalshi Bitcoin 15-minute market (`KXBTC15M`). The script shows the contract ticker, settlement target when available, top-of-book Yes/No quotes, and Moss's directional bias and market regime. It uses public market data and needs no API keys.

## Run

Use Python 3.11 or newer from this repository's root.

```sh
python -m pip install -r requirements.txt
python kalshi_signal.py
```

The script prints one JSON snapshot. Run it again to refresh the order book or pick up the next contract. Quotes are in dollars per contract. A `null` quote means the book has no volume on that side of the quote.

## How the signal works

Moss uses its default signal weights, entry threshold, and v1 regime classifier on completed Kraken BTC/USD candles. The last candle in the calculation closes at the start of the active Kalshi window. `UP` and `DOWN` describe a directional bias in Bitcoin, and `NEUTRAL` means neither direction passed Moss's threshold.

Kalshi's contract settles using CF Benchmarks BRTI averages under the rules of the individual market. The Kraken candle close is the signal's input price, and the Kalshi target comes from the contract itself. [Kalshi crypto market rules](https://help.kalshi.com/en/articles/13823838-crypto-markets)

The signal, indicator, and regime modules in `core/` come from [Moss v1.0.28](https://github.com/moss-site/moss-trade-bot-skills/tree/7f986df2f971777d81fa09ce07d45b7d5cc97044/moss-trade-bot-factory/scripts/core). The upstream license is included in `MOSS-LICENSE`.
