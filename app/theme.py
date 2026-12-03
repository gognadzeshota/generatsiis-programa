# -*- coding: utf-8 -*-
"""დღის / ღამის რეჟიმი — მთელ პროგრამაზე, ყველა ფანჯარასა და ველზე.

როგორ მუშაობს: კოდი ყველგან ისევ დღის ფერებს წერს (NAVY, CARD, „#EEF3FB“…). ერთ ადგილას — Tk-ის `_options`-ში,
საიდანაც ყოველი ვიჯეტის შექმნა/configure/itemconfigure/tag_configure გადის — ღამის რეჟიმში ფერი „ითარგმნება“.
ასე 9000-სტრიქონიან ინტერფეისში ფერების ასობით ადგილი ცალ-ცალკე არ იცვლება და ახალი კოდიც ავტომატურად
იღებს ღამის ფერებს. `cget` პირიქით თარგმნის (ღამის → დღის), ამიტომ ანიმაციები (ფერის შერევა), შედარებები
(`cget("bg") == CARD`) და მომრგვალებული კუთხეები (Rounder) ძველებურად მუშაობს.

პალიტრა — GitHub-ის ღამის რეჟიმი (Primer dark): გვერდი #0D1117, ბარათი #161B22, ჩარჩო #30363D, ტექსტი #E6EDF3,
მკრთალი ტექსტი #8B949E. ფერადი ღილაკები (ლურჯი, მწვანე, იასამნისფერი…) ინარჩუნებს ფერს და თეთრ წარწერას;
ღია ფონი მუქდება, მუქი ტექსტი/ხატულა ნათდება — მუქ ფონზე მუქი არაფერი რჩება.

PIL-ით დახატული სურათები (ღილაკის ფონი, კუთხეები, ხატულები) `photo()`-ით იქმნება: რეჟიმის შეცვლისას თავიანთ
ადგილზე იხატება თავიდან (იგივე Tk სურათი), ამიტომ ვიჯეტებს ხელახლა აწყობა არ სჭირდება."""
import base64
import colorsys
import io
import time
import weakref
import tkinter as tk
from tkinter import ttk

MODE = "light"
KEY = "#FE01FD"                 # ui.KEY — გამჭვირვალე ფერი: არასოდეს ითარგმნება

BG_KEYS = {"bg", "background", "activebackground", "highlightbackground", "troughcolor", "selectbackground",
           "selectcolor", "readonlybackground", "disabledbackground", "inactiveselectbackground"}
FG_KEYS = {"fg", "foreground", "activeforeground", "disabledforeground", "selectforeground", "insertbackground",
           "highlightcolor"}
ITEM_KEYS = {"fill", "outline", "activefill", "activeoutline", "disabledfill", "disabledoutline"}

# ზუსტი შესაბამისობები (GitHub-ის ღამის პალიტრა) — დანარჩენი ფერები ფორმულით ითვლება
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
_NAMES = {"white": "#FFFFFF", "black": "#000000", "systembuttonface": "#F0F0F0", "systemwindow": "#FFFFFF",
          "systemwindowtext": "#000000", "systembuttontext": "#000000", "systemhighlight": "#0078D7",
          "systemhighlighttext": "#FFFFFF", "systemdisabledtext": "#6D6D6D", "systemwindowframe": "#646464",
          "systembuttonshadow": "#A0A0A0", "systemscrollbar": "#C8C8C8", "systeminfobackground": "#FFFFE1",
          "systeminfotext": "#000000", "systemmenu": "#F0F0F0", "systemmenutext": "#000000",
          "systembuttonhighlight": "#FFFFFF", "system3ddarkshadow": "#696969", "system3dlight": "#E3E3E3"}

_rev = {}                       # ღამის ფერი → დღის (cget-ისთვის)
_memo_bg, _memo_fg = {}, {}
_live = weakref.WeakSet()       # photo()-ით შექმნილი სურათები
_style_log = []                 # ttk.Style-ის გამოძახებები დღის ფერებით (რეჟიმის შეცვლისას თავიდან)
_root = None
_listeners = []


def is_dark():
    return MODE == "dark"


