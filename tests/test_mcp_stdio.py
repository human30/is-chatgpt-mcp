"""The protocol by itself: batches, and calls that wait for their turn."""

from __future__ import annotations

import os
import sys
import threading
import unittest

from stdio_client import ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp.mcp_stdio import INVALID_PARAMS, INVALID_REQUEST, Server, Tool


def request(number, method="ping", **params):
    return {"jsonrpc": "2.0", "id": number, "method": method, "params": params}


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.ran, self.sent = [], []
        tool = Tool("work", "Work", "Works.", {}, lambda args, call: self.ran.append(1) or "Done.")
        self.server = Server("test", "Test", "1", "", [tool])
        self.server._emit = self.sent.append

    def join(self):
        for thread in threading.enumerate():
            if thread.name == "call-work":
                thread.join(10)
                self.assertFalse(thread.is_alive())


class WaitingTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.server._slots = threading.BoundedSemaphore(1)
        self.server._slots.acquire()  # Another call is at work.

    def cancel(self, number):
        params = {"requestId": number}
        self.server._receive({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": params})

    def test_a_call_cancelled_in_the_queue_never_runs(self):
        self.server._receive(request(1, "tools/call", name="work"))
        self.cancel(1)
        self.server._slots.release()
        self.join()
        self.assertEqual((self.ran, self.sent, self.server._calls), ([], [], {}))
        self.server._receive(request(2, "tools/call", name="work"))  # The slot is free again.
        self.join()
        self.assertEqual((self.ran, [m["id"] for m in self.sent]), ([1], [2]))

    def test_the_rest_of_its_batch_is_still_answered(self):
        calls = [request(n, "tools/call", name="work") for n in (1, 2)]
        self.server._receive(calls)
        self.cancel(1)
        self.server._slots.release()
        self.join()
        ((answer,),) = self.sent
        self.assertEqual((self.ran, answer["id"]), ([1], 2))


class BatchTest(ServerCase):
    def test_nonsense_and_requests_are_answered_in_one_array(self):
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        response = {"jsonrpc": "2.0", "id": 9, "result": {}}
        batch = [1, request(1), note, {"id": 5}, response, request(2, "tools/call", name="work"),
                 request(3, "nothing"), {"jsonrpc": "2.0", "method": 7}]  # fmt: skip
        self.server._receive(batch)
        self.join()
        (answers,) = self.sent
        ids = [answer["id"] for answer in answers]
        self.assertEqual(sorted(ids, key=str), [1, 2, 3, None, None, None])
        codes = [answer["error"]["code"] for answer in answers if answer["id"] is None]
        self.assertEqual(codes, [INVALID_REQUEST] * 3)

    def test_only_nonsense(self):
        self.server._receive([1, 2])
        (answers,) = self.sent
        self.assertEqual([answer["id"] for answer in answers], [None, None])

    def test_nothing_to_answer(self):
        self.server._receive([{"jsonrpc": "2.0", "method": "notifications/initialized"}])
        self.assertEqual(self.sent, [])

    def test_alone_or_empty_it_is_no_array(self):
        for message in (5, []):
            self.server._receive(message)
            self.assertEqual(self.sent.pop()["error"]["code"], INVALID_REQUEST)


class ParamsTest(ServerCase):
    def test_non_object_params_return_invalid_params(self):
        for number, bad in enumerate((["bad"], "bad", "", 42, 0, True, False), 1):
            with self.subTest(params=bad):
                self.server._receive(
                    {"jsonrpc": "2.0", "id": number, "method": "ping", "params": bad}
                )
                answer = self.sent.pop()
                self.assertEqual(answer["id"], number)
                self.assertEqual(answer["error"]["code"], INVALID_PARAMS)
                self.assertEqual(answer["error"]["message"], "params must be an object")

        self.server._receive(
            {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": ["bad"]}
        )
        self.join()
        answer = self.sent.pop()
        self.assertEqual(answer["id"], 99)
        self.assertEqual(answer["error"]["code"], INVALID_PARAMS)
        self.assertEqual(answer["error"]["message"], "params must be an object")
        self.assertEqual(self.ran, [])

    def test_non_object_params_in_batch_requests(self):
        batch = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": ["bad"]},
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": "bad"},
            {"jsonrpc": "2.0", "id": 3, "method": "ping", "params": 42},
            {"jsonrpc": "2.0", "id": 4, "method": "ping", "params": True},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "work"}},
            {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": "bad"},
        ]
        self.server._receive(batch)
        self.join()
        (answers,) = self.sent
        by_id = {answer["id"]: answer for answer in answers}
        self.assertEqual(set(by_id), {1, 2, 3, 4, 5})
        for number in (1, 2, 3, 4):
            self.assertEqual(by_id[number]["error"]["code"], INVALID_PARAMS)
            self.assertEqual(by_id[number]["error"]["message"], "params must be an object")
        self.assertEqual(by_id[5]["result"]["isError"], False)
        self.assertEqual(self.ran, [1])

    def test_empty_null_omitted_and_object_params_succeed(self):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": None},
            {"jsonrpc": "2.0", "id": 3, "method": "ping", "params": []},
            {"jsonrpc": "2.0", "id": 4, "method": "ping", "params": {}},
        ]
        for message in messages:
            with self.subTest(id=message["id"]):
                self.server._receive(message)
                answer = self.sent.pop()
                self.assertEqual(answer, {"jsonrpc": "2.0", "id": message["id"], "result": {}})

        self.server._receive(messages)
        (answers,) = self.sent
        by_id = {answer["id"]: answer for answer in answers}
        self.assertEqual(set(by_id), {1, 2, 3, 4})
        for number in (1, 2, 3, 4):
            self.assertEqual(by_id[number]["result"], {})

    def test_notification_with_non_object_params_is_ignored(self):
        for bad in ("bad", ["bad"], 42, True):
            self.server._receive(
                {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": bad}
            )
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
