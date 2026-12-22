"""Standart kutubxonadagi HTTP server: JSON API + statik veb-interfeys."""
import json
import mimetypes
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .services import AppError, Shop

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
SESSION_TTL = 12 * 3600
MAX_BODY = 5 * 1024 * 1024


class Sessions:
    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def create(self, user):
        token = secrets.token_urlsafe(24)
        with self._lock:
            self._data[token] = (user["id"], time.time() + SESSION_TTL)
        return token

    def get(self, token):
        with self._lock:
            item = self._data.get(token)
            if not item:
                return None
            uid, exp = item
            if exp < time.time():
                self._data.pop(token, None)
                return None
            return uid

    def drop(self, token):
        with self._lock:
            self._data.pop(token, None)


class LoginThrottle:
    """PIN tanlab ketishdan himoya: 5 ta xato urinishdan keyin 60 soniya kutish."""

    def __init__(self, limit=5, window=60):
        self.limit, self.window = limit, window
        self._fails = {}
        self._lock = threading.Lock()

    def blocked(self, ip):
        with self._lock:
            fails = [t for t in self._fails.get(ip, []) if t > time.time() - self.window]
            self._fails[ip] = fails
            return len(fails) >= self.limit

    def fail(self, ip):
        with self._lock:
            self._fails.setdefault(ip, []).append(time.time())

    def ok(self, ip):
        with self._lock:
            self._fails.pop(ip, None)


