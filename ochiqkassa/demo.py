"""Sinab ko'rish uchun namunaviy mahsulotlar (barchasi o'ylab topilgan, haqiqiy shtrix-kodlar emas)."""

DEMO = [
    # nomi, kategoriya, birlik, kelish, sotish, qoldiq, minimal, tez tugma
    ("Non (patir)", "Non", "dona", 3000, 4000, 60, 10, 1),
    ("Sut 1 l", "Sut mahsulotlari", "dona", 11000, 13500, 40, 8, 1),
    ("Qatiq 0.5 l", "Sut mahsulotlari", "dona", 5000, 6500, 30, 6, 0),
    ("Tuxum (10 dona)", "Oziq-ovqat", "quti", 16000, 19000, 25, 5, 1),
    ("Shakar", "Oziq-ovqat", "kg", 11500, 13500, 80, 15, 1),
    ("Un (1-nav)", "Oziq-ovqat", "kg", 6000, 7500, 120, 20, 0),
    ("Guruch (lazer)", "Oziq-ovqat", "kg", 14000, 17000, 90, 20, 1),
    ("Yog' 1 l", "Oziq-ovqat", "dona", 19000, 23000, 35, 8, 1),
    ("Choy qora 100 g", "Oziq-ovqat", "dona", 9000, 12000, 28, 6, 0),
    ("Makaron 400 g", "Oziq-ovqat", "dona", 5500, 7000, 50, 10, 0),
    ("Tuz 1 kg", "Oziq-ovqat", "dona", 1800, 2500, 45, 10, 0),
    ("Kartoshka", "Sabzavot", "kg", 4500, 6000, 70, 15, 1),
    ("Piyoz", "Sabzavot", "kg", 3000, 4500, 65, 15, 0),
    ("Sabzi", "Sabzavot", "kg", 3500, 5000, 55, 12, 0),
    ("Pomidor", "Sabzavot", "kg", 9000, 12000, 30, 10, 0),
    ("Olma", "Mevalar", "kg", 10000, 14000, 40, 10, 0),
    ("Banan", "Mevalar", "kg", 16000, 21000, 25, 8, 0),
    ("Mineral suv 1.5 l", "Ichimliklar", "dona", 3500, 5000, 96, 24, 1),
    ("Gazli ichimlik 1 l", "Ichimliklar", "dona", 6500, 8500, 48, 12, 1),
    ("Sharbat 1 l", "Ichimliklar", "dona", 10000, 13000, 24, 6, 0),
    ("Pechenye 300 g", "Shirinliklar", "dona", 7000, 9500, 40, 8, 0),
    ("Shokolad plitka", "Shirinliklar", "dona", 8000, 11000, 36, 8, 0),
    ("Konfet (assorti)", "Shirinliklar", "kg", 38000, 48000, 12, 3, 0),
    ("Sovun", "Uy-ro'zg'or", "dona", 3000, 4500, 50, 10, 0),
    ("Kir yuvish kukuni 3 kg", "Uy-ro'zg'or", "dona", 42000, 52000, 14, 4, 0),
    ("Idish yuvish vositasi", "Uy-ro'zg'or", "dona", 9000, 12500, 20, 5, 0),
    ("Tish pastasi", "Uy-ro'zg'or", "dona", 12000, 16000, 22, 5, 0),
    ("Qog'oz salfetka", "Uy-ro'zg'or", "dona", 2500, 3500, 60, 12, 0),
    ("Paket (katta)", "Uy-ro'zg'or", "dona", 300, 500, 400, 50, 1),
    ("Batareya AA (2 dona)", "Boshqa", "dona", 7000, 10000, 18, 4, 0),
    ("Gugurt", "Boshqa", "dona", 400, 700, 150, 30, 0),
    ("Kichik daftar", "Boshqa", "dona", 2500, 4000, 40, 8, 0),
    ("Ruchka", "Boshqa", "dona", 1200, 2000, 80, 15, 0),
    ("Zaryadlovchi kabel", "Boshqa", "dona", 18000, 28000, 10, 3, 0),
    ("Kola 0.5 l (tugagan, sinov)", "Ichimliklar", "dona", 4500, 6500, 0, 6, 0),
]


def load_demo(shop):
    for i, (name, cat, unit, cost, price, stock, mn, quick) in enumerate(DEMO, start=1):
        shop.add_product({
            "name": name, "category": cat, "unit": unit, "cost": cost, "price": price,
            "stock": stock, "min_stock": mn, "quick": quick,
            "barcode": f"2000000{i:05d}",   # ichki (do'kon ichidagi) shtrix-kod namunasi
        })
    shop.add_customer("Namuna mijoz", "+998 90 000 00 00", opening_debt=0, debt_limit=500000)
