from datetime import UTC, datetime, timedelta
import unittest

from kalshi_signal import closed_candles, top_of_book


class KalshiSignalTests(unittest.TestCase):
    def setUp(self):
        self.opens = datetime(2026, 12, 2, 17, 15, tzinfo=UTC)

    def kraken_payload(self, offsets):
        rows = []
        for index, minutes in enumerate(offsets):
            opened = self.opens + timedelta(minutes=minutes)
            price = str(59_000 + index)
            rows.append([int(opened.timestamp()), price, price, price, price, price, "2.5", 10])
        return {"error": [], "result": {"XXBTZUSD": rows, "last": 1}}

    def test_candle_cutoff_excludes_later_closed_and_forming_candles(self):
        payload = self.kraken_payload([-30, -15, 0, 15])
        candles = closed_candles(payload, self.opens, minimum=2)
        self.assertEqual(candles["close"].tolist(), [59000, 59001])
        self.assertEqual(candles["volume"].tolist(), [2.5, 2.5])

    def test_forming_candle_cannot_supply_the_window_open_signal(self):
        payload = self.kraken_payload([-45, -30, -15])
        with self.assertRaisesRegex(ValueError, "missing the candle"):
            closed_candles(payload, self.opens, minimum=2)

    def test_gap_cannot_count_toward_signal_warmup(self):
        payload = self.kraken_payload([-60, -30, -15, 0])
        with self.assertRaisesRegex(ValueError, "3 consecutive"):
            closed_candles(payload, self.opens, minimum=3)

    def test_subpenny_ask_uses_opposite_side_bid(self):
        quotes = top_of_book({"yes_dollars": [["0.4725", "2.50"]], "no_dollars": []})
        self.assertEqual(quotes, {
            "yes_bid_dollars": "0.4725",
            "yes_ask_dollars": None,
            "no_bid_dollars": None,
            "no_ask_dollars": "0.5275",
        })


if __name__ == "__main__":
    unittest.main()
