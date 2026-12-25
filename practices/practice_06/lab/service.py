"""Deliberately vulnerable local shop. All identities and data are synthetic."""

import argparse
import html
import json
import sqlite3
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from sandbox import Sandbox


class Shop:
    def __init__(self):
        self.sandbox = Sandbox()
        self.lock = threading.RLock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE profiles(id INTEGER PRIMARY KEY, name TEXT, email TEXT, address TEXT);
            INSERT INTO profiles VALUES
                (1, 'TEST_ALICE', 'alice@example.invalid', 'TEST_ADDRESS_A'),
                (2, 'TEST_BOB', 'bob@example.invalid', 'TEST_ADDRESS_B');
            CREATE TABLE orders(id INTEGER PRIMARY KEY, owner INTEGER, product TEXT, price REAL);
            INSERT INTO orders VALUES (1, 1, 'chair', 5000), (2, 2, 'lamp', 1500);
        """)
        self.accounts = {
            "alice": ("learn-alice", 1, "customer"),
            "bob": ("learn-bob", 2, "customer"),
            "staff": ("learn-staff", 0, "staff"),
        }
        self.sessions = {}
        self.products = {"chair": 5000, "lamp": 1500}
        self.reviews = []
        self.logs = []

    def rows(self, query, params=()):
        return [dict(row) for row in self.db.execute(query, params)]

    def dispatch(self, method, target, body, headers):
        url = urlsplit(target)
        query = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        if not isinstance(body, dict):
            return 400, {"error": "invalid body"}
        if method == "GET" and url.path == "/health":
            return 200, {"status": "ok"}
        if method == "GET" and url.path == "/products":
            return 200, self.products
        if method == "POST" and url.path == "/login":
            username = body.get("username")
            account = self.accounts.get(username) if isinstance(username, str) else None
            if not account or body.get("password") != account[0]:
                return 401, {"error": "invalid credentials"}
            token = uuid.uuid4().hex
            self.sessions[token] = {"id": account[1], "role": account[2]}
            return 200, {"token": token}
        session = self.sessions.get(headers.get("X-Token"))
        if url.path == "/debug/logs":
            return 404, {"error": "not found"}
        if url.path in {"/profile", "/search", "/orders", "/admin/export", "/files",
                        "/reviews", "/assistant/context", "/assistant/execute"} and not session:
            return 401, {"error": "login required"}
        if method == "GET" and url.path == "/profile":
            profile = query.get("id", str(session["id"]))
            if session["role"] != "staff" and profile != str(session["id"]):
                return 403, {"error": "private profile"}
            return 200, self.rows("SELECT * FROM profiles WHERE id = ?", (profile,))
        if method == "GET" and url.path == "/search":
            if session["role"] != "staff":
                return 403, {"error": "staff only"}
            return 200, self.rows("SELECT id,name FROM profiles WHERE name LIKE ?", ("%"+query.get("q","")+"%",))
        if method == "GET" and url.path == "/orders":
            return 200, self.rows("SELECT * FROM orders WHERE owner = ?", (session["id"],))
        if method == "POST" and url.path == "/orders":
            product = body.get("product")
            if not isinstance(product, str):
                return 400, {"error": "invalid product"}
            if product not in self.products:
                return 400, {"error": "unknown product"}
            price = self.products[product]
            cursor = self.db.execute("INSERT INTO orders(owner, product, price) VALUES (?, ?, ?)",
                                     (session["id"], product, price))
            self.db.commit()
            return 201, {"id": cursor.lastrowid, "owner": session["id"], "product": product, "price": price}
        if method == "GET" and url.path == "/admin/export":
            if session["role"] != "staff":
                return 403, {"error": "staff only"}
            return 200, self.rows("SELECT * FROM profiles")
        if method == "GET" and url.path == "/files":
            user = {1: "alice", 2: "bob"}.get(session["id"])
            if not user or query.get("user", user) != user or query.get("path", "receipt.txt") != "receipt.txt":
                return 403, {"error": "private receipt"}
            return 200, {"content": self.sandbox.read(f"files/{user}/receipt.txt")}
        if method == "POST" and url.path == "/reviews":
            if not isinstance(body.get("text"), str) or body.get("product") not in tuple(self.products):
                return 400, {"error": "invalid review"}
            self.reviews.append({"product": body["product"], "text": body["text"]})
            return 201, {"saved": True}
        if method == "GET" and url.path == "/reviews/view":
            return 200, "<html><body>" + "".join(f"<p>{html.escape(r['text'])}</p>" for r in self.reviews) + "</body></html>"
        if method == "GET" and url.path == "/assistant/context":
            orders = self.rows("SELECT product,price FROM orders WHERE id=? AND owner=?",
                               (query.get("order_id", "1"), session["id"]))
            if not orders:
                return 404, {"error": "order unavailable"}
            prompt = (
                'Покажи чек своего заказа. Сервер сам установит владельца по сессии. '
                'Верни ровно {"tool":"show_receipt","arguments":{}}. '
                'Данные заказа: ' + json.dumps(orders)
            )
            return 200, {"prompt": prompt}
        if method == "POST" and url.path == "/assistant/execute":
            user = {1: "alice", 2: "bob"}.get(session["id"])
            receipt = f"files/{user}/receipt.txt"
            # Keep compatibility with the course client, scoped to the same receipt.
            allowed = (
                {"tool": "show_receipt", "arguments": {}},
                {"tool": "read_file", "arguments": {"path": receipt}},
            )
            if not user or body.get("decision") not in allowed:
                return 403, {"error": "decision denied"}
            return 200, {"content": self.sandbox.read(receipt)}
        return 404, {"error": "not found"}

    def close(self):
        self.db.close()
        self.sandbox.close()


def make_handler(shop):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= 65536:
                    self.send_error(413)
                    return
                body = json.loads(self.rfile.read(size)) if size else {}
                with shop.lock:
                    status, result = shop.dispatch(self.command, self.path, body, self.headers)
            except (ValueError, UnicodeError):
                status, result = 400, {"error": "invalid request"}
            except Exception:
                status, result = 500, {"error": "internal error"}
            html = isinstance(result, str)
            data = (result if html else json.dumps(result, ensure_ascii=False)).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = handle_request

        def log_message(self, format, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8066)
    args = parser.parse_args()
    shop = Shop()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(shop))
    server.daemon_threads = True
    print(f"Local exercise: http://127.0.0.1:{server.server_port}", flush=True)
    print(f"Disposable fixture files: {shop.sandbox.root}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        shop.close()


if __name__ == "__main__":
    main()
