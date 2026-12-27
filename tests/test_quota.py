"""Do not claim a per-call measurement across different accounts or windows."""

import os
import sys
import unittest

from stdio_client import ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp.codex import plan_state
from chatgpt_mcp.quota import compare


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
