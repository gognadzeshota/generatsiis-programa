# -*- coding: utf-8 -*-
"""ბრუნვების ლექსიკონი (v37): სიტყვა → ნათესაობითი ბრუნვა.

რატომ: ბრუნვის წესები (georgian.genitive_word, engine._gen_name) ზოგ სიტყვაზე ცდება — კუმშვადი ფუძეები
(წერეთელი → წერეთლის, ისანი → ისნის, დიღომი → დიღმის), „-ა“-ზე დამთავრებული გეოგრაფიული სახელები
(მთაწმინდა → მთაწმინდის, მაშინ როცა გვარი კოსტავა → კოსტავას), „-ე“-ზე დამთავრებული (ვაკე → ვაკის).
ლექსიკონი ამ სიტყვებს ინახავს და **წესზე მაღლა დგას**: თუ სიტყვა ლექსიკონშია, ჩაიწერება ლექსიკონის ფორმა.

მოქმედებს ყველგან, სადაც სიტყვა ბრუნავს: მისამართის ქუჩის სახელი, ადგილის სახელი ქუჩის გარეშე
(„…, ხეხილსანერგე მეურნეობა“ → „…მეურნეობაში“) და პირების (განმცხადებელი, წარმომადგენელი) გვარი — ბოლო სიტყვა. ფაილი: %APPDATA%\\Brdzaneba\\leksikoni.json — განახლებისას არ იკარგება.
"""
import json
import os
import threading

import userdata as ud

PATH = os.path.join(ud.DATA_DIR, "leksikoni.json")

# საწყისი ჩანაწერები (პირველი გაშვებისას იწერება ფაილში; შემდეგ მომხმარებელი თავად ასწორებს/შლის/ამატებს)
SEED = [
    # კუმშვადი ფუძეები — წესი „წერეთელის“, „ისანის“ და ა.შ. დაწერდა
    ("წერეთელი", "წერეთლის"), ("აღმაშენებელი", "აღმაშენებლის"), ("გორგასალი", "გორგასლის"),
    ("მაჩაბელი", "მაჩაბლის"), ("ამილახვარი", "ამილახვრის"), ("მღვდელი", "მღვდლის"),
    ("ისანი", "ისნის"), ("დიღომი", "დიღმის"), ("კოჯორი", "კოჯრის"), ("ავლაბარი", "ავლაბრის"),
    ("აბასთუმანი", "აბასთუმნის"), ("ყვარელი", "ყვარლის"), ("გარდაბანი", "გარდაბნის"),
    # „-ე“-ზე დამთავრებული (არა „-ძე“) — წესი „ვაკეს“ დაწერდა
    ("ვაკე", "ვაკის"), ("დიდუბე", "დიდუბის"), ("ახალციხე", "ახალციხის"), ("საჩხერე", "საჩხერის"),
    ("ბრწყინვალე", "ბრწყინვალის"), ("მეფე", "მეფის"), ("ერეკლე", "ერეკლეს"),
    # „-ა“-ზე დამთავრებული ადგილის სახელები — წესი (როგორც გვარში: კოსტავას) „მთაწმინდას“ დაწერდა
    ("მთაწმინდა", "მთაწმინდის"), ("ვერა", "ვერის"), ("ორთაჭალა", "ორთაჭალის"), ("ავჭალა", "ავჭალის"),
    ("ფონიჭალა", "ფონიჭალის"), ("ოქროყანა", "ოქროყანის"), ("ტაბახმელა", "ტაბახმელის"), ("თემქა", "თემქის"),
    ("სანზონა", "სანზონის"), ("კუკია", "კუკიის"), ("ნარიყალა", "ნარიყალის"), ("გორა", "გორის"),
    ("მთა", "მთის"), ("მცხეთა", "მცხეთის"), ("ჭიათურა", "ჭიათურის"), ("გაგრა", "გაგრის"),
    ("წალკა", "წალკის"), ("წალენჯიხა", "წალენჯიხის"), ("ახმეტა", "ახმეტის"), ("ნინოწმინდა", "ნინოწმინდის"),
    ("ასპინძა", "ასპინძის"), ("ქედა", "ქედის"), ("თერჯოლა", "თერჯოლის"), ("სამტრედია", "სამტრედიის"),
    ("მეურნეობა", "მეურნეობის"),
    ("აბაშა", "აბაშის"), ("მესტია", "მესტიის"), ("გურია", "გურიის"),
    # ადრე კოდში ჩაწერილი გამონაკლისები (engine._GEN_EXC)
    ("მთაწმინდელი", "მთაწმინდელის"), ("ბარათაშვილი", "ბარათაშვილის"), ("ხიმშიაშვილი", "ხიმშიაშვილის"),
]

