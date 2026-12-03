# -*- coding: utf-8 -*-
"""მომრგვალებული ვიჯეტები, რომლებსაც პროგრამა მთლიანად თავად ხატავს.

რატომ: ადრე ღილაკები Tk-ს ჩვეულებრივი (Windows-ის სისტემური) ღილაკები იყო, კუთხეებზე კი ცალკე პატარა
სურათები ედო. Windows-ზე ეს ორი ცალ-ცალკე იხატება: მაუსის მიტანისას/დაჭერისას ღილაკი სხვა ფერს
(activebackground) იღებდა, კუთხეები კი ძველ ფერში რჩებოდა — ჩანდა ღია „სიმბოლოები“, ოთხკუთხა ჩარჩო,
ფასის ღილაკებზე „კანტი“; პროგრამის დახურვისას კუთხეები თეთრ კვადრატებად ჩანდა. აქ ღილაკი ერთი
სურათია (Canvas): მომრგვალებული ფორმა, ფერი და ტექსტი ერთად იხატება, ამიტომ კუთხე და ღილაკი
ვერასოდეს „გაიყოფა“.

RButton ჩვეულებრივი tk.Button-ის მსგავსად იმართება (configure/cget/text/bg/state/command…), ასევე
ცვლის Menubutton-ს (menu=…) და ფასის ასარჩევ ღილაკს (variable=…, value=…, selectcolor=…)."""
import base64
import io
from collections import OrderedDict
import math
import time
import tkinter as tk
import tkinter.font as tkfont

SS = 4                              # სუპერსემპლინგი — გლუვი (anti-aliased) კიდეები

# ---------------------------------------------------------------- ფერები


