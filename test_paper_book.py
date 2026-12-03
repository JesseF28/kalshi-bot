from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from paper_book import (
    SCHEMA, apply_settlement, book_summary, claim_worker, ledger, load_strategy, record_decision,
)
from forward_signals import failed_sweep_side, forward_side


class PaperBookTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = self.root / "paper.sqlite3"
        self.opened = datetime(2026, 12, 2, 21, 0, tzinfo=UTC)
        self.now = self.opened + timedelta(minutes=1, seconds=12)
        self.owner = "test-worker"
        self.config = {
            "name": "Offline Moss fixture", "signal": "moss", "entry_minute": 1,
            "max_contracts": 10, "max_ask_dollars": "0.50", "max_entry_dollars": "10",
            "max_open_exposure_dollars": "20", "slippage_cents": "1", "hours_ct": [15],
        }
        self.ticker = "KXBTC15M-26DEC021615-15"

    def strategy(self, **overrides):
        path = self.root / "strategy.json"
        path.write_text(json.dumps({**self.config, **overrides}), encoding="utf-8")
        return load_strategy(path)

    def quote(self, **overrides):
        return {
            "market_ticker": self.ticker, "window_open_utc": self.opened.isoformat(),
            "window_close_utc": (self.opened + timedelta(minutes=15)).isoformat(),
            "observed_at_utc": (self.now - timedelta(seconds=2)).isoformat(),
            "moss_bias": "UP", "kraken_prior_hour_abs_bp": 42.5, "kraken_prior_bar_bp": 12.0,
            "yes_ask_dollars": "0.4000", "yes_ask_contracts": "3.80", **overrides,
        }

    def test_empty_book_is_paused_with_ten_thousand_dollars(self):
        book = book_summary(self.path, self.now)
        self.assertEqual(book["state"], "Paused")
        self.assertEqual(book["cash"], 10_000)
        self.assertEqual(book["trade_count"], 0)
        self.assertFalse(self.path.exists())

    def test_requires_strategy_limits_before_starting(self):
        with self.assertRaisesRegex(ValueError, "max_entry_dollars"):
            self.strategy(max_entry_dollars=None)

    def test_fill_respects_visible_size_and_survives_a_restart(self):
        rule = self.strategy()
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, self.now)
            record_decision(connection, self.quote(), rule, self.owner, self.now)
            record_decision(connection, self.quote(), rule, self.owner, self.now)
        with ledger(self.path, create=True) as connection:
            later = self.now + timedelta(seconds=121)
            with self.assertRaisesRegex(RuntimeError, "already holds"):
                claim_worker(connection, "new-worker", rule, self.now)
            claim_worker(connection, "new-worker", rule, later)
            with self.assertRaisesRegex(RuntimeError, "no longer holds"):
                record_decision(connection, self.quote(), rule, self.owner, later)
            record_decision(connection, self.quote(), rule, "new-worker", later)
        summary = book_summary(self.path, self.now)
        self.assertEqual(summary["trade_count"], 1)
        self.assertEqual(summary["trades"][0]["contracts"], 3)
        self.assertEqual(summary["trades"][0]["fill"], .41)
        self.assertEqual(summary["trades"][0]["fee"], .0508)
        self.assertAlmostEqual(summary["cash"], 9998.7192)
        self.assertEqual(summary["equity_at_cost"], 10_000)

    def test_money_and_exposure_caps_are_applied_before_buying(self):
        rule = self.strategy(max_open_exposure_dollars=".86", max_entry_dollars=".86")
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, self.now)
            record_decision(connection, self.quote(), rule, self.owner, self.now)
            second = self.quote(market_ticker="KXBTC15M-26DEC021630-30")
            explanation = record_decision(connection, second, rule, self.owner, self.now)
        summary = book_summary(self.path, self.now)
        self.assertEqual(summary["trades"][0]["contracts"], 2)
        self.assertEqual(summary["trade_count"], 1)
        self.assertIn("exposure cap", explanation)

    def test_forward_target_scales_down_for_wide_quotes_and_displayed_depth(self):
        rule = self.strategy(max_contracts=250, wide_quote_contracts=125, size_down_spread_cents="2",
                             max_entry_dollars="250", max_open_exposure_dollars="500", slippage_cents="0")
        cases = [(".38", "300", 250, "250 YES"), (".37", "300", 125, "Wide or incomplete quote"),
                 (".39", "79.99", 79, "Displayed ask depth"), (None, "300", 125, "Wide or incomplete quote"),
                 (".41", "300", None, "Displayed bid exceeded the ask")]
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, self.now)
            for index, (bid, depth, size, explanation) in enumerate(cases):
                ticker = f"KXBTC15M-26DEC02161{index}-{index:02d}"
                message = record_decision(connection, self.quote(market_ticker=ticker, yes_bid_dollars=bid,
                    yes_ask_contracts=depth), rule, self.owner, self.now)
                self.assertIn(explanation, message)
                trade = connection.execute("SELECT contracts, ask, fill FROM trades WHERE ticker = ?", (ticker,)).fetchone()
                self.assertEqual(tuple(trade) if trade else None, (size, 4000, 4000) if size else None)

    def test_final_settlement_is_scored_once_and_reroutes_cash(self):
        rule = self.strategy()
        final = self.opened + timedelta(minutes=20)
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, self.now)
            record_decision(connection, self.quote(), rule, self.owner, self.now)
            self.assertFalse(apply_settlement(connection, self.ticker, "determined", "yes", self.owner, final))
            self.assertFalse(apply_settlement(connection, self.ticker, "finalized", "yes", self.owner, self.now))
            self.assertTrue(apply_settlement(connection, self.ticker, "finalized", "yes", self.owner, final))
            self.assertFalse(apply_settlement(connection, self.ticker, "finalized", "yes", self.owner, final))
        summary = book_summary(self.path, final)
        self.assertEqual(summary["wins"], 1)
        self.assertEqual(summary["open_count"], 0)
        self.assertEqual(summary["realized"], 1.7192)
        self.assertAlmostEqual(summary["cash"], 10001.7192)
        self.assertAlmostEqual(summary["equity_history"][0]["equity"], 10001.7192)

    def test_neutral_signal_does_not_spend_cash(self):
        rule = self.strategy()
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, self.now)
            explanation = record_decision(connection, self.quote(moss_bias="NEUTRAL"), rule, self.owner, self.now)
        self.assertIn("neutral", explanation)
        self.assertEqual(book_summary(self.path)["cash"], 10_000)

    def test_migrates_legacy_positions_and_allows_two_rules_per_contract(self):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(SCHEMA[0])
            connection.execute(SCHEMA[1].replace("ticker TEXT NOT NULL", "ticker TEXT PRIMARY KEY", 1)
                               .replace(", PRIMARY KEY (ticker, strategy)", ""))
            connection.execute(SCHEMA[2].replace("ticker TEXT NOT NULL", "ticker TEXT PRIMARY KEY REFERENCES decisions(ticker)", 1)
                               .replace("PRIMARY KEY (ticker, strategy), FOREIGN KEY (ticker, strategy) REFERENCES decisions(ticker, strategy),", ""))
            connection.execute("INSERT INTO decisions VALUES (?, ?, ?, ?)",
                               (self.ticker, self.now.isoformat(), "Legacy", "Imported older decision"))
            connection.execute("""
                INSERT INTO trades (ticker, strategy, strategy_json, side, contracts, quote_size,
                                    ask, fill, fee, debit, opened, observed, closes)
                VALUES (?, 'Legacy', '{}', 'yes', 1, '1', 4000, 4000, 168, 4168, ?, ?, ?)
            """, (self.ticker, self.opened.isoformat(), self.now.isoformat(),
                  (self.opened + timedelta(minutes=15)).isoformat()))
        rule = self.strategy(name="New signal", max_contracts=1)
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, self.now)
            record_decision(connection, self.quote(), rule, self.owner, self.now)
            record_decision(connection, self.quote(), rule, self.owner, self.now)
            self.assertTrue(apply_settlement(connection, self.ticker, "settled", "yes", self.owner,
                                             self.opened + timedelta(minutes=16)))
        result = book_summary(self.path)
        self.assertEqual(result["trade_count"], 2)
        self.assertEqual(result["wins"], 2)
        self.assertEqual({trade["strategy"] for trade in result["trades"]}, {"Legacy", "New signal"})

    def test_failed_sweep_uses_only_eight_early_candles_and_applies_cap_to_ask(self):
        rule = self.strategy(signal="failed_range_sweep", entry_minute=9, max_ask_dollars=".60")
        previous = [tuple(map(Decimal, (100, 101, 99, 100)))] * 30
        sweep = [tuple(map(Decimal, (100, 101, 98, 100)))] * 8
        with patch("forward_signals.binance_minutes", return_value=previous + sweep) as fetch:
            self.assertEqual(forward_side(rule, self.opened), "yes")
            fetch.assert_called_once_with(self.opened - timedelta(minutes=30), self.opened + timedelta(minutes=8))
        both = [tuple(map(Decimal, (100, 102, 98, 100)))] * 8
        self.assertIsNone(failed_sweep_side(previous[-15:], both))
        now = self.opened + timedelta(minutes=9, seconds=1)
        with ledger(self.path, create=True) as connection:
            claim_worker(connection, self.owner, rule, now)
            record_decision(connection, self.quote(forward_side="yes", yes_ask_dollars=".60",
                                                     observed_at_utc=now.isoformat()), rule, self.owner, now)
        self.assertEqual(book_summary(self.path)["trades"][0]["fill"], .61)

    def test_fed_signal_fades_move_only_in_scheduled_window(self):
        rule = self.strategy(signal="fed_reversal", release_times=["2026-12-09T14:00:00-05:00"])
        start = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)
        bars = [tuple(map(Decimal, (100, 102, 99, 101)))] * 15
        with patch("forward_signals.binance_minutes", return_value=bars) as fetch:
            self.assertIsNone(forward_side(rule, start))
            fetch.assert_not_called()
            self.assertEqual(forward_side(rule, start + timedelta(minutes=15)), "no")
            fetch.assert_called_once_with(start, start + timedelta(minutes=15))


if __name__ == "__main__":
    unittest.main()
