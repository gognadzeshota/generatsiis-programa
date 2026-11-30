# -*- coding: utf-8 -*-
"""თბილისის ქუჩების ცნობარი (v39) — ოფიციალური სახელები ქართული ვიკიპედიიდან (quchebi.txt).

რატომ: ამონაწერში ქუჩა სხვადასხვანაირად წერია („გამზირი მოსკოვი 38“, „ქუჩა ა.წერეთელი“, „ვაჟა ფშაველა“),
ბრუნვის წესი კი ზოგ სიტყვაზე ცდება (წერეთელი → „წერეთელის“, მთაწმინდა → „მთაწმინდას“). ცნობარში ქუჩის
სახელი უკვე სწორ ნათესაობითშია („აკაკი წერეთლის გამზირი“) — თუ ამონაწერის სიტყვა მას ემთხვევა, ვიღებთ
ცნობარის ფორმას. რიგი: მომხმარებლის ლექსიკონი → ცნობარი → წესი.
"""
import os
import re

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quchebi.txt")
_TYPES = ("ქუჩა", "გამზირი", "შესახვევი", "გასასვლელი", "ჩიხი", "ხეივანი", "აღმართი", "დაღმართი", "სანაპირო",
          "მოედანი", "გზატკეცილი", "გზა", "რიგი")
_idx = None            # ნათესაობითი ბოლო სიტყვა → {ტიპი}
_names = None          # სრული სახელები [(სახელი ნათესაობითში, ტიპი)]


def _load():
    global _idx, _names
    if _idx is not None:
        return _idx
    _idx, _names = {}, []
    try:
        with open(PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                w = line.split()
                if len(w) < 2 or w[-1] not in _TYPES:
                    continue
                t = w[-1]
                if len(w) >= 3 and w[-2] in ("ახალი",):          # „კოჯრის ახალი გზა“
                    continue
                name = " ".join(w[:-1])
                name = re.sub(r"\s+(?:I{1,3}|IV)$", "", name)      # „ვეძინის III გასასვლელი“
                _names.append((name, t))
                _idx.setdefault(name.split()[-1], set()).add(t)
    except OSError:
        pass
    return _idx


def count():
    _load()
    return len(_names or [])


def _candidates(w):
    """სახელობითი სიტყვის შესაძლო ნათესაობითები (წესი არ ვიცით ზუსტად — ცნობარი გადაწყვეტს)."""
    out = []
    if not w:
        return out
    last = w[-1]
    if last in "იე":
        out.append(w[:-1] + "ის")
        # კუმშვადი ფუძე: წერეთელი → წერეთლის, გორგასალი → გორგასლის, მოედანი → მოედნის
        m = re.match(r"^(.*[ა-ჰ])([ეაო])([ლრნმ])ი$", w)
        if m and len(w) >= 5:
            out.append(m.group(1) + m.group(3) + "ის")
        if last == "ე":
            out.append(w + "ს")
    elif last in "აოუ":
        out.append(w + "ს")
        if last == "ა":
            out.append(w[:-1] + "ის")                               # მცხეთა → მცხეთის
    else:
        out.append(w + "ის")
    return out


def genitive(word, typ=None):
    """ერთი სიტყვის (ქუჩის სახელის ბოლო სიტყვის) ნათესაობითი ცნობარიდან ან None."""
    idx = _load()
    if not word or not idx:
        return None
    if word in idx:                                   # უკვე ოფიციალურ ნათესაობითშია
        return word
    hits = [c for c in dict.fromkeys(_candidates(word)) if c in idx]
    if len(hits) > 1 and typ:
        same = [c for c in hits if typ in idx[c]]
        hits = same or hits
    return hits[0] if len(hits) == 1 else None


def genitive_hyphen(w1, w2, typ=None):
    """„ვაჟა ფშაველა“ → „ვაჟა-ფშაველას“ (ცნობარში ერთი სიტყვაა დეფისით) ან None."""
    return genitive(f"{w1}-{w2}", typ)
