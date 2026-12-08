# -*- coding: utf-8 -*-
"""ქართული ბრუნვები, თარიღები და შრიფტების გაშიფვრა."""
import re

# ---- ძველი „GeoTimes / AcadNusx“ ტიპის შრიფტი (რეესტრის ზოგი ამონაწერი) ----
_LAT = "ÀÁÂÃÄÅÆÈÉÊËÌÍÏÐÑÒÓÔÖ×ØÙÚÛÜÝÞßàáãä"
_GEO = "აბგდევზთიკლმნოპჟრსტუფქღყშჩცძწჭხჯჰ"
assert len(_LAT) == len(_GEO)
_LEGACY = str.maketrans(_LAT, _GEO)


def fix_text(t: str) -> str:
    """აბრუნებს ნორმალურ ქართულ ტექსტს სხვადასხვა „გაფუჭებული“ PDF-ის ტექსტიდან."""
    if not t:
        return t
    # 1) ასოები, რომლებიც U+02A8-ზე არის „გადაწეული“ (აუქციონის ოქმი)
    shifted = sum(1 for c in t if 0x2A8 <= ord(c) <= 0x2C8)
    if shifted > 20:
        out = []
        for c in t:
            o = ord(c)
            if 0x2A8 <= o <= 0x2C8:
                out.append(chr(o + 0xE28))
            elif c in "ʋȹ":
                out.append("№")
            else:
                out.append(c)
        t = "".join(out)
    # 2) ლათინური ასოებით კოდირებული ქართული (GeoTimes)
    geo = sum(1 for c in t if "ა" <= c <= "ჰ")
    leg = sum(1 for c in t if c in _LAT)
    if leg > 20 and leg > geo:
        t = t.translate(_LEGACY)
    return t


# ---- ბრუნვები ----
# ბოლოს „\b“ არ გამოდგება „ი.მ.“-ისთვის (წერტილის შემდეგ სიტყვის საზღვარი არ არის) — ამიტომ lookahead
_ORG_PREFIX = re.compile(r'^(შპს|სს|სსიპ|ა\(ა\)იპ|ი/მ|ი\.მ\.|კს|სპს)(?=[\s"„“”«»\'(]|$)')


def _lex(w):
    """ბრუნვების ლექსიკონი (lexicon.py) — წესზე მაღლა დგას. ლექსიკონი მიუწვდომელია → None (მხოლოდ წესი)."""
    try:
        import lexicon
        return lexicon.lookup(w)
    except Exception:
        return None


def genitive_word(w: str) -> str:
    """ერთი სიტყვის ნათესაობითი ბრუნვა: ბერიძე→ბერიძის, ახმედოვი→ახმედოვის, ჯავახია→ჯავახიას.
    v37: ჯერ ლექსიკონი (წერეთელი→წერეთლის), მერე წესი."""
    if not w:
        return w
    g = _lex(w)
    if g:
        return g
    return genitive_rule(w)


def genitive_rule(w: str) -> str:
    """მხოლოდ წესი (ლექსიკონის გარეშე)."""
    if not w:
        return w
    last = w[-1]
    if last in "იე":
        return w[:-1] + "ის"
    if last in "აოუ":
        return w + "ს"
    if "ა" <= last <= "ჰ":
        return w + "ის"
    return w + "-ის"


_QUOTES = re.compile(r"""^(?P<pre>.*?)\s*(?:„|"|''|,,|“|”|«|')\s*(?P<name>.+?)\s*(?:“|”|"|''|’’|»|'|‘‘)\s*$""")


def org_quote(full: str) -> str:
    """შპს "ომან ჯგუფი" / შპს G & I & A → შპს „ომან ჯგუფი“ / შპს „G & I & A“"""
    full = re.sub(r"\s+", " ", full).strip()
    m = _QUOTES.match(full)
    if m:
        pre = m.group("pre").strip()
        return (pre + " " if pre else "") + "„" + m.group("name").strip() + "“"
    m = _ORG_PREFIX.match(full)
    if m:
        rest = full[m.end():].strip()
        return f"{m.group(0)} „{rest}“" if rest else full
    return full


def is_org(full: str) -> bool:
    full = (full or "").strip()
    return bool(_ORG_PREFIX.match(full) or re.search(r'["„“”«»]|\'\'|,,', full))


