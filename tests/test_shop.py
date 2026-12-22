import json
import threading
import unittest
import urllib.error
import urllib.request

from ochiqkassa.db import Database
from ochiqkassa.server import run
from ochiqkassa.services import AppError, Shop
from ochiqkassa.textutil import normalize


def make_shop():
    shop = Shop(Database(":memory:"))
    shop.setup("Test do'kon", "Admin", "1234")
    shop.add_user("Kassir", "1111", "cashier", 0, 0)
    return shop


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.shop = make_shop()
        self.addCleanup(self.shop.db.close)
        self.admin = self.shop.login("1234")
        self.cashier = self.shop.login("1111")
        self.milk = self.shop.add_product(
            {"name": "Sut 1 l", "barcode": "111", "cost": 10000, "price": 13000, "stock": 10})["id"]
        self.sugar = self.shop.add_product(
            {"name": "Shakar", "barcode": "222", "unit": "kg", "cost": 11000, "price": 13500, "stock": 50})["id"]

    def test_pin_validation_and_unique(self):
        with self.assertRaises(AppError):
            self.shop.add_user("X", "12", "cashier")
        with self.assertRaises(AppError):
            self.shop.add_user("X", "1234", "cashier")  # takror PIN
        with self.assertRaises(AppError):
            self.shop.login("0000")

    def test_cyrillic_latin_search(self):
        self.assertEqual(normalize("Сут"), normalize("sut"))
        res = self.shop.search_products("сут", True)
        self.assertEqual([p["name"] for p in res], ["Sut 1 l"])

    def test_cashier_does_not_see_cost(self):
        p = self.shop.search_products("sut", False)[0]
        self.assertNotIn("cost", p)
        self.assertIn("cost", self.shop.search_products("sut", True)[0])

    def test_sale_requires_shift(self):
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1}], {"cash": 13000})

    def test_sale_flow_stock_and_change(self):
        self.shop.open_shift(self.cashier["id"], 100000)
        r = self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 2}], {"cash": 30000})
        self.assertEqual(r["total"], 26000)
        self.assertEqual(r["change"], 4000)
        self.assertEqual(self.shop.get_product(self.milk)["stock"], 8)

    def test_cannot_oversell(self):
        self.shop.open_shift(self.cashier["id"], 0)
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 11}], {"cash": 999999})

    def test_same_product_twice_counts_total(self):
        self.shop.open_shift(self.cashier["id"], 0)
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 6},
                                                 {"product_id": self.milk, "qty": 6}], {"cash": 999999})
        self.assertEqual(self.shop.get_product(self.milk)["stock"], 10)  # rollback

    def test_fractional_for_kg_but_not_pieces(self):
        self.shop.open_shift(self.cashier["id"], 0)
        r = self.shop.create_sale(self.cashier, [{"product_id": self.sugar, "qty": 0.74}], {"cash": 10000})
        self.assertEqual(r["total"], 9990)
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1.5}], {"cash": 99999})

    def test_price_override_needs_permission(self):
        self.shop.open_shift(self.cashier["id"], 0)
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1, "price": 1}], {"cash": 1})
        self.shop.open_shift(self.admin["id"], 0)
        r = self.shop.create_sale(self.admin, [{"product_id": self.milk, "qty": 1, "price": 12000}], {"cash": 12000})
        self.assertEqual(r["total"], 12000)

    def test_underpayment_rejected(self):
        self.shop.open_shift(self.cashier["id"], 0)
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1}], {"cash": 5000})

    def test_mixed_payment(self):
        self.shop.open_shift(self.cashier["id"], 0)
        r = self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 2}],
                                  {"card": 10000, "cash": 16000})
        self.assertEqual((r["paid_cash"], r["paid_card"]), (16000, 10000))

    def test_debt_sale_payment_and_history(self):
        cid = self.shop.add_customer("Ali", "", opening_debt=50000)["id"]
        self.shop.open_shift(self.cashier["id"], 0)
        with self.assertRaises(AppError):  # mijozsiz nasiya
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1}], {"debt": 13000})
        self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1}],
                              {"debt": 13000}, customer_id=cid)
        self.assertEqual(self.shop.customer_history(cid)["debt"], 63000)
        self.shop.take_debt_payment(cid, 20000, "cash", self.cashier["id"])
        h = self.shop.customer_history(cid)
        self.assertEqual(h["debt"], 43000)
        self.assertEqual([e["kind"] for e in reversed(h["entries"])], ["opening", "sale", "payment"])
        self.assertEqual(h["entries"][0]["balance_after"], 43000)
        with self.assertRaises(AppError):  # qarzdan ortiq to'lov
            self.shop.take_debt_payment(cid, 999999, "cash", self.cashier["id"])

    def test_debt_limit(self):
        cid = self.shop.add_customer("Vali", "", 0, debt_limit=20000)["id"]
        self.shop.open_shift(self.cashier["id"], 0)
        with self.assertRaises(AppError):
            self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 2}],
                                  {"debt": 26000}, customer_id=cid)

    def test_shift_close_shortage(self):
        self.shop.open_shift(self.cashier["id"], 100000)
        self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 2}], {"cash": 26000})
        self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1}], {"card": 13000})
        self.shop.cash_move(self.cashier["id"], "out", 5000, "Non uchun", is_expense=True)
        s = self.shop.shift_summary(self.shop.current_shift(self.cashier["id"])["id"])
        self.assertEqual(s["expected_cash"], 100000 + 26000 - 5000)
        res = self.shop.close_shift(self.cashier["id"], 116000)
        self.assertEqual(res["difference"], -5000)  # kamomad
        self.assertIsNone(self.shop.current_shift(self.cashier["id"]))

    def test_cash_out_cannot_exceed_drawer(self):
        self.shop.open_shift(self.cashier["id"], 1000)
        with self.assertRaises(AppError):
            self.shop.cash_move(self.cashier["id"], "out", 5000, "x")

    def test_return_restores_stock_and_limits(self):
        self.admin = self.shop.login("1234")
        self.shop.open_shift(self.admin["id"], 100000)
        r = self.shop.create_sale(self.admin, [{"product_id": self.milk, "qty": 3}], {"cash": 39000})
        item = r["items"][0]["id"]
        self.shop.create_return(self.admin, r["id"], [{"sale_item_id": item, "qty": 2}])
        self.assertEqual(self.shop.get_product(self.milk)["stock"], 9)
        with self.assertRaises(AppError):  # 1 tadan ko'p qolmagan
            self.shop.create_return(self.admin, r["id"], [{"sale_item_id": item, "qty": 2}])
        self.shop.create_return(self.admin, r["id"], [{"sale_item_id": item, "qty": 1}])
        self.assertEqual(self.shop.get_product(self.milk)["stock"], 10)

    def test_return_permission(self):
        self.shop.open_shift(self.cashier["id"], 0)
        r = self.shop.create_sale(self.cashier, [{"product_id": self.milk, "qty": 1}], {"cash": 13000})
        with self.assertRaises(AppError):
            self.shop.create_return(self.cashier, r["id"], [{"sale_item_id": r["items"][0]["id"], "qty": 1}])

    def test_return_proportional_discount(self):
        self.shop.open_shift(self.admin["id"], 100000)
        r = self.shop.create_sale(self.admin, [{"product_id": self.milk, "qty": 2}],
                                  {"cash": 24000}, discount=2000)
        ret = self.shop.create_return(self.admin, r["id"], [{"sale_item_id": r["items"][0]["id"], "qty": 1}])
        self.assertEqual(ret["total"], 12000)  # 13000 - 1000 chegirma ulushi

    def test_report_profit(self):
        self.shop.open_shift(self.admin["id"], 100000)
        self.shop.create_sale(self.admin, [{"product_id": self.milk, "qty": 2}], {"cash": 26000})
        self.shop.cash_move(self.admin["id"], "out", 1000, "Ijara", is_expense=True)
        from datetime import date
        d = date.today().isoformat()
        rep = self.shop.report(d, d)
        self.assertEqual(rep["revenue"], 26000)
        self.assertEqual(rep["gross_profit"], 6000)
        self.assertEqual(rep["net_profit"], 5000)

    def test_hold_and_resume(self):
        hid = self.shop.hold_cart(self.cashier["id"], {"items": [{"product_id": self.milk, "qty": 1}]})["id"]
        self.assertEqual(len(self.shop.list_holds()), 1)
        cart = self.shop.take_hold(hid)
        self.assertEqual(cart["items"][0]["product_id"], self.milk)
        self.assertEqual(self.shop.list_holds(), [])

    def test_csv_roundtrip(self):
        csv_text = self.shop.export_products_csv()
        shop2 = make_shop()
        self.addCleanup(shop2.db.close)
        res = shop2.import_products_csv(csv_text)
        self.assertEqual(res["added"], 2)
        self.assertEqual(res["errors"], [])
        self.assertEqual(shop2.search_products("shakar", True)[0]["price"], 13500)

    def test_duplicate_barcode(self):
        with self.assertRaises(AppError):
            self.shop.add_product({"name": "Boshqa", "barcode": "111", "price": 1})

    def test_cannot_deactivate_last_admin(self):
        with self.assertRaises(AppError):
            self.shop.update_user(self.admin["id"], {"active": False})


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop = Shop(Database(":memory:"))
        cls.httpd = run(cls.shop, "127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.shop.db.close()

    def call(self, method, path, body=None, token=None):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", **({"X-Token": token} if token else {})})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_full_flow(self):
        self.assertTrue(self.call("GET", "/api/settings")[1]["needs_setup"])
        self.assertEqual(self.call("POST", "/api/setup", {"shop_name": "T", "admin_name": "A", "pin": "4321", "demo": True})[0], 200)
        self.assertEqual(self.call("POST", "/api/setup", {"pin": "1111"})[0], 403)  # qayta sozlab bo'lmaydi
        self.assertEqual(self.call("GET", "/api/products")[0], 401)
        st, data = self.call("POST", "/api/login", {"pin": "4321"})
        tok = data["token"]
        self.assertEqual(self.call("POST", "/api/shift/open", {"opening_cash": 50000}, tok)[0], 200)
        st, prods = self.call("GET", "/api/products?q=sut", token=tok)
        self.assertTrue(prods)
        st, rec = self.call("POST", "/api/sales", {"items": [{"product_id": prods[0]["id"], "qty": 1}],
                                                   "payments": {"cash": 20000}}, tok)
        self.assertEqual(st, 201)
        self.assertEqual(rec["change"], 20000 - prods[0]["price"])
        self.assertEqual(self.call("GET", "/api/report", token=tok)[0], 200)

    def test_static_traversal_blocked(self):
        for p in ("/../ochiqkassa/db.py", "/%2e%2e/ochiqkassa/db.py"):
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{p}")
            try:
                urllib.request.urlopen(req)
                self.fail("fayl ochilib ketdi")
            except urllib.error.HTTPError as e:
                self.assertIn(e.code, (400, 404))

    def test_login_throttle(self):
        codes = [self.call("POST", "/api/login", {"pin": "9999"})[0] for _ in range(7)]
        self.assertEqual(codes[-1], 429)


if __name__ == "__main__":
    unittest.main()
