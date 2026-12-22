# OchiqKassa

Do'konlar uchun **ochiq kodli kassa dasturi**: tez sotuv, nasiya daftar, ombor, smena va hisobotlar bitta oddiy dasturda. Internet kerak emas — hamma narsa o'z kompyuteringizda ishlaydi.

> Loyiha mustaqil, noldan yozilgan. U savdobek.uz va boshqa kassa dasturlari bilan bog'liq emas va ularning kodi, dizayni, logotipi yoki ma'lumotlar bazasidan foydalanmaydi — faqat shunday dasturlar qiladigan umumiy vazifalarni (kassa, nasiya, ombor, smena, hisobot) amalga oshiradi.

## Imkoniyatlar

| Bo'lim            | Nimalar bor                                                                                                                                                                                                                                                                                                               |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Kassa**         | Shtrix-kod yoki nom bo'yicha qidiruv (kirill va lotin aralash: «сут» = «sut»), tez tugmalar, `3*shtrix-kod` ko'rinishida ko'paytirish, tarozi mollari kg yoki **summa** bo'yicha («10 000 so'mlik»), chegirma, ojidaniya (chekni chetga qo'yish), qoldig'i yetmaydigan tovarni sotmaslik, F-tugmalar bilan tezkor ishlash |
| **To'lov**        | Naqd, karta, nasiya yoki aralash; qaytim avtomatik hisoblanadi                                                                                                                                                                                                                                                            |
| **Vozvrat**       | To'liq yoki qisman; chegirma proporsional qaytariladi; pulni naqd yoki mijoz qarzidan ayirib qaytarish                                                                                                                                                                                                                    |
| **Nasiya daftar** | Har bir mijozning qarzi to'liq tarixi bilan (qaysi chek, qachon, qancha to'ladi), daftardan eski qarzni kiritish, qarz limiti                                                                                                                                                                                             |
| **Ombor**         | Kategoriya, kelish/sotish narxi, ustama, kam qolgan va tugagan tovarlar, kirim, hisobdan chiqarish, CSV (Excel) import va eksport                                                                                                                                                                                         |
| **Smena**         | Pulni sanab ochish va yopish, kirim/chiqim sababi bilan, kamomad yoki ortiqcha pul darhol ko'rinadi                                                                                                                                                                                                                       |
| **Hisobotlar**    | Tushum, yalpi va sof foyda, xarajatlar, kunlar va soatlar bo'yicha grafik, eng ko'p sotilgan tovarlar                                                                                                                                                                                                                     |
| **Xavfsizlik**    | Har bir xodim o'z PIN-kodi bilan kiradi; kassir tannarx va foydani ko'rmaydi; vozvrat va narx o'zgartirish alohida huquq; PIN tanlab ketishdan himoya                                                                                                                                                                     |
| **Chek**          | 58 va 80 mm termal printer uchun chop etish                                                                                                                                                                                                                                                                               |
| **Zaxira**        | Har kuni avtomatik zaxira nusxa (oxirgi 14 kun saqlanadi)                                                                                                                                                                                                                                                                 |

## Ishga tushirish

Faqat **Python 3.9+** kerak. Hech qanday qo'shimcha kutubxona o'rnatish shart emas.

```bash
git clone https://github.com/azamatahmadov32-netizen/ochiqkassa.git
cd ochiqkassa
python3 -m ochiqkassa
```

Brauzerda <http://localhost:8080> oching. Birinchi marta do'kon nomi va 4 xonali PIN so'raladi; «namuna mahsulotlar» belgisi bilan sinab ko'rishingiz mumkin.

Windows'da `start.bat` ustiga ikki marta bosish kifoya.

### Bir nechta kassa yoki telefondan sotish

Dasturni asosiy kompyuterda `--host 0.0.0.0` bilan ishga tushiring, boshqa kompyuter va telefonlar brauzerda `http://<asosiy-kompyuter-IP>:8080` orqali ulanadi. Ma'lumotlar bitta joyda saqlangani uchun kassalar o'zaro avtomatik sinxron bo'ladi.

```bash
python3 -m ochiqkassa --host 0.0.0.0 --port 8080 --data data
```

> Faqat ishonchli Wi-Fi tarmog'ida ishlating. Dastur internetga ochiq qo'yish uchun mo'ljallanmagan (HTTPS yo'q).

### Sozlamalar

| Parametr | Ma'nosi                                             | Standart    |
| -------- | --------------------------------------------------- | ----------- |
| `--data` | Ma'lumotlar papkasi (`ochiqkassa.db` va `backups/`) | `./data`    |
| `--host` | Qaysi manzilda tinglash                             | `127.0.0.1` |
| `--port` | Port                                                | `8080`      |

## Testlar

```bash
python3 -m unittest discover -s tests -v
```

Testlar sotuv, qaytim, nasiya, smena kamomadi, vozvrat, huquqlar, CSV va HTTP API'ni qamrab oladi.

## Tuzilishi

```
ochiqkassa/
  db.py        SQLite sxemasi va tranzaksiyalar
  services.py  barcha biznes-mantiq (HTTP'dan mustaqil)
  server.py    JSON API va statik fayllar (standart kutubxona)
  demo.py      namuna mahsulotlar
web/           brauzerdagi interfeys (oddiy HTML/CSS/JS, build kerak emas)
tests/         unittest
```

Pul summalari butun so'mda saqlanadi (suzuvchi nuqtasiz), har bir chekda sotuv paytidagi nom, narx va tannarx qayd etiladi — keyin narx o'zgarsa ham eski hisobotlar buzilmaydi.

## Hozircha yo'q

- Soliq (fiskal) tizimi bilan integratsiya
- Bank terminallariga to'g'ridan-to'g'ri ulanish
- Elektron tarozini (COM/USB) to'g'ridan-to'g'ri o'qish — hozir og'irlik qo'lda kiritiladi
- Yorliq (narx cheki) va shtrix-kod stikerlarini chop etish
- Dollar kassasi, filiallar o'rtasida sinxronlash, xodimlar ish haqi moduli
- Dastur ichidagi ovozli o'rgatish

Yordam berishni xohlasangiz — Pull Request yoki Issue oching.

## Litsenziya

[MIT](LICENSE)