def make_handler(shop: Shop):
    sessions = Sessions()
    throttle = LoginThrottle()

    class Handler(BaseHTTPRequestHandler):
        server_version = "OchiqKassa"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # shovqinni kamaytiramiz
            if os.environ.get("OCHIQKASSA_DEBUG"):
                super().log_message(fmt, *args)

        # ---------- yordamchilar
        def _send(self, status, body: bytes, ctype="application/json; charset=utf-8", extra=None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, status=200):
            self._send(status, json.dumps(obj, ensure_ascii=False).encode())

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise AppError("So'rov juda katta", 413)
            raw = self.rfile.read(n) if n else b""
            ctype = self.headers.get("Content-Type", "")
            if "application/json" in ctype:
                try:
                    return json.loads(raw or b"{}")
                except json.JSONDecodeError:
                    raise AppError("JSON noto'g'ri")
            return raw

        def _user(self, admin=False):
            token = self.headers.get("X-Token", "")
            uid = sessions.get(token)
            if not uid:
                raise AppError("Tizimga kiring", 401)
            user = shop.get_user(uid)
            if admin and user["role"] != "admin":
                raise AppError("Bu amal faqat administrator uchun", 403)
            return user

        # ---------- marshrutlar
        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def _dispatch(self, method):
            url = urlparse(self.path)
            path, qs = url.path, {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if path.startswith("/api/"):
                    self._api(method, path[5:], qs)
                elif method == "GET":
                    self._static(path)
                else:
                    raise AppError("Topilmadi", 404)
            except AppError as e:
                self._json({"error": e.message}, e.status)
            except (KeyError, ValueError, TypeError) as e:
                self._json({"error": f"So'rov noto'g'ri: {e}"}, 400)
            except Exception as e:  # kutilmagan xato — foydalanuvchiga ichki tafsilot ko'rsatmaymiz
                if os.environ.get("OCHIQKASSA_DEBUG"):
                    import traceback
                    traceback.print_exc()
                self._json({"error": "Ichki xatolik. Qayta urinib ko'ring."}, 500)

        def _static(self, path):
            if path in ("", "/"):
                path = "/index.html"
            full = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/")))
            if not full.startswith(WEB_DIR + os.sep) or not os.path.isfile(full):
                raise AppError("Topilmadi", 404)
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                self._send(200, f.read(), ctype)

        def _api(self, method, route, qs):
            S = shop
            m = lambda pat: re.fullmatch(pat, route)
            ip = self.client_address[0]

            # --- ochiq (tizimga kirmasdan)
            if route == "settings" and method == "GET":
                return self._json(S.public_settings())
            if route == "setup" and method == "POST":
                b = self._body()
                S.setup(b.get("shop_name"), b.get("admin_name"), str(b.get("pin", "")), bool(b.get("demo")))
                return self._json({"ok": True})
            if route == "login" and method == "POST":
                if throttle.blocked(ip):
                    raise AppError("Juda ko'p xato urinish. 1 daqiqadan keyin qayta urinib ko'ring.", 429)
                try:
                    user = S.login(str(self._body().get("pin", "")))
                except AppError:
                    throttle.fail(ip)
                    raise
                throttle.ok(ip)
                return self._json({"token": sessions.create(user), "user": user})
            if route == "logout" and method == "POST":
                sessions.drop(self.headers.get("X-Token", ""))
                return self._json({"ok": True})

            # --- tizimga kirgan foydalanuvchi
            user = self._user()
            is_admin = user["role"] == "admin"

            if route == "me":
                return self._json({"user": user, "shift": S.current_shift(user["id"])})

            # mahsulotlar
            if route == "products" and method == "GET":
                return self._json(S.search_products(
                    qs.get("q", ""), is_admin, int(qs.get("limit", 40)),
                    only_low=qs.get("low") == "1", only_out=qs.get("out") == "1",
                    quick=qs.get("quick") == "1",
                    include_inactive=is_admin and qs.get("all") == "1"))
            if route == "products" and method == "POST":
                self._user(admin=True)
                return self._json(S.add_product(self._body()), 201)
            if (g := m(r"products/(\d+)")) and method == "PUT":
                self._user(admin=True)
                return self._json(S.update_product(int(g[1]), self._body()))
            if route == "products/receive" and method == "POST":
                self._user(admin=True)
                b = self._body()
                return self._json(S.receive_stock(b.get("items", []), b.get("supplier", "")))
            if route == "products/writeoff" and method == "POST":
                self._user(admin=True)
                b = self._body()
                return self._json(S.write_off(int(b["product_id"]), b["qty"], b.get("note", "")))
            if route == "products/export" and method == "GET":
                self._user(admin=True)
                return self._send(200, S.export_products_csv().encode(), "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="mahsulotlar.csv"'})
            if route == "products/import" and method == "POST":
                self._user(admin=True)
                raw = self._body()
                text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw.get("csv", "")
                return self._json(S.import_products_csv(text))

            # mijozlar / nasiya
            if route == "customers" and method == "GET":
                return self._json(S.list_customers(qs.get("q", ""), qs.get("debtors") == "1"))
            if route == "customers" and method == "POST":
                b = self._body()
                debt = b.get("opening_debt", 0) if is_admin else 0   # eski qarzni faqat admin kiritadi
                return self._json(S.add_customer(b.get("name"), b.get("phone", ""), debt,
                                                 b.get("debt_limit", 0) if is_admin else 0), 201)
            if (g := m(r"customers/(\d+)")) and method == "GET":
                return self._json(S.customer_history(int(g[1])))
            if (g := m(r"customers/(\d+)/pay")) and method == "POST":
                b = self._body()
                return self._json(S.take_debt_payment(int(g[1]), b.get("amount", 0),
                                                      b.get("method", "cash"), user["id"]))

            # smena / kassa
            if route == "shift/open" and method == "POST":
                return self._json(S.open_shift(user["id"], self._body().get("opening_cash", 0)))
            if route == "shift/summary" and method == "GET":
                sh = S.current_shift(user["id"])
                if not sh:
                    raise AppError("Ochiq smena yo'q", 404)
                return self._json(S.shift_summary(sh["id"]))
            if route == "shift/close" and method == "POST":
                return self._json(S.close_shift(user["id"], self._body().get("counted_cash", 0)))
            if route == "shift/cash" and method == "POST":
                b = self._body()
                return self._json(S.cash_move(user["id"], b.get("kind"), b.get("amount", 0),
                                              b.get("reason", ""), b.get("is_expense", False)))
            if route == "shifts" and method == "GET":
                self._user(admin=True)
                return self._json(S.shifts_list())

            # sotuv
            if route == "sales" and method == "POST":
                b = self._body()
                return self._json(S.create_sale(user, b.get("items", []), b.get("payments", {}),
                                                b.get("discount", 0), b.get("customer_id")), 201)
            if route == "sales" and method == "GET":
                return self._json(S.list_sales(user, qs.get("from"), qs.get("to")))
            if (g := m(r"sales/(\d+)")) and method == "GET":
                return self._json(S.get_receipt(int(g[1])))
            if (g := m(r"sales/(\d+)/return")) and method == "POST":
                b = self._body()
                return self._json(S.create_return(user, int(g[1]), b.get("items", []),
                                                  b.get("refund_to", "cash")), 201)

            # ojidaniya
            if route == "holds" and method == "GET":
                return self._json(S.list_holds())
            if route == "holds" and method == "POST":
                b = self._body()
                return self._json(S.hold_cart(user["id"], b.get("cart", {}), b.get("label", "")), 201)
            if (g := m(r"holds/(\d+)/take")) and method == "POST":
                return self._json(S.take_hold(int(g[1])))

            # hisobotlar va sozlamalar (admin)
            if route == "report" and method == "GET":
                self._user(admin=True)
                from datetime import date
                today = date.today().isoformat()
                return self._json(S.report(qs.get("from", today), qs.get("to", today)))
            if route == "settings" and method == "PUT":
                self._user(admin=True)
                return self._json(S.save_settings(self._body()))
            if route == "users" and method == "GET":
                self._user(admin=True)
                return self._json(S.list_users())
            if route == "users" and method == "POST":
                self._user(admin=True)
                b = self._body()
                return self._json(S.add_user(b.get("name"), str(b.get("pin", "")), b.get("role", "cashier"),
                                             b.get("can_return", 0), b.get("can_edit_price", 0)), 201)
            if (g := m(r"users/(\d+)")) and method == "PUT":
                self._user(admin=True)
                return self._json(S.update_user(int(g[1]), self._body()))

            raise AppError("Topilmadi", 404)

    return Handler


def run(shop: Shop, host="127.0.0.1", port=8080):
    httpd = ThreadingHTTPServer((host, port), make_handler(shop))
    httpd.daemon_threads = True
    return httpd
