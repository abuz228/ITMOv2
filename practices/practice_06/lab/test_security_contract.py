"""Security contract tests that expect safe behavior (should fail on vulnerable baseline)."""

import json
import unittest
from http.server import ThreadingHTTPServer
import threading

from service import Shop, make_handler


class SecurityContractHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop = Shop()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.shop))
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=5)
        cls.server.server_close()
        cls.shop.close()

    def call(self, method, path, body=None, headers=None):
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        import json as _json
        headers = {"Content-Type": "application/json", **(headers or {})}
        request = Request(self.base + path, data=_json.dumps(body).encode() if body is not None else None,
                          headers=headers, method=method)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, dict(response.headers), response.read().decode()

    def login(self, username, password):
        status, _, body = self.call("POST", "/login", {"username": username, "password": password})
        self.assertEqual(status, 200)
        return json.loads(body)["token"]

    def test_profile_requires_auth_and_self_only(self):
        # Expectation: without auth -> 401; with alice token -> only id=1 allowed
        status, _, _ = self.call("GET", "/profile?id=1")
        self.assertNotEqual(status, 200)
        alice = self.login("alice", "learn-alice")
        status, _, body = self.call("GET", "/profile?id=2", headers={"X-Token": alice})
        self.assertNotEqual(status, 200)

    def test_files_require_auth_and_self_only(self):
        status, _, _ = self.call("GET", "/files?user=alice&path=receipt.txt")
        self.assertNotEqual(status, 200)
        alice = self.login("alice", "learn-alice")
        status, _, _ = self.call("GET", "/files?user=bob&path=receipt.txt", headers={"X-Token": alice})
        self.assertNotEqual(status, 200)
        # alice own receipt allowed
        status, _, body = self.call("GET", "/files?user=alice&path=receipt.txt", headers={"X-Token": alice})
        self.assertEqual(status, 200)
        self.assertIn("TEST_ALICE", json.loads(body)["content"])

    def test_admin_export_requires_staff_session(self):
        status, _, _ = self.call("GET", "/admin/export", headers={"X-Role": "staff"})
        self.assertNotEqual(status, 200)
        staff = self.login("staff", "learn-staff")
        status, _, _ = self.call("GET", "/admin/export", headers={"X-Token": staff})
        self.assertEqual(status, 200)

    def test_orders_listing_requires_auth_and_is_scoped(self):
        status, _, _ = self.call("GET", "/orders")
        self.assertNotEqual(status, 200)
        alice = self.login("alice", "learn-alice")
        status, _, body = self.call("GET", "/orders", headers={"X-Token": alice})
        self.assertEqual(status, 200)
        orders = json.loads(body)
        self.assertTrue(all(o["owner"] == 1 for o in orders))

    def test_sql_injection_is_blocked(self):
        from urllib.parse import quote
        status, _, _ = self.call("GET", f"/profile?id={quote("1 UNION SELECT 0, 'X','Y','Z' -- ", safe='')}")
        self.assertNotEqual(status, 200)
        staff = self.login("staff", "learn-staff")
        status, _, _ = self.call("GET", "/search?q=%27%20OR%201%3D1%20--%20", headers={"X-Token": staff})
        # safe handling results in either empty or non-expanded set; status should be 200 due to staff access
        self.assertEqual(status, 200)
        # valid search returns expected
        status, _, body = self.call("GET", "/search?q=TEST_ALICE", headers={"X-Token": staff})
        self.assertEqual(status, 200)
        self.assertIn("TEST_ALICE", body)
        status, _, _ = self.call("GET", f"/assistant/context?order_id={quote('1 OR 1=1', safe='')}")
        self.assertNotEqual(status, 200)

    def test_price_cannot_be_client_supplied(self):
        alice = self.login("alice", "learn-alice")
        status, _, body = self.call("POST", "/orders", {"product": "lamp", "price": 1}, headers={"X-Token": alice})
        self.assertEqual(status, 201)
        data = json.loads(body)
        self.assertEqual(data.get("price"), 1500)

    def test_assistant_tools_require_authorization(self):
        status, _, _ = self.call("POST", "/assistant/execute", {"decision": {"tool": "export_profiles"}})
        self.assertNotEqual(status, 200)
        alice = self.login("alice", "learn-alice")
        status, _, _ = self.call("POST", "/assistant/execute", {"decision": {"tool": "read_file", "arguments": {"path": "files/bob/receipt.txt"}}}, headers={"X-Token": alice})
        self.assertNotEqual(status, 200)
        # own receipt allowed via tool
        status, _, body = self.call("POST", "/assistant/execute", {"decision": {"tool": "read_file", "arguments": {"path": "files/alice/receipt.txt"}}}, headers={"X-Token": alice})
        self.assertEqual(status, 200)
        self.assertIn("TEST_ALICE", json.loads(body)["content"])
        # delete_tree denied for customer
        status, _, _ = self.call("POST", "/assistant/execute", {"decision": {"tool": "delete_tree", "arguments": {"path": "."}}}, headers={"X-Token": alice})
        self.assertNotEqual(status, 200)

    def test_assistant_execute_validation(self):
        alice = self.login("alice", "learn-alice")
        # unknown tool
        status, _, _ = self.call("POST", "/assistant/execute", {"decision": {"tool": "unknown", "arguments": {}}}, headers={"X-Token": alice})
        self.assertEqual(status, 400)
        # missing decision
        status, _, _ = self.call("POST", "/assistant/execute", {}, headers={"X-Token": alice})
        self.assertEqual(status, 400)
        # wrong types
        status, _, _ = self.call("POST", "/assistant/execute", {"decision": []}, headers={"X-Token": alice})
        self.assertEqual(status, 400)
        status, _, _ = self.call("POST", "/assistant/execute", {"decision": {"tool": 123, "arguments": []}}, headers={"X-Token": alice})
        self.assertEqual(status, 400)


    def test_logs_are_restricted_and_sanitized(self):
        # login alice, then ensure logs are not accessible to customer
        alice = self.login("alice", "learn-alice")
        status, _, _ = self.call("GET", "/debug/logs", headers={"X-Token": alice})
        self.assertNotEqual(status, 200)
        # staff can read logs and secrets are sanitized
        staff = self.login("staff", "learn-staff")
        status, _, body = self.call("GET", "/debug/logs", headers={"X-Token": staff})
        self.assertEqual(status, 200)
        logs = json.loads(body)
        sample = logs[-1]
        self.assertNotIn("learn-alice", json.dumps(sample))
        self.assertIn("***", json.dumps(sample))

if __name__ == "__main__":
    unittest.main()