# ადგილობითი (სად?) — უბნები/დასახლებები, რომლებიც მისამართში ცალკე მოდის („ვაკე, … ქუჩა“ → „ვაკეში, …“)
# და „სოფელი X“ → „სოფელ Xში“. „-ზე“ თუ „-ში“ წესით ვერ დგინდება (საბურთალოზე, მაგრამ ვაკეში) — ამიტომ აქ.
SEED_LOC = {
    "ვაკე": "ვაკეში", "საბურთალო": "საბურთალოზე", "ისანი": "ისანში", "დიღომი": "დიღომში", "ავლაბარი": "ავლაბარში",
    "მთაწმინდა": "მთაწმინდაზე", "ვერა": "ვერაზე", "ორთაჭალა": "ორთაჭალაში", "ავჭალა": "ავჭალაში",
    "ფონიჭალა": "ფონიჭალაში", "ოქროყანა": "ოქროყანაში", "ტაბახმელა": "ტაბახმელაში", "თემქა": "თემქაზე",
    "სანზონა": "სანზონაში", "კუკია": "კუკიაში", "კოჯორი": "კოჯორში", "დიდუბე": "დიდუბეში",
    "მეურნეობა": "მეურნეობაში",
}

_lock = threading.Lock()
_cache = None          # {სიტყვა: ნათესაობითი}
_loc = {}              # {სიტყვა: ადგილობითი} (v39, არასავალდებულო: ვაკე → ვაკეში)
_mtime = None


def _norm(w):
    return (w or "").strip().strip(",.;:").strip()


def _load():
    global _cache, _mtime, _loc
    try:
        m = os.path.getmtime(PATH)
    except OSError:
        m = None
    if _cache is not None and m == _mtime:
        return _cache
    data = None
    if m is not None:
        try:
            with open(PATH, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = None
    wrote = False
    if not isinstance(data, list):
        data = [{"სიტყვა": a, "ნათესაობითი": b, **({"ადგილობითი": SEED_LOC[a]} if a in SEED_LOC else {})}
                for a, b in SEED]
        wrote = True
    elif not any(isinstance(it, dict) and it.get("ადგილობითი") for it in data):
        # v39: ადრე ადგილობითი ველი არ არსებობდა — საწყისი ფორმები ერთხელ ემატება არსებულ ჩანაწერებს
        for it in data:
            if isinstance(it, dict) and _norm(it.get("სიტყვა")) in SEED_LOC:
                it["ადგილობითი"] = SEED_LOC[_norm(it.get("სიტყვა"))]
                wrote = True
    if wrote:
        _write(data)
        try:
            m = os.path.getmtime(PATH)
        except OSError:
            m = None
    _cache, _loc = {}, {}
    for it in data:
        if not isinstance(it, dict):
            continue
        a, b = _norm(it.get("სიტყვა")), _norm(it.get("ნათესაობითი"))
        if a and b:
            _cache[a] = b
            c = _norm(it.get("ადგილობითი"))
            if c:
                _loc[a] = c
    _mtime = m
    return _cache


def _write(items):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PATH)                      # ატომური ჩაწერა — გათიშვისას ფაილი არ ზიანდება


def lookup(word):
    """სიტყვის ნათესაობითი ლექსიკონიდან ან None. ინიციალი წინ („თ.ერისთავი“) — ეძებს წერტილის შემდეგ ნაწილს."""
    w = _norm(word)
    if not w:
        return None
    with _lock:
        d = _load()
    if w in d:
        return d[w]
    if "." in w:
        head, _, tail = w.rpartition(".")
        if tail in d:
            return head + "." + d[tail]
    return None


