# -*- coding: utf-8 -*-
"""სამუშაო დღეების დათვლა საქართველოს შრომის კოდექსით დადგენილი უქმე დღეების გათვალისწინებით."""
import datetime as dt

# ფიქსირებული უქმე დღეები (თვე, დღე)
FIXED = [
    (1, 1), (1, 2),      # ახალი წელი
    (1, 7),              # შობა
    (1, 19),             # ნათლისღება
    (3, 3),              # დედის დღე
    (3, 8),              # ქალთა საერთაშორისო დღე
    (4, 9),              # ეროვნული ერთიანობის დღე
    (5, 9),              # ფაშიზმზე გამარჯვების დღე
    (5, 12),             # ანდრია პირველწოდებულის დღე
    (5, 17),             # ოჯახის სიწმინდისა და მშობლების პატივისცემის დღე
    (5, 26),             # დამოუკიდებლობის დღე
    (8, 28),             # მარიამობა
    (10, 14),            # მცხეთობა (სვეტიცხოვლობა)
    (11, 23),            # გიორგობა
]

FEE_DAYS = {"ა": 15, "ბ": 10, "გ": 8, "დ": 5, "ე": 3}


def orthodox_easter(year: int) -> dt.date:
    """მართლმადიდებლური აღდგომა (იულიუსის კალენდრით გამოთვლა + გრიგორიანულზე გადაყვანა)."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = ((d + e + 114) % 31) + 1
    julian = dt.date(year, month, day)
    return julian + dt.timedelta(days=13)          # 1900–2099 წლებისთვის


_CACHE = {}


def holidays(year: int, extra=()):
    """წლის უქმე დღეები. შედეგი ქეშდება — ადრე ყოველი დღის შემოწმებაზე თავიდან ითვლებოდა."""
    extra_y = frozenset(x for x in extra if isinstance(x, dt.date) and x.year == year)
    key = (year, extra_y)
    h = _CACHE.get(key)
    if h is None:
        h = {dt.date(year, m, d) for m, d in FIXED}
        e = orthodox_easter(year)
        h |= {e - dt.timedelta(days=2), e - dt.timedelta(days=1), e, e + dt.timedelta(days=1)}  # დიდი პარასკევი … აღდგომის ორშაბათი
        h |= extra_y
        h = frozenset(h)
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[key] = h
    return h


def is_workday(d: dt.date, extra=()) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year, extra)


def nth_workday_after(start: dt.date, n: int, extra=()) -> dt.date:
    """ათვლა იწყება start-ის მომდევნო დღიდან; აბრუნებს n-ე სამუშაო დღეს."""
    d, k = start, 0
    n = max(1, int(n))
    while k < n:
        d += dt.timedelta(days=1)
        if is_workday(d, extra):
            k += 1
    return d


def prev_workday(d: dt.date, extra=()) -> dt.date:
    d -= dt.timedelta(days=1)
    while not is_workday(d, extra):
        d -= dt.timedelta(days=1)
    return d


def letter_deadline(app_date: dt.date, fee_letter: str, extra=()):
    """(განხილვის ბოლო დღე, წერილში მისათითებელი თარიღი = ერთი სამუშაო დღით ადრე)"""
    n = FEE_DAYS[fee_letter]
    last = nth_workday_after(app_date, n, extra)
    return last, prev_workday(last, extra)
