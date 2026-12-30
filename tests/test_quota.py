"""Do not claim a per-call measurement across different accounts or windows."""

import os
import sys
import time
import unittest

from stdio_client import ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp.codex import plan_state, spend_limit, windows
from chatgpt_mcp.quota import compare
from chatgpt_mcp.tools import _recommend_account


def sample(percent=10, reset=12345, who="a", minutes=300):
    window = {"usedPercent": percent, "windowDurationMins": minutes, "resetsAt": reset}
    return {"accountId": who, "rateLimits": {"primary": window}}


class QuotaTest(unittest.TestCase):
    def test_only_exhaustion_allows_another_account(self):
        for data in ({}, sample(-1), sample(True), {**sample(), "ordinaryUsageAllowed": False}):
            self.assertEqual(plan_state(data), "unknown")
        data = sample(100)
        self.assertEqual(plan_state(data), "exhausted")
        data["rateLimits"]["spendControlReached"] = True
        self.assertEqual(plan_state(data), "blocked")
        data["rateLimits"]["rateLimitReachedType"] = "workspace_owner_usage_limit_reached"
        data["rateLimits"]["spendControlReached"] = False
        self.assertEqual(plan_state(data), "blocked")

    def test_no_guess_after_a_reset_or_missing_data(self):
        for end in (sample(11, reset=12346), sample(1), sample(15, minutes=600)):
            self.assertIsNone(compare(sample(), end)["primary"]["delta_pp"])
        for end in (sample(40, who="b"), {}, {"rateLimits": {"primary": "broken"}}):
            self.assertEqual(compare(sample(), end), {"status": "unavailable"})

    def test_pace_spend_limit_and_account_ranking(self):
        now = time.time()
        bucket = {
            "primary": {"usedPercent": 80, "windowDurationMins": 300, "resetsAt": now + 9000},
            "individualLimit": {
                "used": "12.50", "limit": "50.00", "unit": "usd",
                "remainingPercent": 75, "resetsAt": now + 3600,
            },
        }
        (win,) = windows(bucket)
        self.assertEqual(win["pace"], "high_risk")
        self.assertIn("runs_out_in", win)
        cap = spend_limit(bucket)
        self.assertEqual((cap["used"], cap["limit"], cap["unit"], cap["left_percent"]), ("12.50", "50.00", "usd", 75.0))
        self.assertNotIn("left_percent", spend_limit({"individualLimit": {"used": "1", "limit": "unlimited", "remainingPercent": 100}}))
        ranked = _recommend_account([
            {"account": "a", "included_quota": "available", "limits": [{"left_percent": 20.0, "runs_out_in": "1h"}]},
            {"account": "b", "included_quota": "available", "limits": [{"left_percent": 65.0}]},
            {"account": "c", "included_quota": "exhausted", "limits": [{"left_percent": 0.0}]},
        ])
        self.assertEqual(ranked, "b")
