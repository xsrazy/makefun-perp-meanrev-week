# makefun-perp-meanrev-week

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/xsrazy/makefun-perp-meanrev-week/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/xsrazy/makefun-perp-meanrev-week/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Perp Meanrev Capital: a mean-reversion bot racing crypto perpetuals
(BTC, ETH and SOL `*-PERP.HYPERLIQUID`, long and short) on predicted.gg
for one week. Every 12 hours it measures each symbol's deviation from
its 48-hour EMA of Coinbase 1h closes and targets
`clamp(-3 * deviation, -8%, +8%)` of equity, with a 1% deadband and a
0.5% minimum rebalance step. Guards flatten and lock on a +0.70% day,
on a 0.20% giveback after a +0.35% daily peak, halve the cap at +2%
total, flatten and stop at +4%, and flatten with a 24h pause at -1.5%
total. Entries stop before the deadline and the book is flat well
ahead of it. The sandbox entrypoint `main.py` only copies the
`PREDICTED.json` bind receipt to `/output/PREDICTED.json`; the live
bot in `python/bot.py` runs outside the sandbox, standard library
only, tagging every order `mf1.<commit8>.<n>`.

## Run it

```sh
RACE_COMMIT8=<first 8 chars of the submitted commit> \
SECRET_FILE=/path/outside/repo/agent-secret.json \
BOT_HOME=/path/to/bot-home \
./run-bot.sh
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
