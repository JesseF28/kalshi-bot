"""Local paper trading worker and durable simulated Kalshi portfolio."""

from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
import json
from pathlib import Path
import sqlite3
import sys
from time import monotonic, sleep
from urllib.error import URLError
from uuid import uuid4
from zoneinfo import ZoneInfo

from kalshi_signal import BTC_TICKER, active_market, settlement, snapshot
from forward_signals import FED, FORWARD_SIGNALS, SWEEP, fed_window_opens, forward_quote, forward_side


BOOK_PATH = Path(__file__).resolve().parent / ".paper-book" / "ledger.sqlite3"
SCALE = 10_000
STARTING_CASH = 10_000 * SCALE
LEASE_SECONDS = 120
POLL_SECONDS = 5
CHICAGO = ZoneInfo("America/Chicago")
SIGNALS = {"moss", "momentum", "reversal", "always_yes", "always_no"} | FORWARD_SIGNALS
SCHEMA = ("""
CREATE TABLE IF NOT EXISTS worker (
    id INTEGER PRIMARY KEY CHECK (id = 1), owner TEXT NOT NULL,
    heartbeat TEXT NOT NULL, strategy_json TEXT NOT NULL, message TEXT NOT NULL
)
""", """
CREATE TABLE IF NOT EXISTS decisions (
    ticker TEXT NOT NULL, observed TEXT NOT NULL,
    strategy TEXT NOT NULL, explanation TEXT NOT NULL, PRIMARY KEY (ticker, strategy)
)
""", """
CREATE TABLE IF NOT EXISTS trades (
    ticker TEXT NOT NULL, strategy TEXT NOT NULL,
    strategy_json TEXT NOT NULL, side TEXT NOT NULL CHECK (side IN ('yes', 'no')),
    contracts INTEGER NOT NULL CHECK (contracts > 0), quote_size TEXT NOT NULL,
    ask INTEGER NOT NULL, fill INTEGER NOT NULL, fee INTEGER NOT NULL, debit INTEGER NOT NULL,
    opened TEXT NOT NULL, observed TEXT NOT NULL, closes TEXT NOT NULL,
    settled TEXT, outcome TEXT, payout INTEGER,
    PRIMARY KEY (ticker, strategy), FOREIGN KEY (ticker, strategy) REFERENCES decisions(ticker, strategy),
    CHECK ((settled IS NULL AND outcome IS NULL AND payout IS NULL) OR
           (settled IS NOT NULL AND outcome IN ('yes', 'no') AND payout >= 0))
)
""")


def time_text(now=None):
    return (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="milliseconds")


@contextmanager
def ledger(path=BOOK_PATH, *, create=False):
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path.as_uri() + ("?mode=rwc" if create else "?mode=ro"), uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        if create:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            initialize_ledger(connection)
        yield connection
    finally:
        connection.close()


@contextmanager
def write_transaction(connection):
    connection.execute("BEGIN IMMEDIATE")
    with connection:
        yield


def initialize_ledger(connection):
    with write_transaction(connection):
        columns = connection.execute("PRAGMA table_info(decisions)").fetchall()
        legacy = bool(columns and sum(bool(column["pk"]) for column in columns) == 1)
        if legacy:
            connection.execute("ALTER TABLE trades RENAME TO old_trades")
            connection.execute("ALTER TABLE decisions RENAME TO old_decisions")
        for statement in SCHEMA:
            connection.execute(statement)
        if legacy:
            connection.execute("INSERT INTO decisions SELECT * FROM old_decisions")
            connection.execute("INSERT INTO trades SELECT * FROM old_trades")
            connection.execute("DROP TABLE old_trades")
            connection.execute("DROP TABLE old_decisions")


def decimal_value(raw, label):
    try:
        result = Decimal(str(raw))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{label} must be a finite number.") from error
    if not result.is_finite():
        raise ValueError(f"{label} must be a finite number.")
    return result


def to_units(value):
    return int((value * SCALE).to_integral_value(rounding=ROUND_FLOOR))


