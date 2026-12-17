# research/levels: bands and levels for the band backtests

The band strategy bought demand bands: the base candle of an impulse that
closed above a prior swing high, from that candle's low to its close. Its
backtests (`research/backtest/band.py` and the `band_*` experiments) use the
modules here:

| module | what it does |
|---|---|
| `zones.py` | demand and supply bands, and the trade plan for one coin (entry inside the band, stop under its low, target at the next supply band above) |
| `zone_pass.py` | one pass over the coins: the most recent tradeable band per coin, and the reason each other band was refused |
| `levels.py` | pivots and support/resistance levels measured in sigma of 4h returns; `zones.py` uses its pivot finder |
| `config.py` | the constants the code above reads |
| `universe.py` | the liquid-perp universe (top N by 24h volume) |
| `venue_client.py` | read-only Hyperliquid market data: no keys, no signing, no orders |

The research verdict on the bands is in the ledger: no edge (ledger #1-10,
#42 and #45-48), and an event study found that a band adds nothing over a
same-size hourly drop (`research/backtest/results/band_events/NOTES.md`).

The live scanner and labelling tools that sat beside these modules are not
part of this public copy.
