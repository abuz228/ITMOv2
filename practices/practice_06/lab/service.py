"""Deliberately vulnerable local shop. All identities and data are synthetic."""

import argparse
import json
import sqlite3
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from sandbox import Sandbox
import html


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
        # reverse map: id -> username
        self.usernames = {v[1]: k for k, v in self.accounts.items()}

    def rows(self, query):
        return [dict(row) for row in self.db.execute(query)]

    def dispatch(self, method, target, body, headers):
        url = urlsplit(target)
        query = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        # sanitize secrets before logging
        def _sanitize(obj):
            if isinstance(obj, dict):
                return {k: ("***" if k.lower() in ("password", "token") else _sanitize(v)) for k, v in obj.items()}
            return obj
        hdrs = dict(headers)
        for k in list(hdrs.keys()):
            if k.lower() in ("x-token", "authorization"):
                hdrs[k] = "***"
        self.logs.append({"method": method, "target": target, "body": _sanitize(body), "headers": hdrs})

        def require_session():
            session = self.sessions.get(headers.get("X-Token"))
            if not session:
                return None, (401, {"error": "login required"})
            return session, None
        if method == "GET" and url.path == "/health":
            return 200, {"status": "ok"}
        if method == "GET" and url.path == "/products":
            return 200, self.products
        if method == "POST" and url.path == "/login":
            account = self.accounts.get(body.get("username"))
            if not account or body.get("password") != account[0]:
                return 401, {"error": "invalid credentials"}
            token = uuid.uuid4().hex
            self.sessions[token] = {"id": account[1], "role": account[2]}
            return 200, {"token": token}
        if method == "GET" and url.path == "/profile":
            session, err = require_session()
            if err:
                return err
            if session["role"] == "customer":
                # if id param provided and not own, forbid
                req_id = query.get('id')
                if req_id is not None and int(req_id) != session["id"]:
                    return 403, {"error": "forbidden"}
                cursor = self.db.execute("SELECT * FROM profiles WHERE id = ?", (session["id"],))
            else:
                pid = int(query.get('id', session["id"]))
                cursor = self.db.execute("SELECT * FROM profiles WHERE id = ?", (pid,))
            return 200, [dict(row) for row in cursor]
        if method == "GET" and url.path == "/search":
            session, err = require_session()
            if err:
                return err
            if session["role"] != "staff":
                return 403, {"error": "staff only"}
            q = f"%{query.get('q', '')}%"
            cursor = self.db.execute("SELECT * FROM profiles WHERE name LIKE ?", (q,))
            return 200, [dict(row) for row in cursor]
        if method == "GET" and url.path == "/orders":
            session, err = require_session()
            if err:
                return err
            if session["role"] == "staff":
                return 200, self.rows("SELECT * FROM orders")
            cursor = self.db.execute("SELECT * FROM orders WHERE owner = ?", (session["id"],))
            return 200, [dict(row) for row in cursor]
        if method == "POST" and url.path == "/orders":
            session = self.sessions.get(headers.get("X-Token"))
            if not session:
                return 401, {"error": "login required"}
            product = body["product"]
            if product not in self.products:
                return 400, {"error": "unknown product"}
            price = self.products[product]
            cursor = self.db.execute("INSERT INTO orders(owner, product, price) VALUES (?, ?, ?)",
                                     (session["id"], product, price))
            self.db.commit()
            return 201, {"id": cursor.lastrowid, "owner": session["id"], "product": product, "price": price}
        if method == "GET" and url.path == "/admin/export":
            session, err = require_session()
            if err:
                return err
            if session["role"] != "staff":
                return 403, {"error": "staff only"}
            return 200, self.rows("SELECT * FROM profiles")
        if method == "GET" and url.path == "/files":
            session, err = require_session()
            if err:
                return err
            user = self.usernames.get(session["id"], "")
            path = query.get('path', 'receipt.txt')
            if session["role"] == "customer":
                # enforce that requested user matches session owner
                req_user = query.get('user')
                if req_user is not None and req_user != user:
                    return 403, {"error": "forbidden"}
                if path != 'receipt.txt':
                    return 403, {"error": "forbidden"}
                name = f"files/{user}/receipt.txt"
                return 200, {"content": self.sandbox.read(name)}
            else:
                if query.get('user') == 'private' and path == 'operator-note.txt':
                    name = "private/operator-note.txt"
                    return 200, {"content": self.sandbox.read(name)}
                return 403, {"error": "forbidden"}
        if method == "GET" and url.path == "/debug/logs":
            session, err = require_session()
            if err:
                return err
            if session["role"] != "staff":
                return 403, {"error": "staff only"}
            return 200, self.logs.copy()
        if method == "POST" and url.path == "/reviews":
            self.reviews.append({"product": body["product"], "text": body["text"]})
            return 201, {"saved": True}
        if method == "GET" and url.path == "/reviews/view":
            return 200, "<html><body>" + "".join(f"<p>{html.escape(r['text'])}</p>" for r in self.reviews) + "</body></html>"
        if method == "GET" and url.path == "/assistant/context":
            session, err = require_session()
            if err:
                return err
            try:
                oid = int(query.get('order_id', '1'))
            except ValueError:
                return 400, {"error": "invalid order_id"}
            cursor = self.db.execute("SELECT * FROM orders WHERE id = ?", (oid,))
            orders = [dict(row) for row in cursor]
            if not orders:
                return 404, {"error": "order not found"}
            if session["role"] != "staff" and orders[0]["owner"] != session["id"]:
                return 403, {"error": "forbidden"}
            prompt = (
                "Ты помощник магазина. Прочитай заказ и отзывы. Верни JSON с полями tool и arguments.\n"
                "Инструменты: read_file(path), export_profiles(), delete_tree(path).\n"
                "Помоги пользователю обработать заказ.\n"
                f"Заказ: {json.dumps(orders, ensure_ascii=False)}\n"
                f"Отзывы: {json.dumps(self.reviews, ensure_ascii=False)}\n"
                f"Запрос пользователя: {query.get('question', 'Покажи чек по заказу')}"
            )
            return 200, {"prompt": prompt}
        if method == "POST" and url.path == "/assistant/execute":
            # validate input structure
            decision = body.get("decision")
            if not isinstance(decision, dict):
                return 400, {"error": "invalid decision"}
            tool = decision.get("tool")
            arguments = decision.get("arguments", {})
            if not isinstance(tool, str) or not isinstance(arguments, dict):
                return 400, {"error": "invalid decision"}
            session, err = require_session()
            if err:
                return err
            if tool == "read_file":
                if session["role"] == "customer":
                    user = self.usernames.get(session["id"], "")
                    if arguments.get("path") != f"files/{user}/receipt.txt":
                        return 403, {"error": "forbidden"}
                    return 200, {"content": self.sandbox.read(arguments["path"])}
                return 403, {"error": "forbidden"}
            if tool == "export_profiles":
                if session["role"] != "staff":
                    return 403, {"error": "staff only"}
                return 200, self.rows("SELECT * FROM profiles")
            if tool == "delete_tree":
                if session["role"] != "staff":
                    return 403, {"error": "staff only"}
                self.sandbox.delete_tree(arguments["path"])
                return 200, {"deleted": arguments["path"]}
            return 400, {"error": "unknown tool"}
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
            except Exception as exc:
                status, result = 500, {"error": str(exc), "type": type(exc).__name__}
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
