# -*- coding: utf-8 -*-
"""ფილების/ეკრანების ხატულები — ხაზოვანი, ერთნაირი სისქის და მომრგვალებული კუთხეებით.

ადრე ფილებზე ემოჯი (✉ 📄 📝 🏛 👤) იყო: Windows-ზე თითოეულს თავისი შრიფტი და ზომა აქვს, ამიტომ
ერთი ფილის ხატულა დიდი ჩანდა, მეორისა — პატარა, ხაზების სისქეც განსხვავებული იყო. აქ ყველა ხატულა
ერთ 24×24 ბადეზეა დახატული, ერთი და იმავე ხაზის სისქით (2 ერთეული), მომრგვალებული წვეროებით და
ბოლოებით; PIL-ით იხატება 8-ჯერ დიდად და მცირდება (გლუვი კიდეები), ფონი გამჭვირვალეა (PNG). ყველა კუთხე და ხაზის ბოლო მომრგვალებულია."""
import base64
import io
import math
import tkinter as tk

SS = 8                      # სუპერსემპლინგი
STROKE = 2.0                # ხაზის სისქე 24-ერთეულიან ბადეზე (ყველა ხატულაზე ერთნაირი)

# ძველი ემოჯი → ხატულის სახელი (STAGES-ში ემოჯი რჩება ტექსტური ალტერნატივისთვის)
EMOJI = {"✉": "mail", "📄": "doc", "📝": "topic", "🏛": "bank", "👤": "user"}


def _rounded(pts, r, closed):
    """მრავალკუთხედი → გლუვი გზა: ყოველ წვეროზე r რადიუსის რკალი (fillet)."""
    n = len(pts)
    out = []
    rng = range(n) if closed else range(1, n - 1)
    if not closed:
        out.append(pts[0])
    for i in rng:
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        rr = r[i] if isinstance(r, (list, tuple)) else r
        v1 = (p0[0] - p1[0], p0[1] - p1[1]); v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if rr <= 0 or l1 == 0 or l2 == 0:
            out.append(p1); continue
        u1 = (v1[0] / l1, v1[1] / l1); u2 = (v2[0] / l2, v2[1] / l2)
        cos = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        ang = math.acos(cos)
        if ang < 1e-3 or abs(ang - math.pi) < 1e-3:
            out.append(p1); continue
        t = min(rr / math.tan(ang / 2), l1 / 2, l2 / 2)      # წვეროდან რკალის დასაწყისამდე
        a = (p1[0] + u1[0] * t, p1[1] + u1[1] * t)
        b = (p1[0] + u2[0] * t, p1[1] + u2[1] * t)
        steps = 10
        for k in range(steps + 1):                           # კვადრატული ბეზიე a → წვერო → b
            s = k / steps
            out.append(((1 - s) ** 2 * a[0] + 2 * (1 - s) * s * p1[0] + s * s * b[0],
                        (1 - s) ** 2 * a[1] + 2 * (1 - s) * s * p1[1] + s * s * b[1]))
    if not closed:
        out.append(pts[-1])
    else:
        out.append(out[0])
    return out


def _pencil(tip, end, half=2.1, tip_len=3.2):
    tx, ty = tip; ex, ey = end
    L = math.hypot(ex - tx, ey - ty)
    ux, uy = (ex - tx) / L, (ey - ty) / L
    nx, ny = -uy, ux
    bx, by = tx + ux * tip_len, ty + uy * tip_len
    return [tip, (bx + nx * half, by + ny * half), (ex + nx * half, ey + ny * half),
            (ex - nx * half, ey - ny * half), (bx - nx * half, by - ny * half)]


# ხატულა = ელემენტების სია: ("path", წერტილები, რადიუსი, დახურული) | ("circle", ცენტრი, რადიუსი)
# ყველა ხატულა ერთ ჩარჩოში ჯდება: უდიდესი მხარე 18 ერთეულია (ბადის ცენტრში) — ადრე ბრძანების (დოკუმენტის)
# ხატულა წერილისაზე (კონვერტზე) დიდი ჩანდა. ყველა კუთხე მომრგვალებულია (წვეტიანი კუთხე არცერთს აქვს).
R = 3.5                      # კონტურის კუთხის რადიუსი — ყველა ხატულაზე ერთი


