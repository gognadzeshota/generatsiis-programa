# -*- coding: utf-8 -*-
"""ფერები — დღე/ღამე, ერთ ადგილას.

კოდი ყველგან **დღის** ფერს წერს (NAVY, CARD, „#EEF3FB“…), დახატვისას კი `bg()`/`fg()`/`icon_color()` ღამის
რეჟიმში თარგმნის — ფორმულები და პალიტრა v60-ის theme.py-დანაა (GitHub dark), ამიტომ ფერები ზუსტად იგივეა.
Qt-ში ყველაფერი დახატვის მომენტში კითხულობს ფერს: გადართვისას საკმარისია თავიდან დახატვა — ერთ კადრში.
"""
import colorsys

MODE = "light"

NAVY, BLUE, BLUE_D = "#1F3A5F", "#2E6BD9", "#2457B5"
BG, CARD, BORDER = "#EEF2F7", "#FFFFFF", "#D5DCE6"
TEXT, MUTED = "#1E2A38", "#6B7785"
GREEN, GREEN_D = "#2E9E5B", "#24804A"
NAV_BAND = "#2A4870"
HEAD_BTN, HEAD_BTN_H = "#2C4D78", "#36598A"     # ღილაკი მუქ ზოლზე
FEE_BG = "#E9EEF5"
LIGHT_BTN = ("#EEF2F7", "#E1E8F1")              # ღია ღილაკის ფონი / მიტანისას
HOVER_BG = "#EEF3FB"
POP_BORDER = "#C9D6EA"


def set_mode(mode):
    global MODE
    MODE = "dark" if mode == "dark" else "light"


def is_dark():
    return MODE == "dark"


def mix(a, b, t):
    """a ფერიდან b-სკენ t წილით."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


_BG_EXACT = {
    "#EEF2F7": "#0D1117",      # BG — გვერდის ფონი
    "#FFFFFF": "#161B22",      # CARD — ბარათი
    "#F7F9FC": "#1A2029",
    "#F3F5F9": "#1C222B",
    "#D5DCE6": "#30363D",      # BORDER
    "#1F3A5F": "#171C25",      # NAVY — ზედა ზოლი
    "#2A4870": "#1C2330",      # NAV_BAND
}
_FG_EXACT = {
    "#1E2A38": "#E6EDF3",      # TEXT
    "#6B7785": "#8B949E",      # MUTED
    "#1F3A5F": "#CDD9E5",      # NAVY სათაურად
}
_memo_bg, _memo_fg = {}, {}


def norm(c):
    """ფერი → „#RRGGBB“ (დიდი ასოებით) ან None."""
    if isinstance(c, str) and len(c) == 7 and c[0] == "#":
        return c.upper()
    if c == "white":
        return "#FFFFFF"
    return None


def _hls(c):
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)


def _hex(h, l, s):
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


# სიღიავის შებრუნება: დღის სიღიავე → ღამის (მონოტონური: რაც დღისით ღიაა, ღამით მუქია; ღია ფონის
# „hover“-ი დღისით ოდნავ მუქია → ღამით ოდნავ ღია — ორივე რეჟიმში შესამჩნევია)
_G = ((0.0, 0.95), (0.17, 0.91), (0.30, 0.82), (0.47, 0.62), (0.60, 0.50), (0.75, 0.36), (0.87, 0.215),
      (0.93, 0.165), (0.96, 0.135), (1.0, 0.11))


def _g(l):
    for (x0, y0), (x1, y1) in zip(_G, _G[1:]):
        if l <= x1:
            return y0 + (y1 - y0) * (l - x0) / (x1 - x0)
    return _G[-1][1]


def _invert(c, fg=False):
    h, l, s = _hls(c)
    nl = _g(l)
    if s < 0.12:                               # ნეიტრალური ნაცრისფერი → GitHub-ის ოდნავ ცისფერი ნაცრისფერი
        h, s = 215 / 360, (0.10 if fg else 0.16)
    elif l > 0.85:                             # პასტელის ფონი (სტატუსი, მონიშვნა) → მუქი შეფერილი
        s *= 0.5
    else:
        s *= 0.85 if fg else 0.7
    return _hex(h, nl, s)


def bg(c):
    """ფონის ფერი (ფანჯარა, ბარათი, ღილაკი, ჩარჩო, სურათის ფონი)."""
    if MODE != "dark":
        return c
    n = norm(c)
    if n is None:
        return c
    r = _memo_bg.get(n)
    if r is None:
        r = _BG_EXACT.get(n)
        if r is None:
            h, l, s = _hls(n)
            hd = h * 360
            if l >= 0.58 or s < 0.18:
                r = _invert(n)                 # ღია/ნეიტრალური ფონი → მუქი
            elif 195 <= hd <= 232 and s < 0.62 and l < 0.43:
                r = _hex(h, 0.075 + l * 0.33, s * 0.45)   # მუქი ლურჯი ზოლი (NAVY-ს ოჯახი) → მუქი ზედაპირი
            else:
                r = n                          # ფერადი ღილაკი/ზოლი — ფერი რჩება (თეთრი წარწერა იკითხება)
        _memo_bg[n] = r
    return r


def _is_light_ctx(ctx):
    n = norm(ctx) if ctx else None
    if n is None:
        return True
    return _hls(n)[1] >= 0.58 or n in ("#FFFFFF",)


def fg(c, ctx=None, keep_white=False):
    """ტექსტის/ხაზის/ხატულის ფერი. ctx — ფონი (დღის ფერით), რომელზეც დგას."""
    if MODE != "dark":
        return c
    n = norm(c)
    if n is None:
        return c
    light_ctx = _is_light_ctx(ctx)
    same = bool(ctx) and norm(ctx) == n
    key = (n, light_ctx, keep_white, same)
    r = _memo_fg.get(key)
    if r is None:
        h, l, s = _hls(n)
        if not light_ctx:                      # მუქ/ფერად ფონზე: ღია ფერი რჩება, მუქი ნათდება
            r = n if l >= 0.6 else _hex(h, 0.80, min(s, 0.6))
        elif keep_white and l >= 0.9:          # თეთრი წარწერა ფერად სურათზე (Canvas) — რჩება
            r = n
        elif same:           # ფონის ფერის ტექსტი = დამალული წარწერა — დამალულივე რჩება
            r = bg(n)
        else:
            r = _FG_EXACT.get(n)
            if r is None:
                r = _invert(n, fg=True)
                if s >= 0.3 and l < 0.75:          # ფერადი ტექსტი (ლურჯი ბმული, წითელი გაფრთხილება) — იკითხებოდეს
                    h2, l2, s2 = _hls(r)
                    if l2 < 0.66:
                        r = _hex(h2, 0.66, s2)
        _memo_fg[key] = r
    return r


def icon_color(c):
    """ხატულა: ფონი უცნობია — ღია (თეთრი) ხატულა ფერად/მუქ ფონზეა და რჩება, მუქი ნათდება."""
    if MODE != "dark":
        return c
    n = norm(c)
    if n is None:
        return c
    if _hls(n)[1] >= 0.7:
        return n
    return fg(n)
