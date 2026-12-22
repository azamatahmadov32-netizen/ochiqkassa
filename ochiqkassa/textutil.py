"""Kirill/lotin qidiruvi uchun matnni bir xil ko'rinishga keltirish."""

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "s", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "",
    "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}


def normalize(text: str) -> str:
    """Kichik harf, kirill -> lotin, tutuq belgilari va ortiqcha bo'shliqlarsiz."""
    text = (text or "").lower()
    out = []
    for ch in text:
        out.append(_CYR.get(ch, ch))
    text = "".join(out)
    for q in ("'", "’", "ʻ", "ʼ", "`", "‘"):
        text = text.replace(q, "")
    # 'h' va 'x' kirillda ham, lotinda ham aralash yozilishi mumkin
    text = text.replace("h", "x")
    return " ".join(text.split())


def money(n: int) -> str:
    return f"{int(n):,}".replace(",", " ")