def norm(c):
    """ფერი → „#RRGGBB“ (დიდი ასოებით) ან None (თუ ფერი არ არის)."""
    if not isinstance(c, str) or not c:
        return None
    if c[0] == "#":
        if len(c) == 7:
            return c.upper()
        if len(c) == 4:
            return ("#" + "".join(ch * 2 for ch in c[1:])).upper()
        if len(c) == 13:
            return ("#" + c[1:3] + c[5:7] + c[9:11]).upper()
        return None
    n = _NAMES.get(c.lower())
    if n:
        return n
    if _root is not None:
        try:
            r, g, b = _root.winfo_rgb(c)
            h = "#%02X%02X%02X" % (r // 257, g // 257, b // 257)
            _NAMES[c.lower()] = h
            return h
        except Exception:
            return None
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
    if n is None or n == KEY:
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
        _rev.setdefault(r, n)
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
    if n is None or n == KEY:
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
        _rev.setdefault(r, n)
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


def light(c):
    """ეკრანზე ნაჩვენები ფერი → დღის ფერი (cget-ისთვის)."""
    if MODE != "dark" or not isinstance(c, str):
        return c
    n = norm(c) if c.startswith("#") else None
    if n is None:
        return c
    return _rev.get(n, c)


# ---------------------------------------------------------------- Tk-ის ფენა
_orig_options = tk.Misc._options
_orig_cget = tk.Misc.cget
_orig_create = tk.Canvas._create
_orig_itemconfigure = tk.Canvas.itemconfigure
_orig_itemcget = tk.Canvas.itemcget


def _lbg_of(w):
    """ვიჯეტის (ან უახლოესი მშობლის) ფონი დღის ფერით."""
    while w is not None:
        v = w.__dict__.get("_th_lbg")
        if v is not None:
            return v
        w = w.__dict__.get("master")
    return None


_CANON = {"bg": "background", "fg": "foreground"}


def _remember(self, d, store="_th_l"):
    """დღის ფერები ვიჯეტზე ინახება — cget და რეჟიმის გადართვა მათ იყენებს (უკუთარგმანი ერთმნიშვნელოვანი
    არ არის: ორ დღის ფერს შეიძლება ერთი ღამის ფერი შეესაბამებოდეს)."""
    m = None
    for k, v in d.items():
        if (k in BG_KEYS or k in FG_KEYS or k in ITEM_KEYS) and isinstance(v, str):
            if m is None:
                m = self.__dict__.setdefault(store, {})
            m[_CANON.get(k, k)] = v


def _translate(self, d):
    if not d:
        return d
    item = self.__dict__.get("_th_item")
    out = None
    if item is not None:                              # Canvas-ის ელემენტი
        tag = self.__dict__.get("_th_tag")
        if tag is not None:
            st = self.__dict__.setdefault("_th_items", {})
            for k, v in d.items():
                if k in ITEM_KEYS and isinstance(v, str):
                    st[(str(tag), k)] = v
        ctx = self.__dict__.get("_th_ctx") or _lbg_of(self)
        for k, v in d.items():
            if k in ITEM_KEYS and isinstance(v, str) and v:
                if out is None:
                    out = dict(d)
                if item == "text" or (item == "line" and k == "fill"):
                    out[k] = fg(v, ctx, keep_white=not self.__dict__.get("_th_ctx"))
                else:
                    out[k] = bg(v)
        return out if out is not None else d
    sub = self.__dict__.get("_th_tagcfg")
    if sub is not None:
        # Text-ის ტეგი / მენიუს ან სიის ელემენტი — ვიჯეტის საკუთარ ფერებს არ ეხება
        st = self.__dict__.setdefault("_th_tags", {})
        for k, v in d.items():
            if (k in BG_KEYS or k in FG_KEYS) and isinstance(v, str):
                st[(sub, _CANON.get(k, k))] = v
        if MODE != "dark":
            return d
        tb = d.get("background", d.get("bg"))
        ctx = tb if isinstance(tb, str) and tb else _lbg_of(self)
        for k, v in d.items():
            if isinstance(v, str) and v and (k in BG_KEYS or k in FG_KEYS):
                if out is None:
                    out = dict(d)
                out[k] = bg(v) if k in BG_KEYS else fg(v, ctx)
        return out if out is not None else d
    _remember(self, d)
    lb = None
    for k in ("bg", "background"):
        v = d.get(k)
        if isinstance(v, str) and v:
            lb = v
    if lb is not None:
        self.__dict__["_th_lbg"] = lb
    for k in ("fg", "foreground"):
        v = d.get(k)
        if isinstance(v, str) and v:
            self.__dict__["_th_lfg"] = (k, v)
    if MODE != "dark":
        return d
    ctx = lb if lb is not None else _lbg_of(self)
    # ფონი შეიცვალა, ტექსტის ფერი — არა: ღამის რეჟიმში ტექსტი ახალი ფონის მიხედვით ხელახლა ითარგმნება
    # (მაგ. ჩრდილზე/ფერად ფონზე თეთრი წარწერა)
    if lb is not None and not (d.keys() & {"fg", "foreground"}) and self.__dict__.get("_th_lfg") \
            and not isinstance(self, (tk.Canvas, ttk.Widget)):
        d = dict(d)
        k0, v0 = self.__dict__["_th_lfg"]
        d[k0] = v0
    for k, v in d.items():
        if not isinstance(v, str) or not v:
            continue
        if k in BG_KEYS:
            nv = bg(v)
        elif k in FG_KEYS:
            nv = fg(v, ctx)
        else:
            continue
        if nv is not v:
            if out is None:
                out = dict(d)
            out[k] = nv
    return out if out is not None else d


def _options_hook(self, cnf, kw=None):
    try:
        if isinstance(cnf, dict) and cnf:
            cnf = _translate(self, cnf)
        if kw:
            kw = _translate(self, kw)
    except Exception:
        pass
    return _orig_options(self, cnf, kw)


def _cget_hook(self, key):
    v = _orig_cget(self, key)
    if MODE == "dark" and isinstance(v, str) and v.startswith("#"):
        m = self.__dict__.get("_th_l")
        if m:
            lv = m.get(_CANON.get(key, key))
            if lv is not None:
                return lv
        return light(v)
    return v


def _create_hook(self, itemType, args, kw):
    self.__dict__["_th_item"] = itemType
    try:
        iid = _orig_create(self, itemType, args, kw)
    finally:
        self.__dict__["_th_item"] = None
    # შექმნისას მიცემული ფერები — ელემენტის ნომრით (რეჟიმის გადართვისთვის)
    try:
        d = dict(args[-1]) if args and isinstance(args[-1], dict) else {}
        d.update(kw or {})
        st = None
        for k, v in d.items():
            if k in ITEM_KEYS and isinstance(v, str):
                if st is None:
                    st = self.__dict__.setdefault("_th_items", {})
                st[(str(iid), k)] = v
    except Exception:
        pass
    return iid


def _itemconfigure_hook(self, tagOrId, cnf=None, **kw):
    if kw or isinstance(cnf, dict):
        try:
            t = self.type(tagOrId) if MODE == "dark" else "?"
        except tk.TclError:
            t = None
        self.__dict__["_th_item"] = t or "rectangle"
        self.__dict__["_th_tag"] = tagOrId
        try:
            return _orig_itemconfigure(self, tagOrId, cnf, **kw)
        finally:
            self.__dict__["_th_item"] = None
            self.__dict__["_th_tag"] = None
    return _orig_itemconfigure(self, tagOrId, cnf, **kw)


def _itemcget_hook(self, tagOrId, option):
    v = _orig_itemcget(self, tagOrId, option)
    if MODE == "dark" and isinstance(v, str) and v.startswith("#"):
        lv = self.__dict__.get("_th_items", {}).get((str(tagOrId), option))
        return lv if lv is not None else light(v)
    return v


# ttk-ის სტილები: დღის ფერებით ვიმახსოვრებთ და რეჟიმის მიხედვით ვთარგმნით
_orig_st_configure = ttk.Style.configure
_orig_st_map = ttk.Style.map
_orig_st_lookup = ttk.Style.lookup
_ST_BG = ("background", "fieldbackground", "bordercolor", "lightcolor", "darkcolor", "troughcolor",
          "selectbackground")
_ST_FG = ("foreground", "arrowcolor", "insertcolor", "selectforeground")


def _st_val(k, v):
    if not isinstance(v, str):
        return v
    if k in _ST_BG:
        return bg(v)
    if k in _ST_FG:
        return fg(v)
    return v


def _st_configure(self, style, query_opt=None, **kw):
    if query_opt is None and kw:
        _style_log.append(("c", style, dict(kw)))
        kw = {k: _st_val(k, v) for k, v in kw.items()}
    return _orig_st_configure(self, style, query_opt, **kw)


def _st_map(self, style, query_opt=None, **kw):
    if query_opt is None and kw:
        _style_log.append(("m", style, dict(kw)))
        kw = {k: [tuple(x[:-1]) + (_st_val(k, x[-1]),) for x in v] if isinstance(v, (list, tuple)) else v
              for k, v in kw.items()}
    return _orig_st_map(self, style, query_opt, **kw)


def _st_lookup(self, style, option, state=None, default=None):
    v = _orig_st_lookup(self, style, option, state, default)
    return light(v) if isinstance(v, str) else v


def _patch():
    """Tk-ის ფენა — მოდულის ჩატვირთვისას (app.py-ის სხვა „პაჩებამდე“, რომ მათაც ეს ვერსია დაინახონ)."""
    tk.Misc._options = _options_hook
    tk.Misc.cget = _cget_hook
    tk.Misc.__getitem__ = _cget_hook
    tk.Canvas._create = _create_hook
    tk.Canvas.itemconfigure = tk.Canvas.itemconfig = _itemconfigure_hook
    tk.Canvas.itemcget = _itemcget_hook
    ttk.Style.configure = _st_configure
    ttk.Style.map = _st_map
    ttk.Style.lookup = _st_lookup


def _sub(orig, name_arg=True):
    """Text.tag_configure, Menu.add/entryconfigure, Listbox.itemconfigure — ელემენტის ფერი (არა ვიჯეტის)."""
    def fn(self, *a, **kw):
        key = str(a[0]) if a else "?"
        prev = self.__dict__.get("_th_tagcfg")
        self.__dict__["_th_tagcfg"] = key
        try:
            return orig(self, *a, **kw)
        finally:
            self.__dict__["_th_tagcfg"] = prev
    return fn


def _patch_sub():
    tk.Text.tag_configure = tk.Text.tag_config = _sub(tk.Text.tag_configure)
    tk.Menu.add = _sub(tk.Menu.add)
    tk.Menu.insert = _sub(tk.Menu.insert)
    tk.Menu.entryconfigure = tk.Menu.entryconfig = _sub(tk.Menu.entryconfigure)
    tk.Listbox.itemconfigure = tk.Listbox.itemconfig = _sub(tk.Listbox.itemconfigure)


def _disabled():
    """დიაგნოსტიკა: settings.json → "theme_off": true — ფენა საერთოდ არ ირთვება (სიჩქარის შედარებისთვის)."""
    try:
        import userdata
        return bool(userdata.load_settings().get("theme_off"))
    except Exception:
        return False


if not _disabled():
    _patch()
    _patch_sub()


def install(root, mode="light"):
    """საწყისი რეჟიმი — ვიჯეტების აწყობამდე (settings.json-ის "theme")."""
    global _root, MODE
    _root = root
    MODE = "dark" if mode == "dark" else "light"
    _option_db()


_OPT_DONE = [False]


def _option_db():
    """ვიჯეტები, რომლებსაც ფერი პირდაპირ არ ეძლევა (ველის ფონი, კურსორი, მონიშვნა, ჩამოსაშლელის სია) — Windows-ის
    სისტემური ფერები ღამის რეჟიმში მუქი ანალოგით იცვლება (თორემ ველები თეთრი რჩებოდა)."""
    r = _root
    if r is None:
        return
    dark = MODE == "dark"
    if not dark and not _OPT_DONE[0]:
        return                                   # დღის რეჟიმი თავიდანვე — Tk-ის ნაგულისხმევი ფერები უცვლელია
    _OPT_DONE[0] = True
    win = r.tk.call("tk", "windowingsystem") == "win32"

    def sysc(name, hx):
        return name if (win and not dark) else hx

    face, window, text = "#F0F0F0", "#FFFFFF", "#000000"
    pal = {
        "*Background": bg(face) if dark else sysc("SystemButtonFace", face),
        "*Foreground": fg(text) if dark else sysc("SystemButtonText", text),
        "*activeBackground": bg(face) if dark else sysc("SystemButtonFace", face),
        "*activeForeground": fg(text) if dark else sysc("SystemButtonText", text),
        "*highlightBackground": bg(face) if dark else sysc("SystemButtonFace", face),
        "*disabledBackground": bg(face) if dark else sysc("SystemButtonFace", face),
        "*readonlyBackground": bg(face) if dark else sysc("SystemButtonFace", face),
        "*Entry.Background": bg(window) if dark else sysc("SystemWindow", window),
        "*Entry.Foreground": fg("#1E2A38") if dark else sysc("SystemWindowText", text),
        "*Text.Background": bg(window) if dark else sysc("SystemWindow", window),
        "*Text.Foreground": fg("#1E2A38") if dark else sysc("SystemWindowText", text),
        "*Listbox.Background": bg(window) if dark else sysc("SystemWindow", window),
        "*Listbox.Foreground": fg("#1E2A38") if dark else sysc("SystemWindowText", text),
        "*Spinbox.Background": bg(window) if dark else sysc("SystemWindow", window),
        "*insertBackground": fg("#1E2A38") if dark else sysc("SystemWindowText", text),
        "*selectBackground": bg("#C8DAF8") if dark else sysc("SystemHighlight", "#0078D7"),
        "*selectForeground": fg("#1E2A38") if dark else sysc("SystemHighlightText", "#FFFFFF"),
        "*TCombobox*Listbox.background": bg(window) if dark else sysc("SystemWindow", window),
        "*TCombobox*Listbox.foreground": fg("#1E2A38") if dark else sysc("SystemWindowText", text),
        "*TCombobox*Listbox.selectBackground": bg("#2E6BD9") if dark else sysc("SystemHighlight", "#0078D7"),
        "*TCombobox*Listbox.selectForeground": "#FFFFFF",
    }
    for k, v in pal.items():
        try:
            r.option_add(k, v, 60)
        except tk.TclError:
            pass


# ---------------------------------------------------------------- PIL სურათები
def _png(pic):
    buf = io.BytesIO()
    pic.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def photo(master, render):
    """render() → PIL სურათი (ფერებს bg()/fg()-ით იღებს დახატვის მომენტში). რეჟიმის შეცვლისას იმავე Tk
    სურათში თავიდან იხატება. v55: ImageTk (PIL → Tk პირდაპირ) — ადრე PNG-ად კოდირდებოდა და Tk-ში
    იშიფრებოდა: ყოველი ღილაკის/კუთხის სურათი რამდენჯერმე ნელი იყო."""
    pic = render()
    try:
        from PIL import ImageTk
        im = ImageTk.PhotoImage(pic, master=master)
    except Exception:
        im = tk.PhotoImage(master=master, data=_png(pic))
    im._th_render = render
    try:
        _live.add(im)
    except TypeError:
        pass
    return im


def _redraw_one(im):
    try:
        pic = im._th_render()
        if hasattr(im, "paste"):
            im.paste(pic)
        else:
            tmp = tk.PhotoImage(master=_root, data=_png(pic))
            im.blank()
            im.tk.call(str(im), "copy", str(tmp))
            del tmp
    except Exception:
        pass


_img_pending = []


def _redraw_images(now=None):
    """now — ხილულ ეკრანზე გამოყენებული სურათების სახელები: ისინი ახლავე; დანარჩენი — ფონურად (_chunk)."""
    del _img_pending[:]
    for im in list(_live):
        if now is None or str(im) in now:
            _redraw_one(im)
        else:
            _img_pending.append(im)


def _used_images(sub):
    """ქვეხის ვიჯეტებში ნაჩვენები სურათების სახელები (Label/Button image, Canvas-ის სურათები)."""
    names = set()
    for w in _walk(sub):
        try:
            if isinstance(w, tk.Canvas):
                for it in w.find_all():
                    if w.type(it) == "image":
                        n = _orig_itemcget(w, it, "image")
                        if n:
                            names.add(str(n))
            else:
                for k in ("image", "selectimage"):
                    try:
                        n = _orig_cget(w, k)
                    except tk.TclError:
                        continue
                    if n:
                        names.add(str(n))
        except tk.TclError:
            pass
    return names


# ---------------------------------------------------------------- გადართვა
_COLOR_OPTS = BG_KEYS | FG_KEYS
_FAST = {"Frame", "Label", "Canvas", "Toplevel", "Labelframe"}
_old = {"mode": "light", "rev": {}}
_pending = {}                     # ვიჯეტის სახელი → ვიჯეტი: ჯერ არ გადართულა (დამალული ეკრანები — ნაწილ-ნაწილ)
_job = [None]


def _walk(w):
    yield w
    for c in w.winfo_children():
        yield from _walk(c)


def _light_old(n):
    """ეკრანზე ნაჩვენები (ძველი რეჟიმის) ფერი → დღის ფერი."""
    if _old["mode"] == "dark":
        return _old["rev"].get(n, n)
    return n


def _collect(w):
    """ერთი ვიჯეტის დღის ფერები. სწრაფი გზა: ფრეიმს/წარწერას/Canvas-ს ფერები ჩვენვე გვაქვს დამახსოვრებული —
    Tk-ს აღარ ვეკითხებით (ათასობით ვიჯეტზე ეს გადართვის უმეტეს დროს იკავებდა)."""
    mem = w.__dict__.get("_th_l") or {}
    cls = w.winfo_class()
    opts = {}
    if cls in _FAST and "background" in mem:
        opts = {k: v for k, v in mem.items() if k in _COLOR_OPTS}
        if cls == "Label" and "foreground" not in opts:
            opts["foreground"] = "#000000"
    else:
        try:
            conf = tk.Misc.configure(w) if not hasattr(w, "_o") else tk.Canvas.configure(w)
        except Exception:
            conf = {}
        for k, v in (conf or {}).items():
            if k in _COLOR_OPTS and isinstance(v, tuple) and len(v) >= 5:
                if k in mem:
                    opts[k] = mem[k]
                    continue
                n = norm(str(v[4]) if v[4] is not None else "")
                if n:
                    opts[k] = _light_old(n)
    items = []
    if isinstance(w, tk.Canvas):
        try:
            imem = w.__dict__.get("_th_items") or {}
            for it in w.find_all():
                t = None
                io_ = {}
                for k in ("fill", "outline"):
                    lv = imem.get((str(it), k))
                    if lv is not None:
                        if lv:
                            io_[k] = lv
                        continue
                    if t is None:
                        t = w.type(it)
                    if t in ("image", "window", "bitmap") or (k == "outline" and t in ("text", "line")):
                        continue
                    try:
                        v = _orig_itemcget(w, it, k)
                    except tk.TclError:
                        continue
                    n = norm(v) if v else None
                    if n:
                        io_[k] = _light_old(n)
                if io_:
                    items.append((it, t or w.type(it), io_))
        except tk.TclError:
            pass
    tags = []
    if isinstance(w, tk.Text):
        try:
            tmem = w.__dict__.get("_th_tags") or {}
            for tg in w.tag_names():
                to = {}
                for k in ("background", "foreground", "selectbackground", "selectforeground"):
                    lv = tmem.get((str(tg), k))
                    if lv is not None:
                        if lv:
                            to[k] = lv
                        continue
                    try:
                        v = w.tag_cget(tg, k)
                    except tk.TclError:
                        continue
                    n = norm(str(v)) if v else None
                    if n:
                        to[k] = _light_old(n)
                if to:
                    tags.append((tg, to))
        except tk.TclError:
            pass
    return opts, items, tags


def _apply_one(w):
    try:
        if not w.winfo_exists():
            return
        opts, items, tags = _collect(w)
        if opts:
            # ჯერ ფონი — ტექსტი მის მიხედვით ითარგმნება. Misc._configure — app.py-ის configure-ის „პაჩის“
            # (Rounder.touch) გარეშე: ათასობით კუთხის თავიდან დახატვა აქ საჭირო არ არის
            o = {k: v for k, v in opts.items() if k in BG_KEYS}
            o.update({k: v for k, v in opts.items() if k in FG_KEYS})
            try:
                w._configure("configure", o, None)
            except tk.TclError:
                pass
        for it, t, io_ in items:
            try:
                w.__dict__["_th_item"] = t
                _orig_itemconfigure(w, it, **io_)
            except Exception:
                pass
            finally:
                w.__dict__["_th_item"] = None
        for tg, to in tags:
            try:
                w.tag_configure(tg, **to)
            except Exception:
                pass
        if isinstance(w, ttk.Combobox):
            try:
                pd = w.tk.call("ttk::combobox::PopdownWindow", w)
                w.tk.call(f"{pd}.f.l", "configure", "-background", bg("#FFFFFF"), "-foreground", fg("#1E2A38"),
                          "-selectbackground", bg("#2E6BD9"), "-selectforeground", "#FFFFFF")
            except tk.TclError:
                pass
    except tk.TclError:
        pass


def ensure(sub):
    """დამალული ეკრანი ჩნდება — მისი ჯერ გადაურთველი ვიჯეტები ახლავე (app._show-იდან, ხატვის შეჩერებისას)."""
    if not _pending:
        return
    pre = str(sub)
    for name in [n for n in _pending if n == pre or n.startswith(pre + ".")]:
        w = _pending.pop(name, None)
        if w is not None:
            _apply_one(w)


def _flush_all():
    while _pending:
        _, w = _pending.popitem()
        _apply_one(w)


def _chunk():
    """დამალული ეკრანები — ფონურად, პატარა ნაწილებად (პროგრამა ამ დროსაც პასუხობს)."""
    _job[0] = None
    t0 = time.perf_counter()
    while _img_pending and time.perf_counter() - t0 < 0.012:
        _redraw_one(_img_pending.pop())
    while _pending and time.perf_counter() - t0 < 0.012:
        name = next(iter(_pending))
        w = _pending.pop(name)
        _apply_one(w)
    if (_pending or _img_pending) and _root is not None:
        _job[0] = _root.after(15, _chunk)


def title_bar(win):
    """Windows-ის სათაურის ზოლი (თუ ფანჯარას აქვს) — მუქი/ღია, რეჟიმის მიხედვით."""
    try:
        import ctypes
        hwnd = int(win.wm_frame(), 16) or ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1 if MODE == "dark" else 0)
        for attr in (20, 19):                 # DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 10 20H1+ / ძველი 1809)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
        # სათაურის ზოლი მაშინვე გადაიხატოს (SWP_FRAMECHANGED | NOMOVE | NOSIZE | NOZORDER | NOACTIVATE)
        u = ctypes.windll.user32
        u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0020 | 0x0002 | 0x0001 | 0x0004 | 0x0010)
        # Windows ზოლს ზოგჯერ მხოლოდ გააქტიურებისას ხატავს თავიდან — WM_NCACTIVATE (ჯერ 0, მერე ნამდვილი მდგომარეობა)
        active = 1 if u.GetForegroundWindow() == hwnd else 0
        u.SendMessageW(hwnd, 0x0086, 1 - active, 0)
        u.SendMessageW(hwnd, 0x0086, active, 0)
    except Exception:
        pass