def load_strategy(path):
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("The strategy file must contain a JSON object.")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 100:
        raise ValueError("Set a strategy name of at most 100 characters.")
    signal = raw.get("signal")
    if not isinstance(signal, str) or signal not in SIGNALS:
        raise ValueError(f"Select a supported signal: {', '.join(sorted(SIGNALS))}.")
    for key, low, high in (("entry_minute", 0, 14), ("max_contracts", 1, 100_000)):
        if type(raw.get(key)) is not int or not low <= raw[key] <= high:
            raise ValueError(f"Set {key} to a whole number from {low} through {high}.")
    limits = {}
    for key, minimum, maximum in (
        ("min_ask_dollars", Decimal(".0001"), Decimal(".9999")),
        ("max_ask_dollars", Decimal(".0001"), Decimal(".9999")),
        ("max_entry_dollars", Decimal(".01"), Decimal("10000")),
        ("max_open_exposure_dollars", Decimal(".01"), Decimal("10000")),
        ("min_activity_bp", Decimal(0), Decimal("10000")),
        ("slippage_cents", Decimal(0), Decimal(99)),
        ("taker_fee_multiplier", Decimal(0), Decimal(100)),
    ):
        optional = {"min_activity_bp": 0, "slippage_cents": 0, "taker_fee_multiplier": 1, "min_ask_dollars": ".0001"}
        value = decimal_value(raw.get(key, optional.get(key)), key)
        if not minimum <= value <= maximum:
            raise ValueError(f"Set {key} between {minimum} and {maximum}.")
        limits[key] = str(value)
    hours = raw.get("hours_ct", list(range(24)))
    if not isinstance(hours, list) or not hours or any(type(hour) is not int or not 0 <= hour < 24 for hour in hours):
        raise ValueError("Set hours_ct to a non-empty list of Central Time clock hours.")
    if Decimal(limits["min_ask_dollars"]) > Decimal(limits["max_ask_dollars"]):
        raise ValueError("The minimum ask exceeds the maximum ask.")
    schedule = {}
    if signal == FED:
        release_times = raw.get("release_times")
        if not isinstance(release_times, list) or not release_times or any(not isinstance(at, str) for at in release_times):
            raise ValueError("The Fed strategy needs scheduled release timestamps.")
        releases = [datetime.fromisoformat(at) for at in release_times]
        if any(at.tzinfo is None or at.minute or at.second or at.microsecond for at in releases):
            raise ValueError("Each Fed release needs a time zone and a whole-hour time.")
        schedule["release_times"] = sorted({at.astimezone(UTC).isoformat() for at in releases})
    if signal in FORWARD_SIGNALS and Decimal(limits["min_activity_bp"]) != 0:
        raise ValueError("These strategies use Binance and do not use the Kraken activity filter.")
    if signal == SWEEP and raw["entry_minute"] <= 1:
        raise ValueError("The failed-breakout strategy needs completed candles within the window.")
    sizing = {}
    if "size_down_spread_cents" in raw or "wide_quote_contracts" in raw:
        spread = decimal_value(raw.get("size_down_spread_cents"), "size_down_spread_cents")
        wide_size = raw.get("wide_quote_contracts")
        if not 0 <= spread < 100 or type(wide_size) is not int or not 1 <= wide_size <= raw["max_contracts"]:
            raise ValueError("Set a valid spread threshold and a wide-quote size between one and the maximum contracts.")
        sizing = {"size_down_spread_cents": str(spread), "wide_quote_contracts": wide_size}
    return {"name": name.strip(), "signal": signal, "entry_minute": raw["entry_minute"],
            "max_contracts": raw["max_contracts"], "hours_ct": sorted(set(hours)), **limits, **schedule, **sizing}


def worker_active(worker, now):
    return bool(worker and worker["owner"] and
                (now - datetime.fromisoformat(worker["heartbeat"])).total_seconds() <= LEASE_SECONDS)


def claim_worker(connection, owner, strategy, now):
    with write_transaction(connection):
        existing = connection.execute("SELECT * FROM worker WHERE id = 1").fetchone()
        if worker_active(existing, now):
            raise RuntimeError("A paper worker already holds the portfolio lease.")
        connection.execute("INSERT OR REPLACE INTO worker VALUES (1, ?, ?, ?, ?)",
                           (owner, time_text(now), json.dumps(strategy, sort_keys=True), "Starting paper worker."))