def genitive_name(full: str) -> str:
    """სრული სახელის ნათესაობითი: ბრუნდება მხოლოდ ბოლო სიტყვა (გიორგი ბერიძის).
    იურიდიული პირი: შპს „ომან ჯგუფი“-ს, შპს „G & I & A“-ის."""
    full = (full or "").strip()
    if not full:
        return full
    if is_org(full):
        q = org_quote(full)
        inner = q[q.rfind("„") + 1:].rstrip("“").strip() if "„" in q else q
        last = inner[-1] if inner else ""
        end = "-ს" if last in "აეიოუ" else "-ის"
        return q + end
    parts = full.split()
    try:                                     # v39: რამდენიმესიტყვიანი ლექსიკონის ჩანაწერი („ზოირაბ ხასმამედ ოღლი“)
        import lexicon
        n, g = lexicon.lookup_phrase(parts)
        if n > 1 and g:
            return " ".join(parts[:-n] + [g])
    except Exception:
        pass
    parts[-1] = genitive_word(parts[-1])
    return " ".join(parts)


def dative_name(full: str) -> str:
    """სრული სახელის მიცემითი („დაევალოს …“): ირაკლი ვერულაშვილი → ირაკლი ვერულაშვილს, იანა პოტაპოვა →
    იანა პოტაპოვას, ბერიძე → ბერიძეს; იურიდიული პირი: შპს „ომან ჯგუფი“-ს. ბრუნდება მხოლოდ ბოლო სიტყვა.
    მიცემითში თანხმოვნის კვეცა არ ხდება (წერეთელი → წერეთელს), ამიტომ ლექსიკონი აქ არ გამოიყენება."""
    full = (full or "").strip()
    if not full:
        return full
    if is_org(full):
        q = org_quote(full)
        return q + "-ს"
    parts = full.split()
    w = parts[-1]
    if w.endswith("ი"):
        parts[-1] = w[:-1] + "ს"
    elif "ა" <= w[-1] <= "ჰ":
        parts[-1] = w + "ს"
    else:
        parts[-1] = w + "-ს"
    return " ".join(parts)


# ---- თარიღები ----
MONTHS_GEN = ["იანვრის", "თებერვლის", "მარტის", "აპრილის", "მაისის", "ივნისის",
              "ივლისის", "აგვისტოს", "სექტემბრის", "ოქტომბრის", "ნოემბრის", "დეკემბრის"]
_MONTH_STEMS = ["იანვ", "თებ", "მარტ", "აპრ", "მაის", "ივნ", "ივლ", "აგვ", "სექტ", "ოქტ", "ნოემ", "დეკ"]

DATE_RE = re.compile(r'\b(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})\b')


