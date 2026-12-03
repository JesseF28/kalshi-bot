# Overnight live-quote shadow tests

This snapshot records the Droplet status at publication. Open the cloud dashboard for current progress.

**Running** · Dec 03 at 12:41:11 AM Central · 0 Kalshi windows sampled

These four rules were specified before collecting tonight’s quotes. Each hypothetical entry uses a public Kalshi top-of-book ask and displayed depth at minute nine, completed Binance candles as of minute eight, and a one-contract taker fee.
This screen uses its own research history. Orders are simulated in this report, and the Paper Book portfolio has its own ledger.

| Fixed rule | Simulated entries | Settled | After fees | 2¢ worse fill |
| --- | ---: | ---: | ---: | ---: |
| Volatility-adjusted quote gap | 0 | 0 | — | — |
| Taker pressure against price | 0 | 0 | — | — |
| Ether divergence near the strike | 0 | 0 | — | — |
| Quiet-to-active breakout | 0 | 0 | — | — |

One overnight sample provides preliminary observations. Results need more independent dates.

[Binance public market data](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)