def _arc(cx, cy, r, a0, a1, n=26):
    """რკალი წერტილებად (გრადუსები, საათის ისრის საწინააღმდეგოდ; y ქვემოთ) — მრგვალი ისრებისთვის."""
    import math
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy - r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
SHAPES = {
    "mail": [
        ("path", [(3, 5.5), (21, 5.5), (21, 18.5), (3, 18.5)], R, True),
        ("path", [(3.7, 8.3), (12, 13.6), (20.3, 8.3)], R, False),
    ],
    "doc": [
        ("path", [(5.5, 3), (18.5, 3), (18.5, 21), (5.5, 21)], R, True),
        ("path", [(9, 8.5), (15, 8.5)], 0, False),
        ("path", [(9, 12.2), (15, 12.2)], 0, False),
        ("path", [(9, 15.9), (12.6, 15.9)], 0, False),
    ],
    "topic": [
        ("path", [(11.5, 4), (4, 4), (4, 20), (20, 20), (20, 12.5)], R, False),
        ("path", _pencil((9.4, 14.6), (19.8, 4.2), half=2.0, tip_len=3.0), [1.2, 1.4, 1.6, 1.6, 1.4], True),
    ],
    "bank": [
        ("path", [(3.5, 9.6), (12, 4), (20.5, 9.6)], [1.8, 2.4, 1.8], True),
        ("path", [(7, 12.8), (7, 17)], 0, False),
        ("path", [(12, 12.8), (12, 17)], 0, False),
        ("path", [(17, 12.8), (17, 17)], 0, False),
        ("path", [(4, 20.6), (20, 20.6)], 0, False),
    ],
    # ღილაკების ხატულები (docflow): ატვირთვა — მომზადება, გარე ბმული — ნახვა, საათი — მიმდინარეობს
    "upload": [
        ("path", [(4, 14.5), (4, 20), (20, 20), (20, 14.5)], R, False),
        ("path", [(12, 15.5), (12, 4)], 0, False),
        ("path", [(7.5, 8.5), (12, 4), (16.5, 8.5)], 1.6, False),
    ],
    "open": [
        ("path", [(10.5, 4), (4, 4), (4, 20), (20, 20), (20, 13.5)], R, False),
        ("path", [(11.5, 12.5), (20, 4)], 0, False),
        ("path", [(14, 4), (20, 4), (20, 10)], 1.6, False),
    ],
    "clock": [
        ("circle", (12, 12), 8.5),
        ("path", [(12, 7.2), (12, 12), (15.4, 14)], 1.2, False),
    ],
    "user": [
        ("circle", (12, 8.3), 4.2),
        ("path", [(5, 21), (5, 16), (19, 16), (19, 21)], 4.5, False),
    ],
    # სტატუსის/ღილაკის სიმბოლოები (ადრე ტექსტური ✔ ✕ ✖ ⚠ ✎ ⏳ • ○ — Windows-ის შრიფტით, ძველმოდურად ჩანდა)
    "check": [("path", [(4.5, 12.8), (9.6, 17.6), (19.5, 6.6)], 1.4, False)],
    "x": [("path", [(6.5, 6.5), (17.5, 17.5)], 0, False), ("path", [(17.5, 6.5), (6.5, 17.5)], 0, False)],
    "x_circle": [("circle", (12, 12), 9),
                 ("path", [(9, 9), (15, 15)], 0, False), ("path", [(15, 9), (9, 15)], 0, False)],
    "warn": [("path", [(12, 3.6), (21.2, 19.6), (2.8, 19.6)], [2.8, 3.0, 3.0], True),
             ("path", [(12, 9.6), (12, 13.6)], 0, False), ("fill", (12, 16.6), 1.25)],
    "edit": [("path", _pencil((4.6, 19.4), (17.6, 6.4), half=2.3, tip_len=3.3), [1.0, 1.3, 1.6, 1.6, 1.3], True),
             ("path", [(15.0, 4.6), (19.4, 9.0)], 0, False)],
    "dot": [("fill", (12, 12), 3.6)],
    "ring": [("circle", (12, 12), 6.5)],
    "trash": [("path", [(4, 6.5), (20, 6.5)], 0, False),
              ("path", [(9.5, 6.5), (9.5, 4), (14.5, 4), (14.5, 6.5)], 1.2, False),
              ("path", [(6, 6.5), (7.2, 20), (16.8, 20), (18, 6.5)], [0, 2.2, 2.2, 0], False)],
    "plus": [("path", [(12, 5), (12, 19)], 0, False), ("path", [(5, 12), (19, 12)], 0, False)],
    "book": [("path", [(5.5, 3), (18.5, 3), (18.5, 21), (5.5, 21)], R, True),
             ("path", [(9.2, 3.6), (9.2, 20.4)], 0, False),
             ("path", [(12, 8.5), (15.5, 8.5)], 0, False)],
    "search": [("circle", (10.5, 10.5), 6), ("path", [(15, 15), (20, 20)], 0, False)],
    # v39: ჩამოტვირთვა (იმპორტი), შაბლონი (დოკუმენტი + ფანქარი), წამზომი (docflow-ის დრო), ყველა ფაილის გახსნა
    "download": [
        ("path", [(4, 14.5), (4, 20), (20, 20), (20, 14.5)], R, False),
        ("path", [(12, 4), (12, 15)], 0, False),
        ("path", [(7.5, 10.5), (12, 15), (16.5, 10.5)], 1.6, False),
    ],
    "template": [
        ("path", [(13, 21), (4.5, 21), (4.5, 3), (16.5, 3), (16.5, 9.5)], [0, R, R, R, 0], False),
        ("path", [(8, 8), (13, 8)], 0, False),
        ("path", [(8, 11.6), (11.5, 11.6)], 0, False),
        ("path", _pencil((11.6, 20.4), (20.4, 11.6), half=2.0, tip_len=3.0), [1.1, 1.3, 1.5, 1.5, 1.3], True),
    ],
    "timer": [
        ("circle", (12, 13.6), 7.6),
        ("path", [(9.6, 3.2), (14.4, 3.2)], 0, False),
        ("path", [(12, 3.4), (12, 6)], 0, False),
        ("path", [(12, 13.6), (12, 9.6)], 0, False),
    ],
    "files": [
        ("path", [(8.5, 5.5), (8.5, 3), (19.5, 3), (19.5, 16.5), (16, 16.5)], [0, 2.6, 2.6, 2.6, 0], False),
        ("path", [(4.5, 7), (15.5, 7), (15.5, 21), (4.5, 21)], R, True),
        ("path", [(7.8, 12), (12.2, 12)], 0, False),
        ("path", [(7.8, 15.6), (12.2, 15.6)], 0, False),
    ],
    # „ახალი ქეისი“ — მრგვალი ისარი საათის ისრის საწინააღმდეგოდ (↺). v43: ადრე ისრის წვერო რკალს მოწყვეტილი
    # და ცალმხრივად გადახრილი იყო (ისარი „არ იკითხებოდა“); ახლა რკალი ზედა-მარცხენა კუთხეში შედის და ბოლოვდება
    # კუთხოვანი წვეროთი (ჰორიზონტალური + ვერტიკალური ხაზი) — სტანდარტული „თავიდან“ ხატულის ფორმა.
    "reset": [
        ("path", _arc(12, 12, 8, 180, 495, n=40) + [(4.0, 8.44)], 0, False),
        ("path", [(4.0, 4.0), (4.0, 8.44), (8.44, 8.44)], 1.4, False),
    ],
    "calendar": [
        ("path", [(3.5, 5.5), (20.5, 5.5), (20.5, 20.5), (3.5, 20.5)], R, True),
        ("path", [(3.5, 10), (20.5, 10)], 0, False),
        ("path", [(8, 3), (8, 7.5)], 0, False),
        ("path", [(16, 3), (16, 7.5)], 0, False),
        ("fill", (8.5, 14.6), 1.2), ("fill", (12, 14.6), 1.2), ("fill", (15.5, 14.6), 1.2),
    ],
    "undo": [("path", [(9, 5), (4.5, 9.5), (9, 14)], 1.4, False),
             ("path", [(4.5, 9.5), (14.5, 9.5), (19.5, 12.5), (19.5, 15.5), (14.5, 19)], [0, 4, 4, 4, 0], False)],
}

