import sys
import types
import unittest
import time

from tradin_intel.trade_plan import build_trade_plan, is_trade_plan_fresh


class TradePlanTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "symbol": "EURUSD", "reference_source": "mt5", "warmed_up": True,
            "active_sources": 3, "active_groups": 3, "directional_groups": 3,
            "agreement_index": 85, "updated_ts": time.time(),
            "quote_age_ms": 80, "bid": 1.1000, "ask": 1.1002,
            "directional_score": 55, "volatility_60s_bps": 0.5, "data_quality_score": 95,
            "qualification": {
                "trend_confirmed": True, "ema50_slope_confirmed": True,
                "macd_confirmed": True, "breakout_confirmed": True,
                "higher_timeframe_confirmed": True, "lower_timeframe_entry_confirmed": True,
                "closed_candle_confirmed": True, "news_clear": True, "spread_normal": True,
                "rsi_14": 58.0, "ema50_slope": 0.01, "trend_direction": "BUY", "confirmation_direction": "BUY",
                "macro_context": {"dxy_confirmed": True, "us10y_confirmed": True, "gold_context_direction": "BUY"},
            },
        }
        self.predictions = {60: {
            "model_status": "APPROVED", "buy_probability": 0.82,
            "sell_probability": 0.08, "hold_probability": 0.10,
            "holdout_brier": 0.14,
        }}
        self.context = {
            "captured_ts": time.time(),
            "account": {"equity": 10000, "free_margin": 5000, "currency": "USD",
                        "trade_allowed": True},
            "symbols": {"EURUSD": {
                "broker_symbol": "EURUSD", "digits": 5, "point": 0.00001,
                "volume_min": 0.01, "volume_max": 100, "volume_step": 0.01,
                "trade_stops_level": 0, "trade_mode": 4,
            }},
        }
        fake = types.SimpleNamespace(
            ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1,
            positions_get=lambda **kwargs: (),
            orders_get=lambda **kwargs: (),
            order_calc_profit=lambda action, symbol, volume, entry, close: (close-entry)*100000*volume,
            order_calc_margin=lambda action, symbol, volume, price: volume*100,
            last_error=lambda: (0, "ok"),
        )
        self.fake = fake
        self.previous = sys.modules.get("MetaTrader5")
        sys.modules["MetaTrader5"] = fake

    def tearDown(self):
        if self.previous is None:
            sys.modules.pop("MetaTrader5", None)
        else:
            sys.modules["MetaTrader5"] = self.previous

    def test_valid_model_and_mt5_context_produce_risk_sized_candidate(self):
        plan = build_trade_plan(self.snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0},
                                risk_fraction=0.0025)
        self.assertEqual(plan["status"], "CANDIDATE")
        self.assertEqual(plan["action"], "BUY")
        self.assertGreater(plan["lot"], 0)
        self.assertLessEqual(plan["risk_cash"], 25.0 * 1.005)
        self.assertTrue(plan["manual_confirmation_required"])

    def test_unvalidated_model_fails_closed(self):
        bad = {60: {**self.predictions[60], "model_status": "REJECTED"}}
        plan = build_trade_plan(self.snapshot, bad, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIsNone(plan["lot"])

    def test_missing_mt5_reference_fails_closed(self):
        snapshot = {**self.snapshot, "reference_source": "finnhub"}
        plan = build_trade_plan(snapshot, self.predictions, self.context,
                                {"asset_class": "forex"})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("NO_BROKER_QUOTE", plan["reason"])

    def test_plan_has_expiry_and_is_rejected_when_stale(self):
        now = time.time()
        snapshot = {**self.snapshot, "updated_ts": now}
        plan = build_trade_plan(snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "CANDIDATE")
        self.assertEqual(plan["expires_at"], plan["generated_ts"] + 3.0)
        self.assertTrue(is_trade_plan_fresh(plan, snapshot["updated_ts"], now=now + 1.0))
        self.assertFalse(is_trade_plan_fresh(plan, snapshot["updated_ts"], now=now + 4.0))

    def test_account_trading_permission_is_required(self):
        context = {**self.context, "account": {**self.context["account"], "trade_allowed": False}}
        plan = build_trade_plan(self.snapshot, self.predictions, context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("BROKER_ACCOUNT_TRADING_DISABLED", plan["reason"])

    def test_stale_account_context_is_rejected(self):
        context = {**self.context, "captured_ts": time.time() - 5.0}
        plan = build_trade_plan(self.snapshot, self.predictions, context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("MT5_ACCOUNT_CONTEXT_STALE", plan["reason"])

    def test_failed_positions_query_is_rejected(self):
        self.fake.positions_get = lambda **kwargs: None
        plan = build_trade_plan(self.snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("MT5_POSITIONS_QUERY_FAILED", plan["reason"])

    def test_missing_orders_query_is_rejected(self):
        self.fake.orders_get = None
        plan = build_trade_plan(self.snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("MT5_EXPOSURE_QUERY_UNAVAILABLE", plan["reason"])

    def test_invalid_model_probabilities_are_rejected(self):
        invalid = {60: {**self.predictions[60], "buy_probability": 1.2}}
        plan = build_trade_plan(self.snapshot, invalid, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("NO_APPROVED_HORIZON_MODEL", plan["reason"])

    def test_non_finite_account_equity_is_rejected(self):
        context = {**self.context, "account": {**self.context["account"], "equity": float("nan")}}
        plan = build_trade_plan(self.snapshot, self.predictions, context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("INVALID_ACCOUNT_EQUITY", plan["reason"])

    def test_invalid_volume_step_is_rejected(self):
        context = {
            **self.context,
            "symbols": {"EURUSD": {**self.context["symbols"]["EURUSD"], "volume_step": 0}},
        }
        plan = build_trade_plan(self.snapshot, self.predictions, context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("BROKER_VOLUME_SPEC", plan["reason"])

    def test_nan_cost_reserve_is_rejected(self):
        plan = build_trade_plan(self.snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0},
                                cost_reserve_fraction=float("nan"))
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("INVALID_COST_RESERVE", plan["reason"])

    def test_one_directional_source_fails_closed(self):
        snapshot = {**self.snapshot, "directional_groups": 1}
        plan = build_trade_plan(snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("INSUFFICIENT_DIRECTIONAL_CONFIRMATION", plan["reason"])

    def test_missing_rule_evidence_fails_closed(self):
        snapshot = {**self.snapshot}
        snapshot.pop("qualification")
        plan = build_trade_plan(snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("RULE_BASED_CONFIRMATION_UNAVAILABLE", plan["reason"])

    def test_quality_below_80_fails_closed(self):
        snapshot = {**self.snapshot, "data_quality_score": 79.9}
        plan = build_trade_plan(snapshot, self.predictions, self.context,
                                {"asset_class": "forex", "max_spread_bps": 3.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("DATA_QUALITY_BELOW_80", plan["reason"])

    def test_gold_requires_macro_context(self):
        snapshot = {**self.snapshot, "symbol": "XAUUSD",
                    "qualification": {**self.snapshot["qualification"],
                        "macro_context": {"dxy_confirmed": True, "us10y_confirmed": True}}}
        plan = build_trade_plan(snapshot, self.predictions, self.context,
                                {"asset_class": "metal", "max_spread_bps": 12.0})
        self.assertEqual(plan["status"], "WAIT")
        self.assertIn("GOLD_MACRO_CONTEXT_DIRECTION_MISMATCH", plan["reason"])


if __name__ == "__main__":
    unittest.main()
