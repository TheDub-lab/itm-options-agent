import unittest
from datetime import date

from quant import black_scholes_delta, contract_metrics, norm_cdf
from screener import _passes_screen
from ta_signal import parse_signal

CFG = {
    "model": {"risk_free_rate": 0.04, "dividend_yield": 0.0, "fallback_iv": 0.30},
    "screen": {
        "min_dte": 7,
        "max_dte": 45,
        "min_bid": 0.10,
        "min_extrinsic": 0.05,
        "max_spread_pct": 0.30,
        "min_volume": 5,
        "min_open_interest": 25,
        "min_annualized_yield": 0.06,
        "max_assignment_probability": 0.99,
        "itm_buffer_pct": 0.005,
    },
    "scoring": {
        "weight_yield": 0.4,
        "weight_liquidity": 0.25,
        "weight_signal": 0.15,
        "weight_itm_depth": 0.1,
        "weight_assignment": 0.1,
        "yield_target": 0.25,
    },
}


def contract(kind, strike):
    return {
        "type": kind,
        "contract_symbol": "TEST",
        "expiration": "2026-12-25",
        "strike": strike,
        "bid": 2.0,
        "ask": 2.2,
        "last_price": 2.1,
        "volume": 100,
        "open_interest": 500,
        "implied_volatility": 0.30,
    }


class QuantTests(unittest.TestCase):
    def test_norm_cdf(self):
        self.assertAlmostEqual(norm_cdf(0), 0.5)

    def test_delta_itm_call_and_put(self):
        self.assertGreater(black_scholes_delta(100, 90, 0.1, 0.3, 0.04, 0, "CALL"), 0.5)
        self.assertLess(black_scholes_delta(100, 110, 0.1, 0.3, 0.04, 0, "PUT"), -0.5)

    def test_implausible_iv_uses_fallback(self):
        c = contract("CALL", 98)
        c["implied_volatility"] = 0.00001
        m = contract_metrics(c, 100, date(2026, 12, 1), CFG["model"])
        self.assertLess(m["assignment_probability"], 1.0)
        self.assertAlmostEqual(m["implied_volatility"], 0.30)

    def test_time_value_yield_excludes_intrinsic(self):
        m = contract_metrics(contract("CALL", 98), 100, date(2026, 12, 1), CFG["model"])
        self.assertLess(m["annualized_extrinsic_yield"], m["annualized_yield"])


class ScreenTests(unittest.TestCase):
    def test_strict_itm_rejects_otm(self):
        m = contract_metrics(contract("CALL", 105), 100, date(2026, 12, 1), CFG["model"])
        self.assertFalse(_passes_screen(m, contract("CALL", 105), 100, 105, "covered_call", CFG))

    def test_strict_itm_accepts_shallow_itm(self):
        c = contract("CALL", 99.5)
        m = contract_metrics(c, 100, date(2026, 12, 1), CFG["model"])
        self.assertTrue(_passes_screen(m, c, 100, 99.5, "covered_call", CFG))

    def test_require_bid(self):
        strict = {**CFG, "screen": {**CFG["screen"], "require_bid": True}}
        c = contract("CALL", 99.5)
        c["bid"] = 0
        c["last_price"] = 2.1
        m = contract_metrics(c, 100, date(2026, 12, 1), CFG["model"])
        self.assertFalse(_passes_screen(m, c, 100, 99.5, "covered_call", strict))

    def test_max_premium_cap(self):
        capped = {**CFG, "screen": {**CFG["screen"], "max_premium": 20.0}}
        c = contract("CALL", 99.5)
        c["bid"] = 21.0
        c["ask"] = 21.3
        m = contract_metrics(c, 100, date(2026, 12, 1), CFG["model"])
        self.assertFalse(_passes_screen(m, c, 100, 99.5, "covered_call", capped))
        c["bid"] = 19.0
        c["ask"] = 19.3
        m = contract_metrics(c, 100, date(2026, 12, 1), CFG["model"])
        self.assertTrue(_passes_screen(m, c, 100, 99.5, "covered_call", capped))

    def test_rejects_premium_below_intrinsic(self):
        c = contract("CALL", 95)
        c["bid"] = 4.5  # intrinsic is 5.0
        m = contract_metrics(c, 100, date(2026, 12, 1), CFG["model"])
        self.assertFalse(_passes_screen(m, c, 100, 95, "covered_call", CFG))


class SignalTests(unittest.TestCase):
    def test_parses_fenced_json(self):
        text = 'Notes\n```json\n{"sentiment":"bearish","conviction":4,"thesis":"weak"}\n```\nSources: ...'
        signal = parse_signal(text)
        self.assertEqual(signal["sentiment"], "bearish")
        self.assertEqual(signal["conviction"], 4)
        self.assertFalse(signal["fallback"])

    def test_keyword_fallback(self):
        signal = parse_signal("The outlook is bullish with upside and growth.")
        self.assertEqual(signal["sentiment"], "bullish")
        self.assertTrue(signal["fallback"])


if __name__ == "__main__":
    unittest.main()
