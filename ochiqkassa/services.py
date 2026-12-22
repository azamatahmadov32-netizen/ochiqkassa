"""Kassa biznes-mantiqi. HTTP'dan mustaqil, shuning uchun osongina test qilinadi."""
import csv
import hashlib
import hmac
import io
import json
import os
import secrets
from datetime import datetime, timedelta

from .db import Database
from .textutil import normalize


class AppError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato (HTTP 400/403/404)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _hash_pin(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 120_000).hex()


def _round_money(x: float) -> int:
    return int(round(x))


class Shop:
    def __init__(self, db: Database):
        self.db = db

    # ------------------------------------------------------------ sozlamalar
    def get_setting(self, key, default=""):
        row = self.db.one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.db.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def public_settings(self):
        return {
            "shop_name": self.get_setting("shop_name", "Mening do'konim"),
            "receipt_width": int(self.get_setting("receipt_width", "58")),
            "receipt_footer": self.get_setting("receipt_footer", "Xaridingiz uchun rahmat!"),
            "needs_setup": self.db.one("SELECT COUNT(*) c FROM users")["c"] == 0,
        }

    def save_settings(self, data):
        if "shop_name" in data:
            name = str(data["shop_name"]).strip()
            if not name:
                raise AppError("Do'kon nomi bo'sh bo'lmasligi kerak")
            self.set_setting("shop_name", name)
        if "receipt_width" in data:
            if int(data["receipt_width"]) not in (58, 80):
                raise AppError("Chek kengligi 58 yoki 80 mm bo'lishi kerak")
            self.set_setting("receipt_width", int(data["receipt_width"]))
        if "receipt_footer" in data:
            self.set_setting("receipt_footer", str(data["receipt_footer"])[:120])
        return self.public_settings()

    # ------------------------------------------------------------ xodimlar
    def setup(self, shop_name, admin_name, pin, demo=False):
        if self.db.one("SELECT COUNT(*) c FROM users")["c"] > 0:
            raise AppError("Dastur allaqachon sozlangan", 403)
        self._check_pin(pin)
        with self.db.transaction():
            self.set_setting("shop_name", (shop_name or "Mening do'konim").strip())
            self._insert_user(admin_name or "Administrator", pin, "admin", 1, 1)
        if demo:
            from .demo import load_demo
            load_demo(self)

    @staticmethod
    def _check_pin(pin):
        if not (isinstance(pin, str) and pin.isdigit() and len(pin) == 4):
            raise AppError("PIN-kod 4 ta raqamdan iborat bo'lishi kerak")

    def _insert_user(self, name, pin, role, can_return, can_edit_price):
        salt = secrets.token_hex(16)
        # PIN takrorlanmasligi kerak (PIN bilan kiriladi)
        for u in self.db.all("SELECT salt, pin_hash FROM users WHERE active=1"):
            if hmac.compare_digest(_hash_pin(pin, u["salt"]), u["pin_hash"]):
                raise AppError("Bu PIN-kod boshqa xodimda bor, boshqasini tanlang")
        cur = self.db.execute(
            "INSERT INTO users(name,salt,pin_hash,role,can_return,can_edit_price) VALUES(?,?,?,?,?,?)",
            (name.strip(), salt, _hash_pin(pin, salt), role, int(can_return), int(can_edit_price)),
        )
        return cur.lastrowid

    def login(self, pin):
        for u in self.db.all("SELECT * FROM users WHERE active=1"):
            if hmac.compare_digest(_hash_pin(pin or "", u["salt"]), u["pin_hash"]):
                return self.user_view(u)
        raise AppError("PIN-kod noto'g'ri", 401)

    @staticmethod
    def user_view(u):
        return {
            "id": u["id"], "name": u["name"], "role": u["role"],
            "can_return": bool(u["can_return"]) or u["role"] == "admin",
            "can_edit_price": bool(u["can_edit_price"]) or u["role"] == "admin",
        }

    def get_user(self, user_id):
        u = self.db.one("SELECT * FROM users WHERE id=? AND active=1", (user_id,))
        if not u:
            raise AppError("Xodim topilmadi", 401)
        return self.user_view(u)

    def list_users(self):
        return self.db.all(
            "SELECT id,name,role,can_return,can_edit_price,active FROM users ORDER BY id")

    def add_user(self, name, pin, role="cashier", can_return=0, can_edit_price=0):
        self._check_pin(pin)
        if role not in ("admin", "cashier"):
            raise AppError("Noto'g'ri rol")
        if not (name or "").strip():
            raise AppError("Ism kiriting")
        with self.db.transaction():
            uid = self._insert_user(name, pin, role, can_return, can_edit_price)
        return {"id": uid}

    def update_user(self, user_id, data):
        u = self.db.one("SELECT * FROM users WHERE id=?", (user_id,))
        if not u:
            raise AppError("Xodim topilmadi", 404)
        with self.db.transaction():
            if "pin" in data and data["pin"]:
                self._check_pin(data["pin"])
                for o in self.db.all("SELECT salt,pin_hash FROM users WHERE active=1 AND id<>?", (user_id,)):
                    if hmac.compare_digest(_hash_pin(data["pin"], o["salt"]), o["pin_hash"]):
                        raise AppError("Bu PIN-kod boshqa xodimda bor")
                salt = secrets.token_hex(16)
                self.db.execute("UPDATE users SET salt=?, pin_hash=? WHERE id=?",
                                (salt, _hash_pin(data["pin"], salt), user_id))
            for f in ("can_return", "can_edit_price", "active"):
                if f in data:
                    if f == "active" and not data[f] and u["role"] == "admin":
                        n = self.db.one("SELECT COUNT(*) c FROM users WHERE role='admin' AND active=1 AND id<>?",
                                        (user_id,))["c"]
                        if n == 0:
                            raise AppError("Oxirgi administratorni o'chirib bo'lmaydi")
                    self.db.execute(f"UPDATE users SET {f}=? WHERE id=?", (int(bool(data[f])), user_id))
            if data.get("name"):
                self.db.execute("UPDATE users SET name=? WHERE id=?", (data["name"].strip(), user_id))
        return {"ok": True}

    # ------------------------------------------------------------ mahsulotlar
    @staticmethod
    def _strip_cost(p):
        p = dict(p)
        p.pop("cost", None)
        p.pop("name_norm", None)
        return p

    def _product_view(self, p, is_admin):
        if not is_admin:
            return self._strip_cost(p)
        p = dict(p)
        p.pop("name_norm", None)
        return p

    def search_products(self, q="", is_admin=False, limit=40, only_low=False, only_out=False,
                        quick=False, include_inactive=False):
        q = (q or "").strip()
        sql = "SELECT * FROM products WHERE 1=1"
        params = []
        if not include_inactive:
            sql += " AND active=1"
        if quick:
            sql += " AND quick=1"
        if only_out:
            sql += " AND stock<=0"
        if only_low:
            sql += " AND stock>0 AND stock<=min_stock AND min_stock>0"
        if q:
            exact = self.db.one("SELECT * FROM products WHERE barcode=? AND active=1", (q,))
            if exact:
                return [self._product_view(exact, is_admin)]
            for word in normalize(q).split():
                sql += " AND (name_norm LIKE ? OR barcode LIKE ?)"
                params += [f"%{word}%", f"%{word}%"]
        sql += " ORDER BY name_norm LIMIT ?"
        params.append(int(limit))
        return [self._product_view(p, is_admin) for p in self.db.all(sql, params)]

    def get_product(self, pid):
        p = self.db.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            raise AppError("Mahsulot topilmadi", 404)
        return p

    @staticmethod
    def _clean_product(data, partial=False):
        out = {}
        if "name" in data or not partial:
            name = (data.get("name") or "").strip()
            if not name:
                raise AppError("Mahsulot nomini kiriting")
            out["name"] = name
            out["name_norm"] = normalize(name)
        if "barcode" in data:
            b = (data.get("barcode") or "").strip()
            out["barcode"] = b or None
        for f in ("cost", "price"):
            if f in data or not partial:
                v = int(data.get(f) or 0)
                if v < 0:
                    raise AppError("Narx manfiy bo'lishi mumkin emas")
                out[f] = v
        for f in ("stock", "min_stock"):
            if f in data or not partial:
                out[f] = float(data.get(f) or 0)
        for f in ("category", "unit"):
            if f in data or not partial:
                out[f] = (data.get(f) or ("dona" if f == "unit" else "")).strip()
        if "quick" in data:
            out["quick"] = int(bool(data["quick"]))
        if "active" in data:
            out["active"] = int(bool(data["active"]))
        return out

    def add_product(self, data):
        d = self._clean_product(data)
        cols = ",".join(d)
        with self.db.transaction():
            try:
                cur = self.db.execute(
                    f"INSERT INTO products({cols}) VALUES({','.join('?' * len(d))})", list(d.values()))
            except Exception as e:  # sqlite3.IntegrityError
                if "UNIQUE" in str(e):
                    raise AppError("Bu shtrix-kod boshqa mahsulotda bor")
                raise
            pid = cur.lastrowid
            if d.get("stock"):
                self._stock_move(pid, d["stock"], "adjust", "Boshlang'ich qoldiq")
        return {"id": pid}

    def update_product(self, pid, data):
        self.get_product(pid)
        d = self._clean_product(data, partial=True)
        if "stock" in d:  # qoldiqni faqat kirim/hisobdan chiqarish orqali o'zgartiramiz
            del d["stock"]
        if not d:
            return {"ok": True}
        sets = ",".join(f"{k}=?" for k in d)
        with self.db.transaction():
            try:
                self.db.execute(f"UPDATE products SET {sets} WHERE id=?", list(d.values()) + [pid])
            except Exception as e:
                if "UNIQUE" in str(e):
                    raise AppError("Bu shtrix-kod boshqa mahsulotda bor")
                raise
        return {"ok": True}

    def _stock_move(self, pid, qty, kind, note="", supplier=""):
        self.db.execute(
            "INSERT INTO stock_moves(product_id,qty,kind,note,supplier,created_at) VALUES(?,?,?,?,?,?)",
            (pid, qty, kind, note, supplier, now()))

    def receive_stock(self, items, supplier=""):
        """Kirim: qoldiq oshadi, kelish narxi yangilanadi (so'nggi narx)."""
        if not items:
            raise AppError("Kirim uchun mahsulot tanlang")
        with self.db.transaction():
            for it in items:
                qty = float(it.get("qty") or 0)
                if qty <= 0:
                    raise AppError("Miqdor noldan katta bo'lishi kerak")
                p = self.get_product(int(it["product_id"]))
                cost = int(it.get("cost") or p["cost"])
                self.db.execute("UPDATE products SET stock=stock+?, cost=? WHERE id=?",
                                (qty, cost, p["id"]))
                self._stock_move(p["id"], qty, "receive", supplier=supplier)
        return {"ok": True}

    def write_off(self, pid, qty, note=""):
        qty = float(qty)
        p = self.get_product(pid)
        if qty <= 0 or qty > p["stock"] + 1e-9:
            raise AppError("Hisobdan chiqariladigan miqdor noto'g'ri")
        with self.db.transaction():
            self.db.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, pid))
            self._stock_move(pid, -qty, "writeoff", note or "Hisobdan chiqarish")
        return {"ok": True}

    def export_products_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["shtrix-kod", "nomi", "kategoriya", "birlik", "kelish_narxi", "sotish_narxi", "qoldiq", "minimal_qoldiq"])
        for p in self.db.all("SELECT * FROM products WHERE active=1 ORDER BY name_norm"):
            w.writerow([p["barcode"] or "", p["name"], p["category"], p["unit"],
                        p["cost"], p["price"], p["stock"], p["min_stock"]])
        return "\ufeff" + buf.getvalue()  # Excel o'zbekcha harflarni to'g'ri ochishi uchun BOM

    def import_products_csv(self, text):
        text = text.lstrip("\ufeff")
        sample = text[:2048]
        delim = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        added = updated = 0
        errors = []
        with self.db.transaction():
            for i, row in enumerate(reader, start=2):
                try:
                    data = {
                        "barcode": row.get("shtrix-kod", ""),
                        "name": row.get("nomi", ""),
                        "category": row.get("kategoriya", ""),
                        "unit": row.get("birlik", "") or "dona",
                        "cost": int(float(row.get("kelish_narxi") or 0)),
                        "price": int(float(row.get("sotish_narxi") or 0)),
                        "stock": float(row.get("qoldiq") or 0),
                        "min_stock": float(row.get("minimal_qoldiq") or 0),
                    }
                    d = self._clean_product(data)
                    existing = self.db.one("SELECT id FROM products WHERE barcode=?", (d["barcode"],)) \
                        if d.get("barcode") else None
                    if existing:
                        d.pop("stock", None)
                        sets = ",".join(f"{k}=?" for k in d)
                        self.db.execute(f"UPDATE products SET {sets} WHERE id=?",
                                        list(d.values()) + [existing["id"]])
                        updated += 1
                    else:
                        cols = ",".join(d)
                        cur = self.db.execute(
                            f"INSERT INTO products({cols}) VALUES({','.join('?' * len(d))})",
                            list(d.values()))
                        if d.get("stock"):
                            self._stock_move(cur.lastrowid, d["stock"], "adjust", "Importdan")
                        added += 1
                except (AppError, ValueError) as e:
                    errors.append(f"{i}-qator: {getattr(e, 'message', e)}")
        return {"added": added, "updated": updated, "errors": errors[:20]}

    # ------------------------------------------------------------ mijozlar
    def list_customers(self, q="", only_debtors=False):
        sql, params = "SELECT * FROM customers WHERE 1=1", []
        if only_debtors:
            sql += " AND debt>0"
        for word in normalize(q).split():
            sql += " AND (name_norm LIKE ? OR phone LIKE ?)"
            params += [f"%{word}%", f"%{word}%"]
        sql += " ORDER BY debt DESC, name_norm LIMIT 200"
        return self.db.all(sql, params)

    def add_customer(self, name, phone="", opening_debt=0, debt_limit=0, user_id=None):
        name = (name or "").strip()
        if not name:
            raise AppError("Mijoz ismini kiriting")
        opening_debt = int(opening_debt or 0)
        if opening_debt < 0:
            raise AppError("Boshlang'ich qarz manfiy bo'lmaydi")
        with self.db.transaction():
            cur = self.db.execute(
                "INSERT INTO customers(name,name_norm,phone,debt_limit) VALUES(?,?,?,?)",
                (name, normalize(name), (phone or "").strip(), int(debt_limit or 0)))
            cid = cur.lastrowid
            if opening_debt:
                self._debt_entry(cid, "opening", opening_debt, note="Daftardan ko'chirilgan qarz")
        return {"id": cid}

    def _debt_entry(self, cid, kind, amount, method=None, sale_id=None, shift_id=None, note=""):
        self.db.execute("UPDATE customers SET debt=debt+? WHERE id=?", (amount, cid))
        bal = self.db.one("SELECT debt FROM customers WHERE id=?", (cid,))["debt"]
        self.db.execute(
            "INSERT INTO debt_entries(customer_id,kind,amount,method,sale_id,shift_id,balance_after,note,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (cid, kind, amount, method, sale_id, shift_id, bal, note, now()))
        return bal

    def customer_history(self, cid):
        c = self.db.one("SELECT * FROM customers WHERE id=?", (cid,))
        if not c:
            raise AppError("Mijoz topilmadi", 404)
        c["entries"] = self.db.all(
            "SELECT * FROM debt_entries WHERE customer_id=? ORDER BY id DESC LIMIT 300", (cid,))
        return c

    def take_debt_payment(self, cid, amount, method, user_id):
        amount = int(amount)
        if amount <= 0:
            raise AppError("To'lov summasi noldan katta bo'lishi kerak")
        if method not in ("cash", "card"):
            raise AppError("To'lov turi noto'g'ri")
        c = self.db.one("SELECT * FROM customers WHERE id=?", (cid,))
        if not c:
            raise AppError("Mijoz topilmadi", 404)
        if amount > c["debt"]:
            raise AppError(f"Qarz {c['debt']} so'm, undan ko'p to'lov qabul qilib bo'lmaydi")
        shift = self.current_shift(user_id)
        if method == "cash" and not shift:
            raise AppError("Naqd pul qabul qilish uchun avval smenani oching")
        with self.db.transaction():
            bal = self._debt_entry(cid, "payment", -amount, method=method,
                                   shift_id=shift["id"] if shift else None, note="Qarz to'lovi")
        return {"balance": bal}

    # ------------------------------------------------------------ smena
    def current_shift(self, user_id):
        return self.db.one(
            "SELECT * FROM shifts WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 1", (user_id,))

    def open_shift(self, user_id, opening_cash):
        if self.current_shift(user_id):
            raise AppError("Smena allaqachon ochiq")
        opening_cash = int(opening_cash or 0)
        if opening_cash < 0:
            raise AppError("Kassadagi pul manfiy bo'lmaydi")
        with self.db.transaction():
            cur = self.db.execute(
                "INSERT INTO shifts(user_id,opened_at,opening_cash) VALUES(?,?,?)",
                (user_id, now(), opening_cash))
        return self.shift_summary(cur.lastrowid)

    def shift_summary(self, shift_id):
        s = self.db.one("SELECT * FROM shifts WHERE id=?", (shift_id,))
        if not s:
            raise AppError("Smena topilmadi", 404)
        q = lambda sql: self.db.one(sql, (shift_id,))
        sale = q("SELECT COALESCE(SUM(paid_cash),0) cash, COALESCE(SUM(paid_card),0) card,"
                 " COALESCE(SUM(paid_debt),0) debt, COUNT(*) n FROM sales WHERE shift_id=? AND kind='sale'")
        ret = q("SELECT COALESCE(SUM(paid_cash),0) cash, COALESCE(SUM(paid_card),0) card,"
                " COALESCE(SUM(paid_debt),0) debt, COUNT(*) n FROM sales WHERE shift_id=? AND kind='return'")
        dp = self.db.all(
            "SELECT method, COALESCE(SUM(-amount),0) s FROM debt_entries "
            "WHERE shift_id=? AND kind='payment' GROUP BY method", (shift_id,))
        debt_cash = sum(r["s"] for r in dp if r["method"] == "cash")
        debt_card = sum(r["s"] for r in dp if r["method"] == "card")
        cin = q("SELECT COALESCE(SUM(amount),0) s FROM cash_moves WHERE shift_id=? AND kind='in'")["s"]
        cout = q("SELECT COALESCE(SUM(amount),0) s FROM cash_moves WHERE shift_id=? AND kind='out'")["s"]
        expected = (s["opening_cash"] + sale["cash"] + debt_cash + cin - cout - ret["cash"])
        return {
            "shift": s,
            "sales_count": sale["n"], "returns_count": ret["n"],
            "cash_sales": sale["cash"], "card_sales": sale["card"], "debt_sales": sale["debt"],
            "cash_returns": ret["cash"], "card_returns": ret["card"],
            "debt_payments_cash": debt_cash, "debt_payments_card": debt_card,
            "cash_in": cin, "cash_out": cout,
            "expected_cash": expected,
        }

    def close_shift(self, user_id, counted_cash):
        s = self.current_shift(user_id)
        if not s:
            raise AppError("Ochiq smena yo'q")
        counted_cash = int(counted_cash)
        if counted_cash < 0:
            raise AppError("Sanalgan pul manfiy bo'lmaydi")
        summ = self.shift_summary(s["id"])
        with self.db.transaction():
            self.db.execute(
                "UPDATE shifts SET status='closed', closed_at=?, expected_cash=?, counted_cash=? WHERE id=?",
                (now(), summ["expected_cash"], counted_cash, s["id"]))
        summ = self.shift_summary(s["id"])
        summ["counted_cash"] = counted_cash
        summ["difference"] = counted_cash - summ["expected_cash"]  # manfiy = kamomad
        return summ

    def cash_move(self, user_id, kind, amount, reason, is_expense=False):
        s = self.current_shift(user_id)
        if not s:
            raise AppError("Avval smenani oching")
        amount = int(amount)
        if amount <= 0:
            raise AppError("Summa noldan katta bo'lishi kerak")
        if kind not in ("in", "out"):
            raise AppError("Noto'g'ri tur")
        if not (reason or "").strip():
            raise AppError("Sababini yozing")
        if kind == "out" and amount > self.shift_summary(s["id"])["expected_cash"]:
            raise AppError("Kassada bunchalik pul yo'q")
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO cash_moves(shift_id,kind,amount,reason,is_expense,created_at) VALUES(?,?,?,?,?,?)",
                (s["id"], kind, amount, reason.strip(), int(bool(is_expense) and kind == "out"), now()))
        return self.shift_summary(s["id"])

    # ------------------------------------------------------------ sotuv
    def create_sale(self, user, items, payments, discount=0, customer_id=None):
        shift = self.current_shift(user["id"])
        if not shift:
            raise AppError("Sotish uchun avval smenani oching")
        if not items:
            raise AppError("Chek bo'sh")
        discount = int(discount or 0)
        if discount < 0:
            raise AppError("Chegirma manfiy bo'lmaydi")

        with self.db.transaction():
            lines, subtotal = [], 0
            need = {}
            for it in items:
                p = self.get_product(int(it["product_id"]))
                if not p["active"]:
                    raise AppError(f"«{p['name']}» sotuvdan olingan")
                qty = float(it["qty"])
                if qty <= 0:
                    raise AppError("Miqdor noldan katta bo'lishi kerak")
                if p["unit"] in ("dona", "qop", "quti", "pachka", "rulon") and abs(qty - round(qty)) > 1e-9:
                    raise AppError(f"«{p['name']}» butun sonda sotiladi")
                price = p["price"]
                if "price" in it and int(it["price"]) != p["price"]:
                    if not user["can_edit_price"]:
                        raise AppError("Narxni o'zgartirishga ruxsat yo'q", 403)
                    price = int(it["price"])
                    if price < 0:
                        raise AppError("Narx manfiy bo'lmaydi")
                need[p["id"]] = need.get(p["id"], 0) + qty
                if need[p["id"]] > p["stock"] + 1e-9:
                    raise AppError(
                        f"«{p['name']}» yetarli emas: qoldiq {p['stock']:g} {p['unit']}")
                line_total = _round_money(qty * price)
                subtotal += line_total
                lines.append((p, qty, price, line_total))

            if discount > subtotal:
                raise AppError("Chegirma chek summasidan katta bo'lishi mumkin emas")
            total = subtotal - discount

            cash = int(payments.get("cash") or 0)
            card = int(payments.get("card") or 0)
            debt = int(payments.get("debt") or 0)
            if min(cash, card, debt) < 0:
                raise AppError("To'lov summasi manfiy bo'lmaydi")
            non_cash = card + debt
            if non_cash > total:
                raise AppError("Karta va nasiya summasi jami summadan oshib ketdi")
            if cash + non_cash < total:
                raise AppError(f"To'lov yetarli emas: {total - cash - non_cash} so'm yetmayapti")
            applied_cash = total - non_cash   # ortiqcha naqd — qaytim
            change = cash - applied_cash

            customer = None
            if customer_id:
                customer = self.db.one("SELECT * FROM customers WHERE id=?", (int(customer_id),))
                if not customer:
                    raise AppError("Mijoz topilmadi", 404)
            if debt > 0:
                if not customer:
                    raise AppError("Nasiyaga sotish uchun mijozni tanlang")
                if customer["debt_limit"] and customer["debt"] + debt > customer["debt_limit"]:
                    raise AppError(
                        f"Qarz limiti oshib ketadi (limit {customer['debt_limit']} so'm, "
                        f"hozirgi qarz {customer['debt']} so'm)")

            cur = self.db.execute(
                "INSERT INTO sales(kind,shift_id,user_id,customer_id,subtotal,discount,total,"
                "paid_cash,paid_card,paid_debt,created_at) VALUES('sale',?,?,?,?,?,?,?,?,?,?)",
                (shift["id"], user["id"], customer["id"] if customer else None, subtotal, discount,
                 total, applied_cash, card, debt, now()))
            sale_id = cur.lastrowid
            for p, qty, price, line_total in lines:
                self.db.execute(
                    "INSERT INTO sale_items(sale_id,product_id,name,unit,qty,price,cost,line_total)"
                    " VALUES(?,?,?,?,?,?,?,?)",
                    (sale_id, p["id"], p["name"], p["unit"], qty, price, p["cost"], line_total))
                self.db.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, p["id"]))
                self._stock_move(p["id"], -qty, "sale", f"Chek №{sale_id}")
            if debt > 0:
                self._debt_entry(customer["id"], "sale", debt, sale_id=sale_id,
                                 shift_id=shift["id"], note=f"Chek №{sale_id}")
        receipt = self.get_receipt(sale_id)
        receipt["change"] = change
        receipt["tendered_cash"] = cash
        return receipt

    def get_receipt(self, sale_id):
        s = self.db.one(
            "SELECT s.*, u.name AS cashier, c.name AS customer_name, c.debt AS customer_debt "
            "FROM sales s JOIN users u ON u.id=s.user_id LEFT JOIN customers c ON c.id=s.customer_id "
            "WHERE s.id=?", (sale_id,))
        if not s:
            raise AppError("Chek topilmadi", 404)
        s["items"] = self.db.all("SELECT * FROM sale_items WHERE sale_id=? ORDER BY id", (sale_id,))
        return s

    def list_sales(self, user, date_from=None, date_to=None, limit=100):
        sql = ("SELECT s.id,s.kind,s.total,s.paid_cash,s.paid_card,s.paid_debt,s.created_at,"
               "u.name AS cashier, c.name AS customer_name FROM sales s "
               "JOIN users u ON u.id=s.user_id LEFT JOIN customers c ON c.id=s.customer_id WHERE 1=1")
        params = []
        if user["role"] != "admin":  # kassir faqat o'z smenasidagi cheklarni ko'radi
            sh = self.current_shift(user["id"])
            if not sh:
                return []
            sql += " AND s.shift_id=?"
            params.append(sh["id"])
        if date_from:
            sql += " AND s.created_at>=?"
            params.append(date_from + " 00:00:00")
        if date_to:
            sql += " AND s.created_at<=?"
            params.append(date_to + " 23:59:59")
        sql += " ORDER BY s.id DESC LIMIT ?"
        params.append(int(limit))
        return self.db.all(sql, params)

    def create_return(self, user, sale_id, items, refund_to="cash"):
        """Vozvrat. items: [{sale_item_id, qty}]. refund_to: cash | debt (mijoz qarzidan ayirish)."""
        if not user["can_return"]:
            raise AppError("Vozvrat qilishga ruxsat yo'q", 403)
        shift = self.current_shift(user["id"])
        if not shift:
            raise AppError("Vozvrat uchun avval smenani oching")
        sale = self.db.one("SELECT * FROM sales WHERE id=? AND kind='sale'", (sale_id,))
        if not sale:
            raise AppError("Chek topilmadi", 404)
        if not items:
            raise AppError("Qaytariladigan tovarni tanlang")
        with self.db.transaction():
            already = {}
            for r in self.db.all(
                    "SELECT si.name, si.product_id, SUM(si.qty) q FROM sale_items si "
                    "JOIN sales r ON r.id=si.sale_id WHERE r.kind='return' AND r.ref_sale_id=? "
                    "GROUP BY si.product_id", (sale_id,)):
                already[r["product_id"]] = r["q"]
            sub, lines = 0, []
            for it in items:
                si = self.db.one("SELECT * FROM sale_items WHERE id=? AND sale_id=?",
                                 (int(it["sale_item_id"]), sale_id))
                if not si:
                    raise AppError("Chekda bunday tovar yo'q", 404)
                qty = float(it["qty"])
                if qty <= 0:
                    continue
                left = si["qty"] - already.get(si["product_id"], 0)
                if qty > left + 1e-9:
                    raise AppError(f"«{si['name']}» bo'yicha qaytarish mumkin: {left:g}")
                already[si["product_id"]] = already.get(si["product_id"], 0) + qty
                lt = _round_money(qty * si["price"])
                sub += lt
                lines.append((si, qty, lt))
            if not lines:
                raise AppError("Qaytariladigan miqdor kiritilmagan")
            # chekdagi chegirmani proporsional qaytaramiz
            disc = _round_money(sale["discount"] * sub / sale["subtotal"]) if sale["subtotal"] else 0
            total = sub - disc
            cash_back = card_back = debt_back = 0
            if refund_to == "debt":
                if not sale["customer_id"]:
                    raise AppError("Bu chekda mijoz yo'q")
                debt_back = min(total, self.db.one(
                    "SELECT debt FROM customers WHERE id=?", (sale["customer_id"],))["debt"])
                cash_back = total - debt_back
            else:
                cash_back = total
            if cash_back > self.shift_summary(shift["id"])["expected_cash"]:
                raise AppError("Kassada vozvrat uchun yetarli naqd pul yo'q")
            cur = self.db.execute(
                "INSERT INTO sales(kind,ref_sale_id,shift_id,user_id,customer_id,subtotal,discount,total,"
                "paid_cash,paid_card,paid_debt,created_at) VALUES('return',?,?,?,?,?,?,?,?,?,?,?)",
                (sale_id, shift["id"], user["id"], sale["customer_id"], sub, disc, total,
                 cash_back, card_back, debt_back, now()))
            rid = cur.lastrowid
            for si, qty, lt in lines:
                self.db.execute(
                    "INSERT INTO sale_items(sale_id,product_id,name,unit,qty,price,cost,line_total)"
                    " VALUES(?,?,?,?,?,?,?,?)",
                    (rid, si["product_id"], si["name"], si["unit"], qty, si["price"], si["cost"], lt))
                self.db.execute("UPDATE products SET stock=stock+? WHERE id=?", (qty, si["product_id"]))
                self._stock_move(si["product_id"], qty, "return", f"Vozvrat, chek №{sale_id}")
            if debt_back > 0:
                self._debt_entry(sale["customer_id"], "return", -debt_back, sale_id=rid,
                                 shift_id=shift["id"], note=f"Vozvrat, chek №{sale_id}")
        return self.get_receipt(rid)

    # ------------------------------------------------------------ ojidaniya
    def hold_cart(self, user_id, cart, label=""):
        if not cart.get("items"):
            raise AppError("Chek bo'sh")
        with self.db.transaction():
            cur = self.db.execute(
                "INSERT INTO holds(user_id,label,payload,created_at) VALUES(?,?,?,?)",
                (user_id, label.strip(), json.dumps(cart), now()))
        return {"id": cur.lastrowid}

    def list_holds(self):
        rows = self.db.all("SELECT h.id,h.label,h.created_at,h.payload,u.name AS user FROM holds h "
                           "JOIN users u ON u.id=h.user_id ORDER BY h.id")
        for r in rows:
            cart = json.loads(r.pop("payload"))
            r["count"] = len(cart.get("items", []))
        return rows

    def take_hold(self, hold_id):
        h = self.db.one("SELECT * FROM holds WHERE id=?", (hold_id,))
        if not h:
            raise AppError("Ojidaniyadagi chek topilmadi", 404)
        with self.db.transaction():
            self.db.execute("DELETE FROM holds WHERE id=?", (hold_id,))
        return json.loads(h["payload"])

    # ------------------------------------------------------------ hisobotlar
    def report(self, date_from, date_to):
        a, b = f"{date_from} 00:00:00", f"{date_to} 23:59:59"
        agg = self.db.one(
            "SELECT "
            " COALESCE(SUM(CASE WHEN kind='sale' THEN total ELSE -total END),0) AS revenue,"
            " COALESCE(SUM(CASE WHEN kind='sale' THEN paid_cash ELSE -paid_cash END),0) AS cash,"
            " COALESCE(SUM(CASE WHEN kind='sale' THEN paid_card ELSE -paid_card END),0) AS card,"
            " COALESCE(SUM(CASE WHEN kind='sale' THEN paid_debt ELSE -paid_debt END),0) AS debt,"
            " COALESCE(SUM(kind='sale'),0) AS checks "
            "FROM sales WHERE created_at BETWEEN ? AND ?", (a, b))
        cogs = self.db.one(
            "SELECT COALESCE(SUM(CASE WHEN s.kind='sale' THEN si.qty*si.cost ELSE -si.qty*si.cost END),0) c "
            "FROM sale_items si JOIN sales s ON s.id=si.sale_id WHERE s.created_at BETWEEN ? AND ?",
            (a, b))["c"]
        cogs = _round_money(cogs)
        expenses = self.db.one(
            "SELECT COALESCE(SUM(amount),0) s FROM cash_moves WHERE is_expense=1 AND created_at BETWEEN ? AND ?",
            (a, b))["s"]
        gross = agg["revenue"] - cogs
        top = self.db.all(
            "SELECT si.name, si.unit, SUM(si.qty) qty, SUM(si.line_total) revenue, "
            "SUM(si.line_total - si.qty*si.cost) profit "
            "FROM sale_items si JOIN sales s ON s.id=si.sale_id "
            "WHERE s.kind='sale' AND s.created_at BETWEEN ? AND ? "
            "GROUP BY si.product_id ORDER BY revenue DESC LIMIT 10", (a, b))
        for t in top:
            t["profit"] = _round_money(t["profit"])
        by_day = self.db.all(
            "SELECT substr(created_at,1,10) AS day, "
            "SUM(CASE WHEN kind='sale' THEN total ELSE -total END) AS revenue "
            "FROM sales WHERE created_at BETWEEN ? AND ? GROUP BY day ORDER BY day", (a, b))
        by_hour = self.db.all(
            "SELECT substr(created_at,12,2) AS hour, COUNT(*) AS checks, SUM(total) AS revenue "
            "FROM sales WHERE kind='sale' AND created_at BETWEEN ? AND ? GROUP BY hour ORDER BY hour", (a, b))
        return {
            "from": date_from, "to": date_to,
            "revenue": agg["revenue"], "cogs": cogs, "gross_profit": gross,
            "expenses": expenses, "net_profit": gross - expenses,
            "checks": agg["checks"], "cash": agg["cash"], "card": agg["card"], "debt": agg["debt"],
            "top_products": top, "by_day": by_day, "by_hour": by_hour,
            "total_debt": self.db.one("SELECT COALESCE(SUM(debt),0) s FROM customers")["s"],
            "stock_value_cost": _round_money(self.db.one(
                "SELECT COALESCE(SUM(stock*cost),0) s FROM products WHERE active=1")["s"]),
        }

    def shifts_list(self, limit=30):
        rows = self.db.all(
            "SELECT s.*, u.name AS cashier FROM shifts s JOIN users u ON u.id=s.user_id "
            "ORDER BY s.id DESC LIMIT ?", (limit,))
        for r in rows:
            if r["status"] == "closed":
                r["difference"] = (r["counted_cash"] or 0) - (r["expected_cash"] or 0)
        return rows

    # ------------------------------------------------------------ zaxira
    def backup(self, folder, keep=14):
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, f"ochiqkassa-{datetime.now():%Y-%m-%d}.db")
        self.db.backup_to(dest)
        files = sorted(f for f in os.listdir(folder) if f.startswith("ochiqkassa-") and f.endswith(".db"))
        for old in files[:-keep]:
            os.remove(os.path.join(folder, old))
        return dest