def parse_date(s):
    """'25.05.2026', '25/05/2026', '2026 წლის 25 მაისს' → (2026, 5, 25) ან None"""
    if not s:
        return None
    # ვამოწმებთ ყველა დამთხვევას და მხოლოდ რეალურ თარიღს ვაბრუნებთ (31.02 → არა) —
    # წინააღმდეგ შემთხვევაში datetime.date(...) პროგრამაში შეცდომას აგდებდა
    for m in DATE_RE.finditer(s):
        t = _valid(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if t:
            return t
    for m in re.finditer(r'(\d{4})\s*წლის\s*(\d{1,2})\s*([ა-ჰ]+)', s):
        mo = month_from_word(m.group(3))
        t = _valid(int(m.group(1)), mo, int(m.group(2))) if mo else None
        if t:
            return t
    return None


def _valid(y, mo, d):
    import datetime
    try:
        datetime.date(y, mo, d)
    except ValueError:
        return None
    return (y, mo, d) if 1900 <= y <= 2100 else None


def month_from_word(w):
    for i, st in enumerate(_MONTH_STEMS):
        if w.startswith(st):
            return i + 1
    return None


def date_dmy(t):
    return f"{t[2]:02d}.{t[1]:02d}.{t[0]}" if t else ""


def date_long(t):
    """(2026,5,4) → '2026 წლის 04 მაისის' — დღე დოკუმენტში ყოველთვის ორნიშნაა."""
    if not t:
        return ""
    return f"{t[0]} წლის {t[2]:02d} {MONTHS_GEN[t[1] - 1]}"


def join_ka(items):
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " და " + items[-1]


def id_label(num: str) -> str:
    return "ს.ნ." if len(re.sub(r"\D", "", num or "")) == 9 else "პ.ნ."


# ---- დაშვებული სიმბოლოები / შემოკლებები: №, პ.ნ.:, ს.ნ.:, ს.კ.:, კვ.მ. ----
_SYM_RULES = [
    # N / No / Nº / # ციფრის წინ → № (მაგ. „N01.19.14.003.233“, „N 12“, „No. 5“, „#7“)
    (re.compile(r"(?<![A-Za-z0-9])(?:N[oº°]?\.?|#)\s*-?\s*(?=\d)"), "№"),
    (re.compile(r"№\s+(?=\d)"), "№"),
    # შემოკლებები
    (re.compile(r"(?<![ა-ჰ])(?:ს\s*/\s*კ\.?(?![ა-ჰ])|ს\.\s*კ(?![.ა-ჰ]))"), "ს.კ."),
    (re.compile(r"(?<![ა-ჰ])(?:პ\s*/\s*ნ\.?(?![ა-ჰ])|პ\.\s*ნ(?![.ა-ჰ]))"), "პ.ნ."),
    (re.compile(r"(?<![ა-ჰ])(?:ს\s*/\s*ნ\.?(?![ა-ჰ])|ს\.\s*ნ(?![.ა-ჰ]))"), "ს.ნ."),
    (re.compile(r"(?<![ა-ჰ])(?:კვ\s*/\s*მ\.?|კვ\.\s*მ(?![.ა-ჰ])|კვმ(?![ა-ჰ]))"), "კვ.მ."),
    # ს.კ. / პ.ნ. / ს.ნ. ნომრის წინ — ყოველთვის ორწერტილით: „ს.კ.: 01.19…“, „პ.ნ.: 0100…“
    (re.compile(r"(?<![ა-ჰ])(ს\.კ\.|პ\.ნ\.|ს\.ნ\.)\s*:?\s*(?=[№\d])"), r"\1: "),
]


_QUOTE_PAIR = re.compile(r"""(?:,,|„|"|“|''|«)\s*([^"„“”«»,]{1,80}?)\s*(?:"|“|”|''|’’|»)""")


def fix_symbols(s: str) -> str:
    """ტექსტში N→№, შემოკლებების ერთიანი ფორმა (ს/კ → ს.კ., კვ/მ → კვ.მ. …) და ქართული ბრჭყალები „…“."""
    if not s:
        return s
    for rx, rep in _SYM_RULES:
        s = rx.sub(rep, s)
    s = _QUOTE_PAIR.sub(lambda m: "„" + m.group(1).strip() + "“", s)
    s = re.sub(r"(?<=[ა-ჰA-Za-z.,])„", " „", s)                 # „შპს,,X“ → „შპს „X“
    s = re.sub(r",\s*„", ", „", s).replace(" ,", ",")
    s = fix_ordinals(s)
    return s


# რიგითი რიცხვითი სახელი, რომლის სიტყვიერი ფორმა „მე“-თი იწყება (მეორე … მეოცე, მეორმოცე, მესამოცე,
# მეოთხმოცე, მეასე … მეცხრაასე, მეათასე) → „მე-10“; შედგენილი (ოცდამეერთე, ასმეორე) → „21-ე“, „102-ე“.
_ORD_ME = set(range(2, 21)) | {40, 60, 80, 1000} | set(range(100, 1000, 100))


def ordinal(n) -> str:
    """რიგითი რიცხვი ციფრით: 1 → „1-ლი“, 10 → „მე-10“, 21 → „21-ე“, 100 → „მე-100“.
    ადრე ყველგან „10-ე“ იწერებოდა, რაც შეცდომაა."""
    n = int(n)
    if n == 1:
        return "1-ლი"
    return f"მე-{n}" if n in _ORD_ME else f"{n}-ე"


def fix_ordinals(s: str) -> str:
    """ტექსტში არასწორი „10-ე“ → „მე-10“ (წყაროდან გადმოტანილ მნიშვნელობებშიც). „21-ე“, „414-ე“ სწორია — რჩება."""
    if not s or "-ე" not in s:
        return s
    return re.sub(r"(?<![\dა-ჰ-])(?:მე\s*-\s*)?(\d{1,4})\s*-\s*ე(?![ა-ჰ])",
                  lambda m: ordinal(m.group(1)) if int(m.group(1)) in _ORD_ME else m.group(0), s)


MONTHS_DAT = ["იანვარს", "თებერვალს", "მარტს", "აპრილს", "მაისს", "ივნისს",
              "ივლისს", "აგვისტოს", "სექტემბერს", "ოქტომბერს", "ნოემბერს", "დეკემბერს"]


def date_dative(t):
    """(2022,7,21) → '2022 წლის 21 ივლისს'"""
    if not t:
        return ""
    return f"{t[0]} წლის {t[2]:02d} {MONTHS_DAT[t[1] - 1]}"


def deadline_phrase(t, current_year):
    """„არაუგვიანეს …“-ის შემდეგ: 'მიმდინარე წლის 02 აპრილისა' (ან '2027 წლის 05 იანვრისა')."""
    if not t:
        return ""
    y = "მიმდინარე წლის" if t[0] == current_year else f"{t[0]} წლის"
    return f"{y} {t[2]:02d} {MONTHS_GEN[t[1] - 1]}ა"
