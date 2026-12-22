"""Ishga tushirish: python -m ochiqkassa"""
import argparse
import os
import threading
import time

from .db import Database
from .server import run
from .services import Shop

BACKUP_EVERY = 24 * 3600


def main():
    ap = argparse.ArgumentParser(prog="ochiqkassa", description="OchiqKassa — ochiq kodli kassa dasturi")
    ap.add_argument("--data", default=os.environ.get("OCHIQKASSA_DATA", "data"),
                    help="ma'lumotlar papkasi (default: ./data)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="0.0.0.0 qilsangiz, do'kondagi boshqa kassa va telefonlar ham ulana oladi")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    os.makedirs(args.data, exist_ok=True)
    shop = Shop(Database(os.path.join(args.data, "ochiqkassa.db")))
    backup_dir = os.path.join(args.data, "backups")

    def backup_loop():
        while True:
            try:
                shop.backup(backup_dir)
            except Exception as e:  # zaxira xatosi savdoni to'xtatmasligi kerak
                print("Zaxira nusxa olinmadi:", e)
            time.sleep(BACKUP_EVERY)

    threading.Thread(target=backup_loop, daemon=True).start()

    httpd = run(shop, args.host, args.port)
    print(f"OchiqKassa ishga tushdi: http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}")
    if args.host == "0.0.0.0":
        print("Diqqat: tarmoqdagi boshqa qurilmalar ham ulana oladi. Faqat ishonchli Wi-Fi'da ishlating.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nTo'xtatildi.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