def to_hex(w, c):
    c = str(c)
    if c.startswith("#") and len(c) == 7:
        return c.upper()
    try:
        r, g, b = w.winfo_rgb(c)
        return "#%02X%02X%02X" % (r // 257, g // 257, b // 257)
    except Exception:
        return "#FFFFFF"


def mix(a, b, t):
    try:
        x = tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
        y = tuple(int(b[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02X%02X%02X" % tuple(round(x[i] + (y[i] - x[i]) * t) for i in range(3))
    except Exception:
        return a


def lum(c):
    try:
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        return (0.299 * r + 0.587 * g + 0.114 * b) / 255
    except Exception:
        return 1.0


def hover_color(base, level=1):
    """მაუსის მიტანა (1) / დაჭერა (2): ღია ფერი მუქდება, მუქი — ნათდება/მუქდება."""
    if lum(base) > 0.75:
        return mix(base, "#000000", 0.06 * level)
    return mix(base, "#FFFFFF", 0.16) if level == 1 else mix(base, "#000000", 0.12)


# ---------------------------------------------------------------- მომრგვალებული მართკუთხედი (სურათი)
_imgs = OrderedDict()

# გადახვევის დრო (app.ScrollArea წერს): გადახვევისას ღილაკების „hover“ არ ირთვება — შიგთავსი კურსორის ქვეშ
# მოძრაობს და ღილაკები ციმციმებდა (iPhone-ზე გადახვევისას ელემენტები არ რეაგირებს)
SCROLL_T = [0.0]


def scrolling(grace=0.18):
    return time.perf_counter() - SCROLL_T[0] < grace
_IMG_MAX = 500


def show_img(cv, item, im):
    """სურათის ჩვენება Canvas-ის ელემენტზე **მითითების შენახვით**.
    v43: ადრე სურათი მხოლოდ rrect-ის ქეშში (_IMG_MAX ცალი) ინახებოდა. ქეში რომ გადაივსებოდა, ძველი სურათი
    იშლებოდა — Python-ის PhotoImage-ის წაშლა Tk-შიც შლის სურათს, და ღილაკზე, რომელიც ჯერ კიდევ მას აჩვენებდა,
    ფონი/ჩარჩო ქრებოდა (რჩებოდა მხოლოდ წარწერა, თეთრ ზოლში თეთრწარწერიანი ღილაკი კი სულ ქრებოდა). მაუსის
    მიტანისას ახალი სურათი იხატებოდა და ღილაკი „თავისით“ ჩნდებოდა. ახლა ყოველი ელემენტი თავის სურათს თავად ინახავს."""
    refs = cv.__dict__.setdefault("_img_refs", {})
    refs[item] = im
    tk.Canvas.itemconfigure(cv, item, image=im if im is not None else "")


def rrect(master, w, h, r, fill, outside, border=None, bw=0, aa=True):
    """w×h სურათი: მომრგვალებული მართკუთხედი fill ფერით, გარეთ — outside (მშობლის ფონი).
    aa=False — მკვეთრი კიდე (გამჭვირვალე ფერის ფანჯრებისთვის: შერეული პიქსელი იქ ფერად „კანტად“ ჩანდა)."""
    w, h = max(1, int(w)), max(1, int(h))
    r = max(0, min(int(r), w // 2, h // 2))
    key = (w, h, r, fill, outside, border, bw, aa)
    im = _imgs.get(key)
    if im is not None:
        _imgs.move_to_end(key)
        return im
    import theme

    def render():
        # ფერები — დახატვის მომენტის რეჟიმით (theme: ღამის რეჟიმში სურათი თავის ადგილზე თავიდან იხატება)
        from PIL import Image, ImageDraw
        f_, o_, b_ = theme.bg(fill), theme.bg(outside), theme.bg(border) if border else None
        s = SS if aa else 1
        pic = Image.new("RGB", (w * s, h * s), o_)
        d = ImageDraw.Draw(pic)
        if bw and b_:
            d.rounded_rectangle([0, 0, w * s - 1, h * s - 1], radius=r * s, fill=b_)
            d.rounded_rectangle([bw * s, bw * s, (w - bw) * s - 1, (h - bw) * s - 1], radius=max(0, (r - bw) * s), fill=f_)
        else:
            d.rounded_rectangle([0, 0, w * s - 1, h * s - 1], radius=r * s, fill=f_)
        if s > 1:
            pic = pic.resize((w, h), Image.LANCZOS)
        return pic
    im = theme.photo(master, render)
    _imgs[key] = im
    while len(_imgs) > _IMG_MAX:
        _imgs.popitem(last=False)
    return im


_fonts = {}


def font_obj(w, spec):
    k = str(spec)
    f = _fonts.get(k)
    if f is None:
        try:
            f = tkfont.Font(root=w, font=spec)
        except tk.TclError:
            f = tkfont.nametofont("TkDefaultFont")
        _fonts[k] = f
    return f


# ---------------------------------------------------------------- ღილაკი
class RButton(tk.Canvas):
    """მომრგვალებული ღილაკი. ფერები: bg — ფონი, activebackground — დაჭერისას, selectcolor — არჩეული
    (variable == value). menu — დაჭერისას ქვემოთ იშლება მენიუ."""
    _ALIASES = {"background": "bg", "foreground": "fg"}
    _OPTS = ("text", "command", "bg", "fg", "activebackground", "activeforeground", "font", "padx", "pady",
             "width", "radius", "state", "menu", "variable", "value", "selectcolor", "selectforeground",
             "disabledforeground", "justify", "icon")
    _bound = set()

    def __init__(self, parent, text="", command=None, bg="#2E6BD9", fg="white", activebackground=None,
                 activeforeground=None, font=None, padx=12, pady=6, width=0, radius=None, cursor="hand2",
                 state="normal", menu=None, variable=None, value=None, selectcolor=None, selectforeground=None,
                 disabledforeground=None, justify="center", icon=None, **_ignored):
        self._o = dict(text=text, command=command, bg=bg, fg=fg, activebackground=activebackground,
                       activeforeground=activeforeground, font=font or "TkDefaultFont", padx=padx, pady=pady,
                       width=width, radius=radius, state=state, menu=menu, variable=None, value=value,
                       selectcolor=selectcolor, selectforeground=selectforeground,
                       disabledforeground=disabledforeground, justify=justify, icon=icon)
        self._cursor = cursor
        tk.Canvas.__init__(self, parent, highlightthickness=0, bd=0, takefocus=0,
                           bg=to_hex(parent, parent.cget("bg")), cursor=cursor)
        self._no_hover = True            # app-ის საერთო hover-ი ამას არ ეხება — თავად ვხატავთ
        self._no_round = True            # Rounder-ის კუთხეები არ სჭირდება
        self._hover = self._press = False
        self._trace = None
        self._last = None
        self._bg_item = tk.Canvas.create_image(self, 0, 0, anchor="nw")
        self._tx_item = tk.Canvas.create_text(self, 0, 0, anchor="center")
        self._ic_item = tk.Canvas.create_image(self, 0, 0, anchor="w")    # ხატულა ტექსტის მარცხნივ (icons.py)
        tag = "RButton"
        if not RButton._bound:                  # კლასის ტეგი — ერთხელ
            RButton._bound.add(tag)
            self.bind_class(tag, "<Enter>", RButton._ev_enter)
            self.bind_class(tag, "<Leave>", RButton._ev_leave)
            self.bind_class(tag, "<ButtonPress-1>", RButton._ev_press)
            self.bind_class(tag, "<ButtonRelease-1>", RButton._ev_release)
            self.bind_class(tag, "<Configure>", RButton._ev_conf)
        tags = list(self.bindtags())
        tags.insert(1, tag)
        self.bindtags(tuple(tags))
        if variable is not None:
            self._set_var(variable)
        self._resize()
        self._draw()

    # ---------------------------------------------------- tk.Button-ის მსგავსი ინტერფეისი
    def configure(self, cnf=None, **kw):
        if cnf is None and not kw:
            return tk.Canvas.configure(self)
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        elif isinstance(cnf, str):                       # configure("text") — მნიშვნელობის კითხვა
            return self.cget(cnf)
        mine, other = {}, {}
        for k, v in kw.items():
            k = self._ALIASES.get(k, k)
            (mine if k in self._OPTS else other)[k] = v
        if "cursor" in other:
            self._cursor = other["cursor"]
        if other:
            other.pop("relief", None); other.pop("bd", None); other.pop("borderwidth", None)
            other.pop("overrelief", None); other.pop("highlightthickness", None)
            if other:
                tk.Canvas.configure(self, **other)
        if "variable" in mine:
            self._set_var(mine.pop("variable"))
        self._o.update(mine)
        if mine.keys() & {"text", "font", "padx", "pady", "width", "icon"}:
            self._resize()
        if "state" in mine:
            tk.Canvas.configure(self, cursor="arrow" if mine["state"] == "disabled" else self._cursor)
        self._draw()

    config = configure

    def cget(self, key):
        key = self._ALIASES.get(key, key)
        if key in self._o:
            v = self._o[key]
            if key == "variable":
                return str(v) if v is not None else ""
            return "" if v is None else v
        if key in ("relief",):
            return "flat"
        if key in ("bd", "borderwidth", "highlightthickness"):
            return 0
        return tk.Canvas.cget(self, key)

    def __getitem__(self, key):
        return self.cget(key)

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    def keys(self):
        return list(self._OPTS) + list(tk.Canvas.keys(self))

    def invoke(self):
        if self._o["state"] == "disabled":
            return None
        var = self._o["variable"]
        if var is not None:
            var.set(self._o["value"])
        menu = self._o["menu"]
        if menu is not None:
            self._post(menu)
        cmd = self._o["command"]
        return cmd() if cmd else None

    def destroy(self):
        self._drop_trace()
        tk.Canvas.destroy(self)

    # ---------------------------------------------------- შიდა
    def _set_var(self, var):
        self._drop_trace()
        if isinstance(var, str):
            var = tk.StringVar(master=self, name=var)
        self._o["variable"] = var
        if var is not None:
            self._trace = (var, var.trace_add("write", lambda *a: self._draw()))

    def _drop_trace(self):
        if self._trace:
            var, tid = self._trace
            try:
                var.trace_remove("write", tid)
            except Exception:
                pass
            self._trace = None

    def _post(self, menu):
        if isinstance(menu, str):
            menu = self.nametowidget(menu)
        if hasattr(menu, "popup_under"):            # v46: პროგრამის სტილის მენიუ (app.PopMenu) — ღილაკის ქვეშ
            self._press = False
            self._draw()
            menu.popup_under(self)
            return
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 2
        try:
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass
        self._press = False
        self._hover = self._pointer_inside()
        self._draw()

    def _pointer_inside(self):
        try:
            px, py = self.winfo_pointerxy()
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            return x0 <= px < x0 + self.winfo_width() and y0 <= py < y0 + self.winfo_height()
        except tk.TclError:
            return False

    def _selected(self):
        var = self._o["variable"]
        if var is None:
            return False
        try:
            return str(var.get()) == str(self._o["value"])
        except tk.TclError:
            return False

    def _resize(self):
        o = self._o
        f = font_obj(self, o["font"])
        lines = str(o["text"]).split("\n")
        tw = max((f.measure(s) for s in lines), default=0)
        if o["width"]:
            tw = max(tw, int(o["width"]) * f.measure("0"))
        th = f.metrics("linespace") * max(1, len(lines))
        if o["icon"]:
            tw += self._icon_size() + self._gap()
        tk.Canvas.configure(self, width=tw + 2 * int(o["padx"]), height=th + 2 * int(o["pady"]))

    _GAP = 10

    def _gap(self):
        """ხატულასა და ტექსტს შორის დაშორება. v43: მხოლოდ-ხატულიან ღილაკზე (ტექსტის გარეშე, მაგ. უქმე დღეების
        კალენდარი) დაშორება აღარ ემატება — ადრე ღილაკი 10px-ით განიერი იყო და ხატულა მარცხნივ იყო მიწეული."""
        return self._GAP if str(self._o["text"]) else 0

    def _icon_size(self):
        return max(12, int(font_obj(self, self._o["font"]).metrics("linespace") * 0.95))

    def _colors(self):
        o = self._o
        base = to_hex(self, o["bg"])
        fg = to_hex(self, o["fg"])
        if self._selected() and o["selectcolor"]:
            base = to_hex(self, o["selectcolor"])
            if o["selectforeground"]:
                fg = to_hex(self, o["selectforeground"])
        outside = to_hex(self, self.master.cget("bg"))
        if o["state"] == "disabled":
            fill = mix(base, outside, 0.35)
            fg = to_hex(self, o["disabledforeground"]) if o["disabledforeground"] else mix(fg, fill, 0.35)
        elif self._press:
            act = o["activebackground"]
            act = to_hex(self, act) if act else None
            fill = act if act and act != base and not self._selected() else hover_color(base, 2)
            if o["activeforeground"]:
                fg = to_hex(self, o["activeforeground"])
        elif self._hover:
            fill = hover_color(base, 1)
        else:
            fill = base
        return fill, fg, outside

    def _draw(self):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
            if w <= 1 or h <= 1:
                w, h = self.winfo_reqwidth(), self.winfo_reqheight()
            o = self._o
            fill, fg, outside = self._colors()
            r = o["radius"] if o["radius"] is not None else max(4, min(12, h // 3))
            key = (w, h, r, fill, fg, outside, o["text"], str(o["font"]), o["justify"], o["icon"])
            if key == self._last:
                return
            self._last = key
            if tk.Canvas.cget(self, "bg").upper() != outside:
                tk.Canvas.configure(self, bg=outside)
            show_img(self, self._bg_item, rrect(self, w, h, r, fill, outside))
            if o["icon"]:
                import icons
                isz = self._icon_size()
                tw = max((font_obj(self, o["font"]).measure(s) for s in str(o["text"]).split("\n")), default=0)
                x0 = (w - (isz + self._gap() + tw)) / 2
                tk.Canvas.coords(self, self._ic_item, int(round(x0)), h // 2)
                show_img(self, self._ic_item, icons.icon(self, o["icon"], isz, fg, ctx=fill))
                tk.Canvas.coords(self, self._tx_item, x0 + isz + self._gap() + tw / 2, h / 2)
            else:
                tk.Canvas.itemconfigure(self, self._ic_item, image="")
                tk.Canvas.coords(self, self._tx_item, w / 2, h / 2)
            self.__dict__["_th_ctx"] = fill          # theme: წარწერის ფერი ღილაკის ფერის მიხედვით (არა Canvas-ის)
            tk.Canvas.itemconfigure(self, self._tx_item, text=o["text"], fill=fg, font=o["font"],
                                    justify=o["justify"])
        except tk.TclError:
            pass

    def refresh(self):
        """მშობლის ფონი შეიცვალა — თავიდან დახატვა."""
        self._last = None
        self._draw()

    # ---------------------------------------------------- მოვლენები (კლასის ტეგით — Tooltip-ის bind-ი ვერ გადაფარავს)
    @staticmethod
    def _w(e):
        w = e.widget
        return w if isinstance(w, RButton) else None

    @staticmethod
    def _ev_enter(e):
        w = RButton._w(e)
        if w and w._o["state"] != "disabled" and not scrolling():
            w._hover = True; w._draw()

    @staticmethod
    def _ev_leave(e):
        w = RButton._w(e)
        if w:
            w._hover = w._press = False; w._draw()

    @staticmethod
    def _ev_press(e):
        w = RButton._w(e)
        if w and w._o["state"] != "disabled":
            w._press = True; w._draw()

    @staticmethod
    def _ev_release(e):
        w = RButton._w(e)
        if not w:
            return
        was = w._press
        w._press = False
        inside = 0 <= e.x < w.winfo_width() and 0 <= e.y < w.winfo_height()
        w._hover = inside
        w._draw()
        if was and inside:
            w.invoke()

    @staticmethod
    def _ev_conf(e):
        w = RButton._w(e)
        if w:
            w._draw()


# ---------------------------------------------------------------- გადახვევის ზოლი
class RScrollbar(tk.Canvas):
    """ვიწრო ზოლი მომრგვალებული („აბის“ ფორმის) სახელურით. ttk.Scrollbar-ის ნაცვლად — იმას კვადრატული
    სახელური და ისრები ჰქონდა. ინტერფეისი იგივეა: set(lo, hi), command("moveto"/"scroll", …)."""
    def __init__(self, parent, command, bg, width=12, color="#C3CCD8", hover="#A3AFBF"):
        tk.Canvas.__init__(self, parent, width=width, highlightthickness=0, bd=0, bg=bg, takefocus=0)
        self._no_round = True
        self.command, self.bgc, self.color, self.hcolor = command, to_hex(parent, bg), color, hover
        self.lo, self.hi = 0.0, 1.0
        self._hover = False
        self._drag = None
        self._item = tk.Canvas.create_image(self, 0, 0, anchor="nw")
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))

    def set(self, lo, hi):
        lo, hi = float(lo), float(hi)
        if (lo, hi) != (self.lo, self.hi):
            self.lo, self.hi = lo, hi
            self._draw()

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _thumb(self):
        h = max(1, self.winfo_height())
        if self.hi - self.lo >= 0.999:
            return None
        y0 = self.lo * h
        y1 = max(y0 + 28, self.hi * h)
        if y1 > h:
            y0, y1 = h - (y1 - y0), h
        return int(y0), int(y1)

    def _draw(self):
        t = self._thumb()
        if t is None:
            tk.Canvas.itemconfigure(self, self._item, image="")
            return
        w = max(4, self.winfo_width() - 4)
        y0, y1 = t
        img = rrect(self, w, max(8, y1 - y0), w // 2, self.hcolor if self._hover or self._drag else self.color, self.bgc)
        tk.Canvas.coords(self, self._item, 2, y0)
        show_img(self, self._item, img)

    def _press(self, e):
        t = self._thumb()
        if t is None:
            return
        if t[0] <= e.y <= t[1]:
            self._drag = e.y - t[0]
        else:
            self.command("scroll", -1 if e.y < t[0] else 1, "pages")

    def _motion(self, e):
        if self._drag is None:
            return
        h = max(1, self.winfo_height())
        self.command("moveto", max(0.0, (e.y - self._drag) / h))


# ---------------------------------------------------------------- მიმდინარეობის ზოლი
class RProgress(tk.Canvas):
    """მომრგვალებული „განუსაზღვრელი“ მიმდინარეობის ზოლი (ttk.Progressbar-ის ნაცვლად — ის კვადრატული იყო).
    ინტერფეისი: start(ms), stop()."""
    def __init__(self, parent, bg, track="#E3E8F0", color="#2E6BD9", height=8):
        tk.Canvas.__init__(self, parent, height=height, highlightthickness=0, bd=0, bg=bg, takefocus=0)
        self._no_round = True
        self.bgc, self.track, self.color = to_hex(parent, bg), track, color
        self._pos, self._after = 0.0, None
        self._t = tk.Canvas.create_image(self, 0, 0, anchor="nw")
        self._c = tk.Canvas.create_image(self, 0, 0, anchor="nw")
        self.bind("<Configure>", lambda e: self._draw())

    def _draw(self):
        w, h = max(10, self.winfo_width()), max(2, self.winfo_height())
        show_img(self, self._t, rrect(self, w, h, h // 2, self.track, self.bgc))
        if getattr(self, "_frac", None) is not None:          # განსაზღვრული რეჟიმი (set_fraction)
            fw = int(round(w * max(0.0, min(1.0, self._frac))))
            if fw < h:
                tk.Canvas.itemconfigure(self, self._c, image="")
                return
            tk.Canvas.coords(self, self._c, 0, 0)
            show_img(self, self._c, rrect(self, fw, h, h // 2, self.color, self.track))
            return
        cw = max(h * 3, w // 4)
        x = int(-cw + (w + cw) * self._pos)
        x0, x1 = max(0, x), min(w, x + cw)
        if x1 - x0 < h:
            tk.Canvas.itemconfigure(self, self._c, image="")
            return
        tk.Canvas.coords(self, self._c, x0, 0)
        show_img(self, self._c, rrect(self, x1 - x0, h, h // 2, self.color, self.track))

    def set_fraction(self, f, done=None, secs=None):
        """განსაზღვრული პროგრესი (0..1) — ზოლი ახალ მნიშვნელობამდე რბილად იზრდება (გ15: დოკუმენტის OCR).
        secs — ნელი „ცოცვა“ (გვერდის კითხვისას ზოლი secs წამში თანდათან მიიწევს, რომ არ გაჩერდეს)."""
        self.stop()
        if getattr(self, "_frac", None) is None:
            self._frac = 0.0
        self._goal, self._goal_done = max(self._frac, float(f)), done
        f0, t0 = self._frac, time.perf_counter()

        def tick():
            if secs:
                k = 1 - math.exp(-3 * (time.perf_counter() - t0) / secs)
                self._frac = f0 + (self._goal - f0) * k
                if self._goal - self._frac < 0.002:
                    self._frac = self._goal
            else:
                d = self._goal - self._frac
                self._frac = self._goal if abs(d) < 0.004 else self._frac + d * 0.18
            try:
                self._draw()
            except tk.TclError:
                return
            if self._frac < self._goal:
                self._after = self.after(16, tick)
            else:
                self._after = None
                cb, self._goal_done = self._goal_done, None
                if cb:
                    cb()
        tick()

    def start(self, ms=12):
        self.stop()

        def tick():
            self._pos = (self._pos + 0.012) % 1.0
            self._draw()
            self._after = self.after(ms, tick)
        tick()

    def stop(self):
        if self._after:
            try:
                self.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None


# ---------------------------------------------------------------- მომრგვალებული ამომხტარი ფანჯარა (მინიშნება)
KEY = "#FE01FD"          # გამჭვირვალე ფერი (Windows: -transparentcolor)


def rounded_popup(top, can_transparent):
    """Toplevel-ის ფონი გამჭვირვალე ხდება (თუ შესაძლებელია) — შიგთავსი მომრგვალებული სურათით იხატება."""
    if not can_transparent:
        return False
    try:
        top.configure(bg=KEY)
        top.attributes("-transparentcolor", KEY)
        return True
    except tk.TclError:
        return False