# ტექსტური სიმბოლო → ხატულა (app.py ამით ცვლის ✔ ✕ ✖ … წარწერების დასაწყისში)
GLYPHS = {"✔": "check", "✓": "check", "✕": "x", "×": "x", "✖": "x_circle", "⚠": "warn", "✎": "edit",
          "⏳": "clock", "•": "dot", "○": "ring"}


def _render(name, size, color, stroke):
    from PIL import Image, ImageDraw
    n = size * SS
    k = n / 24.0
    pic = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(pic)
    w = max(1, int(round(stroke * k)))
    cap = w / 2.0

    def dot(x, y):
        d.ellipse([x - cap, y - cap, x + cap, y + cap], fill=color)

    for el in SHAPES[name]:
        if el[0] == "fill":                   # სავსე წრე (წერტილი, „!“-ის ქვედა ნაწილი)
            (cx, cy), r = el[1], el[2]
            d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], fill=color)
            continue
        if el[0] == "circle":
            (cx, cy), r = el[1], el[2]
            cx, cy, r = cx * k, cy * k, r * k
            d.ellipse([cx - r - cap, cy - r - cap, cx + r + cap, cy + r + cap], fill=color)
            d.ellipse([cx - r + cap, cy - r + cap, cx + r - cap, cy + r - cap], fill=(0, 0, 0, 0))
            continue
        _, pts, r, closed = el
        path = [(x * k, y * k) for x, y in _rounded(pts, r, closed)]
        d.line(path, fill=color, width=w, joint="curve")
        for x, y in path:                     # მომრგვალებული ბოლოები/შეერთებები (PIL-ის ხაზს ბრტყელი ბოლო აქვს)
            dot(x, y)
    return pic.resize((size, size), Image.LANCZOS)


_cache = {}


def icon(master, name, size, color, stroke=STROKE):
    """Tk-ს სურათი (გამჭვირვალე ფონით). name — SHAPES-ის გასაღები ან ძველი ემოჯი."""
    name = EMOJI.get(name, name)
    key = (name, size, color.upper(), stroke)
    im = _cache.get(key)
    if im is None:
        buf = io.BytesIO()
        _render(name, size, color, stroke).save(buf, "PNG")
        im = tk.PhotoImage(master=master, data=base64.b64encode(buf.getvalue()).decode())
        _cache[key] = im
    return im
