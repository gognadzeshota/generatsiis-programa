# -*- coding: utf-8 -*-
"""შეხსენებები (v46) — ურბანულის სააგენტოსთვის გაგზავნილი წერილების პასუხის ვადები.

წერილის შექმნისას (LetterView.generate) ჩანაწერი ავტომატურად ემატება: ქეისის სახელი (ერთ-ერთი მესაკუთრე),
განცხადების ნომერი, წერილში მითითებული ვადა. ერთი და იმავე განცხადებაზე წერილის ხელახლა შექმნისას ახალი
ჩანაწერი აღარ ემატება — არსებული ახლდება (ხელით შესწორებული სახელი და „პასუხი მოვიდა“ რჩება).

ფაილი: %APPDATA%\\Brdzaneba\\shexsenebebi.json — ატომური ჩაწერა (დროებითი ფაილი → os.replace).
წაშლილი ჩანაწერი ფაილიდან მაშინვე იშლება; „დაბრუნება“ მას მეხსიერებიდან აღადგენს (იგივე ადგილას).
ამიტომ წაშლილი მონაცემი პროგრამაში არ გროვდება და მას არ ანელებს."""
import datetime as _dt
import json
import os
import time
import uuid

import userdata as ud

PATH = os.path.join(ud.DATA_DIR, "shexsenebebi.json")
YELLOW_DAYS = 2              # ამდენი დღე (და ნაკლები) დარჩა → ყვითელი; ვადის დღე და შემდეგ → წითელი


def _parse(s):
    try:
        d, m, y = (int(x) for x in str(s).strip().split("."))
        return _dt.date(y, m, d)
    except Exception:
        return None


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("items") if isinstance(data, dict) else data
        return [x for x in items if isinstance(x, dict) and x.get("id")] if isinstance(items, list) else []
    except Exception:
        return []


def save(items):
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "items": items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, PATH)
    except Exception:
        pass


def add_or_update(name, qn, deadline, path="", answer_by=""):
    """ახალი ჩანაწერი ან (იგივე განცხადების ნომერზე) არსებულის განახლება. აბრუნებს ჩანაწერს."""
    items = load()
    key = "".join(str(qn).split()).upper()
    it = next((x for x in items if key and "".join(str(x.get("qn", "")).split()).upper() == key), None)
    if it is None:
        it = {"id": uuid.uuid4().hex[:12], "name": name, "qn": qn, "t": time.time(), "done": False}
        items.append(it)
    elif not it.get("name_manual"):
        it["name"] = name or it.get("name", "")
    it["deadline"] = deadline              # ურბანულისთვის მიცემული ვადა (წერილში)
    it["answer_by"] = answer_by            # განცხადებაზე პასუხის ბოლო დღე
    it["path"] = path
    it["upd"] = time.time()
    save(items)
    return it


def update(item_id, **kw):
    items = load()
    for x in items:
        if x["id"] == item_id:
            x.update(kw)
    save(items)


def remove(ids):
    """ids — წასაშლელი id-ები. აბრუნებს [(ადგილი, ჩანაწერი)] — „დაბრუნებისთვის“."""
    ids = set(ids)
    items = load()
    gone = [(i, x) for i, x in enumerate(items) if x["id"] in ids]
    save([x for x in items if x["id"] not in ids])
    return gone


def restore(gone):
    items = load()
    have = {x["id"] for x in items}
    for i, x in sorted(gone, key=lambda p: p[0]):
        if x["id"] not in have:
            items.insert(min(i, len(items)), x)
    save(items)


def days_left(item, today=None):
    d = _parse(item.get("deadline"))
    if d is None:
        return None
    return (d - (today or _dt.date.today())).days


def state(item, today=None):
    """done (პასუხი მოვიდა) | red (ვადის დღე ან გასული) | yellow (≤ 2 დღე) | normal | unknown (თარიღი არ არის)."""
    if item.get("done"):
        return "done"
    n = days_left(item, today)
    if n is None:
        return "unknown"
    if n <= 0:
        return "red"
    if n <= YELLOW_DAYS:
        return "yellow"
    return "normal"


def red_count(items=None, today=None):
    return sum(1 for x in (load() if items is None else items) if state(x, today) == "red")


def days_text(item, today=None):
    if item.get("done"):
        return "პასუხი მოვიდა"
    n = days_left(item, today)
    if n is None:
        return "—"
    if n > 1:
        return f"{n} დღე"
    if n == 1:
        return "ხვალ"
    if n == 0:
        return "დღეს"
    return f"გასულია {-n} დღით"