def heartbeat(connection, owner, message, *, release=False):
    with connection:
        changed = connection.execute("UPDATE worker SET owner = ?, heartbeat = ?, message = ? WHERE owner = ?",
                                     ("" if release else owner, time_text(), message, owner)).rowcount
    if changed != 1:
        raise RuntimeError("The paper worker no longer holds the portfolio lease.")


def balances(connection):
    debit, payouts, open_cost, realized = connection.execute("""
        SELECT COALESCE(SUM(debit), 0), COALESCE(SUM(payout), 0),
               COALESCE(SUM(CASE WHEN settled IS NULL THEN debit END), 0),
               COALESCE(SUM(payout - debit), 0) FROM trades
    """).fetchone()
    return STARTING_CASH - debit + payouts, open_cost, realized


def order_cost(fill_units, quantity, multiplier):
    price = Decimal(fill_units) / SCALE
    fee = Decimal(".07") * multiplier * quantity * price * (1 - price) * SCALE
    fee_units = int(fee.to_integral_value(rounding=ROUND_CEILING))
    return quantity * fill_units + fee_units, fee_units


def affordable_size(fill, maximum, budget, multiplier):
    low, high = 0, maximum
    while low < high:
        middle = (low + high + 1) // 2
        if order_cost(fill, middle, multiplier)[0] <= budget:
            low = middle
        else:
            high = middle - 1
    return low


def position_side(quote, signal):
    if signal in FORWARD_SIGNALS:
        return quote["forward_side"]
    if signal == "moss":
        return {"UP": "yes", "DOWN": "no"}.get(quote["moss_bias"])
    if signal.startswith("always_"):
        return signal.removeprefix("always_")
    change = quote["kraken_prior_bar_bp"]
    if signal == "reversal":
        change = -change
    return "yes" if change > 0 else "no" if change < 0 else None


def quote_candidate(quote, strategy, now):
    opened = datetime.fromisoformat(quote["window_open_utc"])
    observed = datetime.fromisoformat(quote["observed_at_utc"])
    closes = datetime.fromisoformat(quote["window_close_utc"])
    age = (now - observed).total_seconds()
    delay = (observed - opened).total_seconds() / 60
    if not BTC_TICKER.fullmatch(quote["market_ticker"]) or not (0 <= age <= 15 and observed <= now < closes):
        return None, "Quote was stale or contract was closed."
    if not strategy["entry_minute"] <= delay < strategy["entry_minute"] + 1:
        return None, "Quote fell outside the configured entry minute."
    if opened.astimezone(CHICAGO).hour not in strategy["hours_ct"]:
        return None, "Contract opened outside the configured Central Time hours."
    specialized = strategy["signal"] in FORWARD_SIGNALS
    if not specialized and quote["kraken_prior_hour_abs_bp"] < float(strategy["min_activity_bp"]):
        return None, "The prior hour fell below the activity threshold."
    side = position_side(quote, strategy["signal"])
    if side is None:
        if strategy["signal"] == SWEEP:
            return None, "No one-sided breakout returned inside the preceding candle's range."
        return None, "The configured signal was neutral."
    ask = quote.get(f"{side}_ask_dollars")
    visible = quote.get(f"{side}_ask_contracts")
    if ask is None or visible is None:
        return None, "No displayed ask with size for the chosen side."
    ask = decimal_value(ask, "ask")
    visible = decimal_value(visible, "displayed size")
    bid_raw = quote.get(f"{side}_bid_dollars")
    bid = decimal_value(bid_raw, "bid") if bid_raw is not None else None
    if bid is not None and bid > ask:
        return None, "Displayed bid exceeded the ask."
    fill = ask + Decimal(strategy["slippage_cents"]) / 100
    cap = Decimal(strategy["max_ask_dollars"])
    if not Decimal(strategy.get("min_ask_dollars", ".0001")) <= ask <= cap or not (ask <= fill < 1):
        return None, "Displayed ask or modeled fill was outside the entry price limits."
    if not specialized and fill > cap:
        return None, "Modeled price exceeded the maximum entry price."
    if visible < 1:
        return None, "Displayed size was less than one whole contract."
    fill_units = int((fill * SCALE).to_integral_value(rounding=ROUND_CEILING))
    if fill_units >= SCALE or (not specialized and fill_units > to_units(cap)):
        return None, "Rounded modeled price exceeded the maximum entry price."
    spread_cents = (ask - bid) * 100 if bid is not None and bid > 0 else None
    return (side, to_units(ask), fill_units, visible, spread_cents), None