def lookup_phrase(words):
    """რამდენიმესიტყვიანი ჩანაწერი (v39): [„დავით“, „აღმაშენებელი“] → (2, „დავით აღმაშენებლის“).
    ეძებს ყველაზე გრძელ ბოლოსართს, რომელიც ლექსიკონშია; ვერ იპოვა → (0, None). ერთი სიტყვაც ითვლება."""
    with _lock:
        d = _load()
    for n in range(len(words), 0, -1):
        key = " ".join(_norm(w) for w in words[-n:])
        if key in d:
            return n, d[key]
    return 0, None


def lookup_loc(word):
    """ადგილობითი ბრუნვა ლექსიკონიდან (ვაკე → ვაკეში) ან None."""
    w = _norm(word)
    with _lock:
        _load()
        return _loc.get(w)


def items():
    """[(სიტყვა, ნათესაობითი)] — ანბანის რიგით."""
    with _lock:
        d = _load()
    return sorted(d.items(), key=lambda kv: kv[0])


def items3():
    """[(სიტყვა, ნათესაობითი, ადგილობითი ან „“)] — ანბანის რიგით."""
    with _lock:
        d = _load()
        loc = dict(_loc)
    return [(a, b, loc.get(a, "")) for a, b in sorted(d.items(), key=lambda kv: kv[0])]


def save(pairs):
    """მთლიანი ლექსიკონის შენახვა: [(სიტყვა, ნათესაობითი)] ან [(სიტყვა, ნათესაობითი, ადგილობითი)].
    ორწევრიან სიაზე არსებული ადგილობითი ფორმები ინახება (ადრე ასეთი ველი არ არსებობდა)."""
    global _cache, _mtime
    with _lock:
        _load()
        old_loc = dict(_loc)
    clean, seen = [], set()
    for p in pairs:
        a, b = _norm(p[0]), _norm(p[1])
        c = _norm(p[2]) if len(p) > 2 else old_loc.get(a, "")
        if a and b and a not in seen:
            seen.add(a)
            it = {"სიტყვა": a, "ნათესაობითი": b}
            if c:
                it["ადგილობითი"] = c
            clean.append(it)
    with _lock:
        _write(clean)
        _cache, _mtime = None, None


def put(word, gen, loc=None):
    """loc=None — არსებული ადგილობითი რჩება; „“ — იშლება."""
    d = {a: [b, c] for a, b, c in items3()}
    cur = d.get(_norm(word), ["", ""])
    d[_norm(word)] = [_norm(gen), cur[1] if loc is None else _norm(loc)]
    save([(a, b, c) for a, (b, c) in d.items()])


def remove(word):
    d = {a: (b, c) for a, b, c in items3()}
    d.pop(_norm(word), None)
    save([(a, b, c) for a, (b, c) in d.items()])


def export_to(path):
    """ლექსიკონის ასლი ფაილში (კოლეგისთვის გასაზიარებლად). აბრუნებს ჩანაწერების რაოდენობას."""
    rows = items3()
    data = [dict({"სიტყვა": a, "ნათესაობითი": b}, **({"ადგილობითი": c} if c else {})) for a, b, c in rows]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ბრუნვების_ლექსიკონი": 1, "ჩანაწერები": data}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return len(data)


def read_import(path):
    """გასაზიარებელი ფაილის წაკითხვა → [(სიტყვა, ნათესაობითი, ადგილობითი)]. ფორმატი არასწორია → ValueError."""
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("ჩანაწერები")
    if not isinstance(data, list):
        raise ValueError("ფაილი ბრუნვების ლექსიკონი არ არის")
    out = []
    for it in data:
        if isinstance(it, dict):
            a, b, c = _norm(it.get("სიტყვა")), _norm(it.get("ნათესაობითი")), _norm(it.get("ადგილობითი"))
            if a and b:
                out.append((a, b, c))
    return out


def merge(rows):
    """იმპორტი: ახალი ჩანაწერები ემატება, განსხვავებული — იცვლება. აბრუნებს (დამატებული, შეცვლილი)."""
    d = {a: [b, c] for a, b, c in items3()}
    added = changed = 0
    for a, b, c in rows:
        if a not in d:
            d[a] = [b, c]; added += 1
        elif d[a][0] != b or (c and d[a][1] != c):
            d[a] = [b, c or d[a][1]]; changed += 1
    save([(a, b, c) for a, (b, c) in d.items()])
    return added, changed


def reset_to_seed():
    save([(a, b, SEED_LOC.get(a, "")) for a, b in SEED])