def on_change(fn):
    _listeners.append(fn)


def set_mode(root, mode, defer=()):
    """რეჟიმის გადართვა მუშაობისას — ქეისი არ იკარგება. ხილული ნაწილი (და ღია ფანჯრები) ახლავე, ერთიანად;
    defer — დამალული ეკრანები: ფონურად ნაწილ-ნაწილ, ან ეკრანის გამოჩენისას (ensure)."""
    global MODE
    mode = "dark" if mode == "dark" else "light"
    if mode == MODE:
        return
    if _job[0] is not None:
        try:
            root.after_cancel(_job[0])
        except Exception:
            pass
        _job[0] = None
    _flush_all()                              # წინა გადართვის დაუსრულებელი ნაწილი — ძველი წესით
    _old["mode"], _old["rev"] = MODE, dict(_rev)
    MODE = mode
    _memo_bg.clear(); _memo_fg.clear(); _rev.clear()
    for kind, style, kw in list(_style_log):
        try:
            if kind == "c":
                _orig_st_configure(ttk.Style(root), style, None, **{k: _st_val(k, v) for k, v in kw.items()})
            else:
                _orig_st_map(ttk.Style(root), style, None,
                             **{k: [tuple(x[:-1]) + (_st_val(k, x[-1]),) for x in v] for k, v in kw.items()})
        except Exception:
            pass
    _option_db()
    while _img_pending:                       # წინა გადართვის დაუსრულებელი სურათები
        _redraw_one(_img_pending.pop())
    later = tuple(str(d) for d in defer)
    for w in _walk(root):
        name = str(w)
        if later and any(name == p or name.startswith(p + ".") for p in later):
            _pending[name] = w
        else:
            _apply_one(w)
    if later:
        now = set()
        for c in root.winfo_children():
            if str(c) not in later:
                now |= _used_images(c)
        _redraw_images(now)
    else:
        _redraw_images()
    for fn in list(_listeners):
        try:
            fn()
        except Exception:
            pass
    title_bar(root)
    for c in root.winfo_children():
        if isinstance(c, tk.Toplevel):
            title_bar(c)
    if _pending or _img_pending:
        _job[0] = root.after(300, _chunk)