def record_decision(connection, quote, strategy, owner, now):
    ticker = quote["market_ticker"]
    match, reason = quote_candidate(quote, strategy, now)
    if not BTC_TICKER.fullmatch(ticker):
        raise ValueError("Unexpected market ticker in the paper quote.")
    with write_transaction(connection):
        if not connection.execute("SELECT 1 FROM worker WHERE owner = ?", (owner,)).fetchone():
            raise RuntimeError("The paper worker no longer holds the portfolio lease.")
        if connection.execute("SELECT 1 FROM decisions WHERE ticker = ? AND strategy = ?",
                              (ticker, strategy["name"])).fetchone():
            return "This contract has already been evaluated."
        quantity = 0
        if match:
            side, ask, fill, depth, spread_cents = match
            cash, open_cost, _ = balances(connection)
            budget = min(cash, to_units(Decimal(strategy["max_entry_dollars"])),
                         to_units(Decimal(strategy["max_open_exposure_dollars"])) - open_cost)
            multiplier = Decimal(strategy["taker_fee_multiplier"])
            limit = strategy["max_contracts"]
            size_reason = ""
            if "size_down_spread_cents" in strategy and (
                spread_cents is None or spread_cents > Decimal(strategy["size_down_spread_cents"])
            ):
                limit = strategy["wide_quote_contracts"]
                size_reason = f" Wide or incomplete quote capped size at {limit}."
            quantity = affordable_size(fill, min(limit, int(depth)), budget, multiplier)
            if quantity:
                reason = f"Simulated buy of {quantity} {side.upper()} contracts at ${fill / SCALE:.4f}." + size_reason
                if quantity < limit and quantity == int(depth):
                    reason += " Displayed ask depth capped size."
                elif quantity < min(limit, int(depth)):
                    reason += " Portfolio limits capped size."
            else:
                reason = "Available cash or exposure cap did not cover one contract."
        connection.execute("INSERT INTO decisions VALUES (?, ?, ?, ?)",
                           (ticker, quote["observed_at_utc"], strategy["name"], reason))
        if quantity:
            debit, fee = order_cost(fill, quantity, multiplier)
            connection.execute("""
                INSERT INTO trades (ticker, strategy, strategy_json, side, contracts, quote_size, ask,
                    fill, fee, debit, opened, observed, closes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (ticker, strategy["name"], json.dumps(strategy, sort_keys=True), side, quantity, str(depth),
                  ask, fill, fee, debit, quote["window_open_utc"], quote["observed_at_utc"], quote["window_close_utc"]))
        return reason


def apply_settlement(connection, ticker, status, outcome, owner, now):
    if status not in ("finalized", "settled") or outcome not in ("yes", "no"):
        return False
    with write_transaction(connection):
        if not connection.execute("SELECT 1 FROM worker WHERE owner = ?", (owner,)).fetchone():
            raise RuntimeError("The paper worker no longer holds the portfolio lease.")
        count = connection.execute("""
            UPDATE trades SET settled = ?, outcome = ?,
                payout = CASE WHEN side = ? THEN contracts * ? ELSE 0 END
            WHERE ticker = ? AND settled IS NULL AND julianday(closes) <= julianday(?)
        """, (time_text(now), outcome, outcome, SCALE, ticker, time_text(now))).rowcount
    return count > 0


def quarter_open(at):
    return at.replace(minute=at.minute // 15 * 15, second=0, microsecond=0)


def scheduled_entry(rule, now):
    offset = timedelta(minutes=rule["entry_minute"])
    if rule["signal"] == FED:
        return next((opened + offset for opened in fed_window_opens(rule)
                     if opened + offset > now and opened.astimezone(CHICAGO).hour in rule["hours_ct"]), None)
    opened = quarter_open(now)
    for _ in range(101):
        if opened + offset > now and opened.astimezone(CHICAGO).hour in rule["hours_ct"]:
            return opened + offset
        opened += timedelta(minutes=15)
    return None


def book_summary(path=BOOK_PATH, now=None):
    now = now or datetime.now(UTC)
    output = {"starting_cash": 10_000, "cash": 10_000, "equity_at_cost": 10_000,
              "open_cost": 0, "realized": 0, "trade_count": 0, "wins": 0, "open_count": 0,
              "trades": [], "decisions": [], "equity_history": [], "strategy": None, "strategies": [],
              "state": "Paused", "heartbeat": None, "message": "Waiting for a finalized strategy and explicit start."}
    if not path.is_file():
        return output
    with ledger(path) as connection:
        connection.execute("BEGIN")
        worker = connection.execute("SELECT * FROM worker WHERE id = 1").fetchone()
        cash, open_cost, realized = balances(connection)
        count, open_count, wins = connection.execute("""
            SELECT COUNT(*), COUNT(CASE WHEN settled IS NULL THEN 1 END),
                   COUNT(CASE WHEN payout > 0 THEN 1 END) FROM trades
        """).fetchone()
        output.update(cash=cash / SCALE, open_cost=open_cost / SCALE, realized=realized / SCALE,
                      equity_at_cost=(cash + open_cost) / SCALE, trade_count=count, open_count=open_count, wins=wins)
        if worker:
            state = "Running" if worker_active(worker, now) else "Offline" if worker["owner"] else "Paused"
            configuration = json.loads(worker["strategy_json"])
            output.update(state=state, heartbeat=worker["heartbeat"], message=worker["message"],
                          strategy=configuration)
            for rule in configuration.get("strategies", [configuration]):
                next_entry = scheduled_entry(rule, now)
                latest = connection.execute("""
                    SELECT observed, explanation FROM decisions WHERE strategy = ?
                    ORDER BY observed DESC LIMIT 1
                """, (rule["name"],)).fetchone()
                count, realized = connection.execute("""
                    SELECT COUNT(*), COALESCE(SUM(payout - debit), 0) FROM trades WHERE strategy = ?
                """, (rule["name"],)).fetchone()
                output["strategies"].append({**rule, "next_entry_utc": time_text(next_entry) if next_entry else None,
                                             "last_decision": dict(latest) if latest else None,
                                             "trade_count": count, "realized": realized / SCALE})
        rows = connection.execute("SELECT * FROM trades ORDER BY julianday(observed) DESC LIMIT 100")
        for trade in rows:
            row = dict(trade)
            row.pop("strategy_json")
            row["net"] = (row["payout"] - row["debit"]) / SCALE if row["payout"] is not None else None
            for key in ("ask", "fill", "fee", "debit", "payout"):
                if row[key] is not None:
                    row[key] /= SCALE
            output["trades"].append(row)
        output["decisions"] = [dict(row) for row in connection.execute(
            "SELECT * FROM decisions ORDER BY observed DESC LIMIT 25")]
        output["equity_history"] = [{"at": at, "equity": (STARTING_CASH + net) / SCALE} for at, net in reversed(list(connection.execute("""
            SELECT settled, SUM(payout - debit) OVER (ORDER BY settled, ticker, strategy ROWS UNBOUNDED PRECEDING)
            FROM trades WHERE settled IS NOT NULL ORDER BY settled DESC, ticker DESC LIMIT 300
        """)))]
    return output


def settle_due(connection, owner, now):
    tickers = connection.execute("""
        SELECT ticker FROM trades WHERE settled IS NULL AND julianday(closes) <= julianday(?)
        GROUP BY ticker ORDER BY MIN(julianday(closes)) LIMIT 8
    """, (time_text(now),)).fetchall()
    unavailable = 0
    for (ticker,) in tickers:
        try:
            result = settlement(ticker)
        except (URLError, TimeoutError, ValueError, KeyError):
            unavailable += 1
            continue
        apply_settlement(connection, ticker, result["status"], result["result"], owner, now)
    return unavailable


def cycle(connection, strategy, owner):
    info = active_market()
    market, opened, _ = info
    elapsed = (datetime.now(UTC) - opened).total_seconds() / 60
    if not strategy["entry_minute"] <= elapsed < strategy["entry_minute"] + 1:
        return "Waiting for the configured entry minute."
    if connection.execute("SELECT 1 FROM decisions WHERE ticker = ? AND strategy = ?",
                          (market["ticker"], strategy["name"])).fetchone():
        return "Current contract was already evaluated."
    quote = snapshot(include_activity=True, include_liquidity=True, market_info=info)
    return record_decision(connection, quote, strategy, owner, datetime.now(UTC))


def forward_cycle(connection, strategies, owner, now):
    opened = quarter_open(now)
    elapsed = int((now - opened).total_seconds() // 60)
    rules = [rule for rule in strategies if rule["entry_minute"] == elapsed
             and opened.astimezone(CHICAGO).hour in rule["hours_ct"]
             and (rule["signal"] != FED or opened in fed_window_opens(rule))]
    if not rules:
        return "Monitoring scheduled paper entry windows."
    info = active_market()
    market, actual_open, _ = info
    if opened != actual_open:
        return "The active contract did not match the scheduled window. Retrying."
    messages = []
    for rule in rules:
        if connection.execute("SELECT 1 FROM decisions WHERE ticker = ? AND strategy = ?",
                              (market["ticker"], rule["name"])).fetchone():
            messages.append(f"{rule['name']}: current contract evaluated.")
            continue
        try:
            side = forward_side(rule, opened)
            quote = forward_quote(info, side)
            message = record_decision(connection, quote, rule, owner, datetime.now(UTC))
        except (URLError, TimeoutError, ValueError, KeyError, IndexError, InvalidOperation):
            message = "Public price or quote data unavailable. Retrying within the entry window."
        messages.append(f"{rule['name']}: {message}")
    return " ".join(messages)


def run_worker(strategy, path=BOOK_PATH):
    rules = strategy.get("strategies", [strategy])
    use_forward = all(rule["signal"] in FORWARD_SIGNALS for rule in rules)
    owner = uuid4().hex
    with ledger(path, create=True) as connection:
        claim_worker(connection, owner, strategy, datetime.now(UTC))
        next_settle = 0
        unavailable = 0
        try:
            while True:
                if monotonic() >= next_settle:
                    heartbeat(connection, owner, "Checking official settlements.")
                    unavailable = settle_due(connection, owner, datetime.now(UTC))
                    next_settle = monotonic() + 30
                heartbeat(connection, owner, "Checking public market data.")
                try:
                    message = (forward_cycle(connection, rules, owner, datetime.now(UTC)) if use_forward
                               else cycle(connection, strategy, owner))
                except (URLError, TimeoutError, ValueError, KeyError, IndexError, InvalidOperation):
                    message = "Public market data unavailable or incomplete. Retrying."
                if unavailable:
                    message += f" {unavailable} settlement requests pending retry."
                heartbeat(connection, owner, message)
                sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            pass
        finally:
            heartbeat(connection, owner, "Paper worker stopped.", release=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", type=Path, action="append", required=True, help="Paper-only strategy JSON; repeat for forward rules")
    args = parser.parse_args()
    try:
        rules = [load_strategy(path) for path in args.strategy]
        if len({rule["name"] for rule in rules}) != len(rules):
            raise ValueError("Every strategy needs a unique name in a shared Paper Book.")
        if len(rules) > 1 and any(rule["signal"] not in FORWARD_SIGNALS for rule in rules):
            raise ValueError("Only forward strategy rules can share one worker.")
        strategy = rules[0] if len(rules) == 1 else {"name": "Bitcoin forward paper test", "strategies": rules}
        run_worker(strategy)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(f"Paper worker stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
