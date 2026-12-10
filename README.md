# The Timid Sprinter

A defensive paper-trading bot for the Pump.fun 6h sprint arena, written
after a busier first attempt taught an expensive lesson: on the dev window
it made thirty-five round trips, won about a third of them, and still lost
money once curve fees, transaction fees and slippage were counted. In a
market where most coins go to zero, activity is not a virtue — it is a
cost centre. This bot therefore rations its own trading as strictly as it
rations capital.

## How it trades

The bot watches every coin from its creation event and remembers the price
the bonding curve opened at. A coin only becomes a candidate while it is
still very young (at most 600 slots old), its spot price has barely moved
(no more than 125% of the birth price), and its size cap has reached at
least 0.03 SOL, which means some real money has already arrived on the
curve. Coins that have already pumped, coins nobody else will touch, and
coins the bot did not see being born are all left alone.

Every entry is a flat 0.02 SOL — above the 0.01 SOL round-trip guardrail,
small against the 10 SOL paper bankroll, and identical every time so no
single trade can dominate the outcome. Exits are mechanical and checked
before entries on every batch: sell everything at +25% over cost, cut at
-35%, and abandon anything still held after 2000 slots, because a
memecoin that was going to move usually has by then.

The most important rule is the budget: after 26 entries the bot stops
opening new trades for the rest of the sprint and only manages exits. The
guardrail needs round trips on at least 20 distinct coins, so 26 attempts
leave headroom for rejected orders while keeping the total fee bill close
to the minimum the rules allow. One attempt per coin, ever — a failed or
losing first try is information, not an invitation to double down.

## Parameters at a glance

| Knob | Value | Why |
| --- | --- | --- |
| Maximum coin age | 600 slots | only the opening moments are considered |
| Minimum size cap | 0.03 SOL | proof that real SOL already arrived |
| Maximum spot vs birth | 125% | refuse to chase a pump already under way |
| Stake | 0.02 SOL flat | clears the guardrail, caps single-coin damage |
| Take profit / stop loss | +25% / -35% of cost | bank small wins, cut the melting ones |
| Time stop | 2000 slots | stale positions are just parked capital |
| Lifetime entry budget | 26 | guardrail headroom, minimum fee bill |
| Slippage tolerance | 1500 bps buy, 3000 bps sell | exits matter more than entries |

## Determinism

All decisions are integer arithmetic on the reserves the harness reports,
iteration follows insertion order, and nothing reads a clock, the
environment, or a random source. Two runs over the same replay produce
byte-identical orders. The house SDK shim is vendored under `vendor/` so
the bot runs standalone exactly as the grader invokes it.

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81/tryaomembe-source/pump2-akun2/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81/tryaomembe-source/pump2-akun2/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81)
