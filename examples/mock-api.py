#!/usr/bin/env python3
"""Local mock API matching sample-api-test.jmx. Binds to 127.0.0.1 only.

Lets you try the whole workflow (validate -> smoke -> load -> analyze -> report)
without touching a real system:

    python3 mock-api.py [--port 8089] [--latency-ms 20] [--error-pct 0]

Endpoints (prefix /api): POST /auth/login, GET /products, GET /products/{id},
POST /orders, GET /orders/{id}. Accepts any username whose password starts with
"mock-password". Standard library only. Not a benchmark target: it measures nothing
but your load generator and Python's http.server.
"""
import argparse
import itertools
import json
import random
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PRODUCTS = [{"id": i, "name": f"Product {i}", "price": round(5 + i * 1.5, 2)} for i in range(1, 21)]
ORDERS = {}
ORDER_SEQ = itertools.count(1000)
OPTS = {"latency_ms": 20, "error_pct": 0.0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None

    def _delay_and_maybe_fail(self):
        time.sleep(max(0.0, random.gauss(OPTS["latency_ms"], OPTS["latency_ms"] / 4.0)) / 1000.0)
        if random.random() * 100 < OPTS["error_pct"]:
            self._send(500, {"error": "injected failure"})
            return True
        return False

    def _authorized(self):
        if re.fullmatch(r"Bearer mock-token-\w+", self.headers.get("Authorization", "")):
            return True
        self._send(401, {"error": "missing or invalid bearer token"})
        return False

    def do_POST(self):
        data = self._body()
        if self._delay_and_maybe_fail():
            return
        if data is None:
            return self._send(400, {"error": "invalid JSON"})
        if self.path == "/api/auth/login":
            if str(data.get("password", "")).startswith("mock-password") and data.get("username"):
                return self._send(200, {"token": f"mock-token-{data['username']}", "expiresIn": 3600})
            return self._send(401, {"error": "bad credentials"})
        if self.path == "/api/orders":
            if not self._authorized():
                return
            if not isinstance(data.get("productId"), int) or not 1 <= data["productId"] <= len(PRODUCTS):
                return self._send(422, {"error": "unknown productId"})
            oid = next(ORDER_SEQ)
            ORDERS[oid] = {"orderId": oid, "status": "CREATED", "productId": data["productId"]}
            return self._send(201, ORDERS[oid])
        self._send(404, {"error": "not found"})

    def do_GET(self):
        if self._delay_and_maybe_fail():
            return
        if not self.path.startswith("/api/") or not self._authorized():
            if not self.path.startswith("/api/"):
                self._send(404, {"error": "not found"})
            return
        if self.path == "/api/products":
            return self._send(200, {"items": PRODUCTS, "total": len(PRODUCTS)})
        m = re.fullmatch(r"/api/products/(\d+)", self.path)
        if m and 1 <= int(m.group(1)) <= len(PRODUCTS):
            return self._send(200, PRODUCTS[int(m.group(1)) - 1])
        m = re.fullmatch(r"/api/orders/(\d+)", self.path)
        if m and int(m.group(1)) in ORDERS:
            return self._send(200, ORDERS[int(m.group(1))])
        self._send(404, {"error": "not found"})


def main():
    ap = argparse.ArgumentParser(description="Local mock API for sample-api-test.jmx")
    ap.add_argument("--port", type=int, default=8089)
    ap.add_argument("--latency-ms", type=float, default=20)
    ap.add_argument("--error-pct", type=float, default=0.0)
    a = ap.parse_args()
    OPTS.update(latency_ms=a.latency_ms, error_pct=a.error_pct)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    server.daemon_threads = True
    print(f"mock API on http://127.0.0.1:{a.port}/api  (latency ~{a.latency_ms} ms, injected errors {a.error_pct}%)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
