"""A deliberately timid sprinter for the Pump.fun 6h paper arena.

The honest summary of most memecoin trading is that the average participant
pays for the privilege: curve fees, transaction fees and slippage take a
bite out of every round trip, and the coins themselves mostly go to zero.
An earlier, busier version of this bot proved the point on the dev window —
thirty-five round trips, a 31% win rate, and a net loss once fees were
counted. Trading more did not help; it just gave the fees more chances.

So this version treats activity itself as the main risk and rations it:

* It only looks at coins in their first moments of life (at most 600 slots
  old) whose price has barely moved from where the curve opened (spot no
  higher than 125% of the birth price). If a coin has already pumped, the
  easy money — if there ever was any — belongs to somebody else.
* It demands a minimum size cap before entering, which is a rough proxy for
  "some real SOL has already shown up on this curve"; a coin nobody else
  will touch is usually a coin nobody else should touch either.
* Every stake is a flat 0.02 SOL. That is comfortably above the 0.01 SOL
  round-trip guardrail, small enough that a total wipeout on one coin is a
  rounding error against the 10 SOL bankroll, and identical every time so
  no single trade can dominate the result.
* Exits are mechanical: take profit at +25% over cost, cut the loss at
  -35%, and give up on anything still sitting there after 2000 slots.
  Memecoins that are going to move tend to move quickly; the rest is just
  capital parked in a melting ice cube.
* After 26 entries it stops opening new trades entirely and only manages
  exits. The guardrail asks for round trips on at least 20 distinct coins,
  so 26 attempts leave a little headroom for rejected orders while keeping
  the fee bill as small as the rules allow.

Everything is integer arithmetic on the reserves the harness reports, the
iteration order is insertion order, and nothing reads a clock or a random
source, so two runs over the same replay produce identical orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402  (vendor path must be set up first: the grader runs python3 -P)

LAMPORTS = makefun_bot.LAMPORTS_PER_SOL

# --- Entry filters -------------------------------------------------------
MAX_AGE_SLOTS = 600                 # only coins this young are candidates
MIN_CAP_LAMPORTS = 3 * LAMPORTS // 100   # size cap must reach 0.03 SOL
MAX_SPOT_PCT_OF_BIRTH = 125         # spot price at most 125% of birth price

# --- Position sizing and the activity budget -----------------------------
STAKE_LAMPORTS = LAMPORTS // 50     # flat 0.02 SOL per entry
MAX_ENTRIES = 26                    # then exits only, however tempting

# --- Exit rules ----------------------------------------------------------
TAKE_PROFIT_PCT = 125               # sell when spot value >= 125% of cost
STOP_LOSS_PCT = 65                  # sell when spot value <= 65% of cost
TIME_STOP_SLOTS = 2000              # sell anything held this long

# --- Slippage tolerance --------------------------------------------------
BUY_SLIPPAGE_BPS = 1500
SELL_SLIPPAGE_BPS = 3000

# Birth reserves per mint, captured on the CreateEvent: (virtual quote,
# virtual token). Coins first seen through a trade have no birth price and
# are never entered — without a reference price the "has it pumped yet?"
# question has no answer.
_birth = {}

# Mints we have already sent a buy for. One attempt per coin, ever: a
# rejected or losing first try is information, not an invitation to retry.
_attempted = set()

# First slot each currently held mint was seen in the account, for the
# time stop. Entries are dropped as soon as the position disappears.
_held_since = {}

# How many buy orders have been sent in total this run.
_entries_sent = 0


def _spot_within_birth(curve, birth):
    """True when the curve's spot price is at most 125% of its birth price.

    Prices are reserve ratios (virtual quote / virtual token), compared by
    cross-multiplication so everything stays in exact integers:
        vq_now / vt_now <= 125/100 * vq_birth / vt_birth
    """
    vq_birth, vt_birth = birth
    if vt_birth <= 0 or curve.virtual_token_reserves <= 0:
        return False
    left = curve.virtual_quote_reserves * vt_birth * 100
    right = MAX_SPOT_PCT_OF_BIRTH * vq_birth * curve.virtual_token_reserves
    return left <= right


def _spot_value_lamports(curve, token_amount):
    """What the position would be worth at the curve's current spot price.

    A real sell walks the curve down and pays fees, so this slightly
    overstates proceeds; for threshold decisions that bias is acceptable
    and it keeps the rule simple and deterministic.
    """
    if curve.virtual_token_reserves <= 0:
        return 0
    return token_amount * curve.virtual_quote_reserves // curve.virtual_token_reserves


def _exit_orders(state, budget):
    """Sell orders for positions that hit take-profit, stop-loss or time.

    ``budget`` is how many orders this batch may still carry. Positions are
    walked in account order; a mint already being sold (a sell still in
    flight) is left alone so we never stack duplicate exits.
    """
    selling = {p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"}
    orders = []
    for mint, holding in state.positions.items():
        if len(orders) >= budget:
            break
        if mint in selling:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            # A completed curve is closed by the harness itself; there is
            # nothing useful left for us to send.
            continue
        value = _spot_value_lamports(curve, holding.token_amount)
        cost = holding.cost_lamports
        held_for = state.slot - _held_since.get(mint, state.slot)
        take_profit = cost > 0 and value * 100 >= TAKE_PROFIT_PCT * cost
        stop_loss = cost > 0 and value * 100 <= STOP_LOSS_PCT * cost
        timed_out = held_for >= TIME_STOP_SLOTS
        if take_profit or stop_loss or timed_out:
            orders.append(
                {
                    "side": "sell",
                    "mint": mint,
                    "token_amount": holding.token_amount,
                    "max_slippage_bps": SELL_SLIPPAGE_BPS,
                }
            )
    return orders


def _entry_orders(state, batch, budget):
    """Buy orders for fresh coins passing every defensive filter.

    Candidates are considered in the order their events appear in the
    batch. Each filter is a reason to walk away, and walking away is the
    default: too old, too pumped, too thin, already tried, no free slot,
    not enough cash, or the lifetime entry budget is spent.
    """
    global _entries_sent
    if _entries_sent >= MAX_ENTRIES or budget <= 0:
        return []
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports()
    free_cash = state.free_cash_lamports()
    open_slots = caps["max_open_positions"] - state.committed_position_count()
    orders = []
    for event in batch["events"]:
        if len(orders) >= budget or _entries_sent >= MAX_ENTRIES:
            break
        mint = event["mint"]
        if mint in _attempted or mint in state.positions:
            continue
        birth = _birth.get(mint)
        curve = state.curves.get(mint)
        if birth is None or curve is None or curve.complete:
            continue
        if curve.created_slot is None or state.slot - curve.created_slot > MAX_AGE_SLOTS:
            continue
        if state.max_buy_lamports(mint) < MIN_CAP_LAMPORTS:
            continue
        if not _spot_within_birth(curve, birth):
            continue
        if open_slots <= 0 or free_cash < STAKE_LAMPORTS + tx_fee:
            continue
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": STAKE_LAMPORTS,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            }
        )
        _attempted.add(mint)
        _entries_sent += 1
        free_cash -= STAKE_LAMPORTS + tx_fee
        open_slots -= 1
    return orders


def on_batch(state, batch):
    """Decide this slot's orders: remember births, exit first, then enter.

    Exits go before entries so a batch never spends its order budget on a
    new coin while a position that should be closed waits another slot.
    """
    for event in batch["events"]:
        if event["event"] == "CreateEvent" and event["mint"] not in _birth:
            _birth[event["mint"]] = (
                int(event["virtual_quote_reserves"]),
                int(event["virtual_token_reserves"]),
            )

    # Keep the time-stop clock honest: stamp mints the first batch they
    # appear in the account, forget mints that have left it.
    for mint in list(_held_since):
        if mint not in state.positions:
            del _held_since[mint]
    for mint in state.positions:
        _held_since.setdefault(mint, state.slot)

    budget = state.hello["caps"]["max_orders_per_batch"]
    orders = _exit_orders(state, budget)
    orders += _entry_orders(state, batch, budget - len(orders))
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
