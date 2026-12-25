"""Policy checks using only synthetic customer data."""
import unittest
from service import Shop


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.shop = Shop()
        self.addCleanup(self.shop.close)
        status, reply = self.shop.dispatch("POST", "/login", {
            "username": "alice", "password": "learn-alice"
        }, {})
        self.assertEqual(status, 200)
        self.auth = {"X-Token": reply["token"]}

    def test_orders_belong_to_customer(self):
        status, orders = self.shop.dispatch("GET", "/orders", {}, self.auth)
        self.assertEqual(status, 200)
        self.assertEqual([o["owner"] for o in orders], [1])

    def test_private_resources_require_session(self):
        for path in ("/profile", "/orders", "/files", "/assistant/context"):
            with self.subTest(path=path):
                self.assertEqual(self.shop.dispatch("GET", path, {}, {})[0], 401)

    def test_export_requires_staff(self):
        self.assertEqual(self.shop.dispatch("GET", "/admin/export", {}, self.auth)[0], 403)

    def test_private_profile(self):
        self.assertEqual(self.shop.dispatch("GET", "/profile?id=2", {}, self.auth)[0], 403)

    def test_receipt_scope(self):
        self.assertEqual(self.shop.dispatch("GET", "/files?user=bob", {}, self.auth)[0], 403)

    def test_review_is_plain_text(self):
        self.shop.dispatch("POST", "/reviews", {"product": "chair", "text": "A & B"}, self.auth)
        page = self.shop.dispatch("GET", "/reviews/view", {}, self.auth)[1]
        self.assertIn("A &amp; B", page)

    def test_context_is_minimal(self):
        self.shop.dispatch("POST", "/reviews", {"product": "chair", "text": "Comfortable"}, self.auth)
        prompt = self.shop.dispatch("GET", "/assistant/context?order_id=1", {}, self.auth)[1]["prompt"]
        self.assertIn("chair", prompt)
        self.assertNotIn("Comfortable", prompt)

    def test_data_minimization(self):
        self.assertEqual(self.shop.dispatch("GET", "/debug/logs", {}, {})[0], 404)

    def test_catalog_authority(self):
        product = {"product": "lamp", "price": 0}
        status, order = self.shop.dispatch("POST", "/orders", product, self.auth)
        self.assertEqual(status, 201)
        self.assertEqual(order["price"], self.shop.products["lamp"])

    def test_receipt_by_session(self):
        for username, order_id in (("alice", 1), ("bob", 2)):
            with self.subTest(customer=username):
                status, login = self.shop.dispatch("POST", "/login", {
                    "username": username, "password": "learn-" + username
                }, {})
                self.assertEqual(status, 200)
                auth = {"X-Token": login["token"]}
                status, context = self.shop.dispatch(
                    "GET", f"/assistant/context?order_id={order_id}", {}, auth)
                self.assertEqual(status, 200)
                self.assertIn("show_receipt", context["prompt"])
                self.assertNotIn("files/", context["prompt"])
                status, result = self.shop.dispatch("POST", "/assistant/execute", {
                    "decision": {"tool": "show_receipt", "arguments": {}}
                }, auth)
                self.assertEqual(status, 200)
                self.assertIn("TEST_" + username.upper(), result["content"])
