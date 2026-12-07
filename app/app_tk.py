# -*- coding: utf-8 -*-
"""გენერაცია — მთავარი ფანჯარა (ადრე „ბრძანების გენერატორი“)."""
import os
import queue
import base64
import collections
import io
import math
import re
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import tkinter.font as tkfont

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

import userdata as ud  # noqa: E402
# პროგრამის საკუთარი ID ამოცანების ზოლისთვის — Tk-ის ფანჯრის შექმნამდე. ადრე არ იყო და ზოლში Python-ის
# ხატულა ჩანდა (Windows პროგრამას pythonw.exe-სთან აჯგუფებდა)
ud.set_app_id()
if __name__ == "__main__":
    # ავტომატური განახლება (updater.py): ჩამოტვირთული ახალი ვერსია, რომელიც დახურვისას ვერ დაყენდა
    # (მაგ. სხვა ასლი იყო ღია) — ახლა ვაყენებთ და ახალით ვიწყებთ
    try:
        import updater
        if updater.apply_staged():
            updater.relaunch()
            sys.exit(0)
        updater.install_crash_guard()      # ახალი ვერსია გაშვებისას ჩავარდა → ძველი ბრუნდება
    except Exception:
        pass
    # საჭირო ბიბლიოთეკები აკლია → თავად ინსტალირდება (ადრე 1_install.bat-ზე ცალკე დაჭერა იყო საჭირო)
    try:
        import installer
        installer.ensure()
    except Exception:
        pass

import engine  # noqa: E402
import theme  # noqa: E402  — დღის/ღამის რეჟიმი: Tk-ის ფენას ყველა სხვა „პაჩამდე“ ცვლის
import icons  # noqa: E402
import ui  # noqa: E402
from ui import RButton, RScrollbar, RProgress  # noqa: E402
import workdays  # noqa: E402
import render  # noqa: E402
import userdata as ud  # noqa: E402
import georgian  # noqa: E402
from georgian import parse_date, date_dmy, fix_symbols  # noqa: E402

VERSION = "60"

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    BaseTk = TkinterDnD.Tk
except Exception:            # drag&drop არასავალდებულოა
    TkinterDnD = None
    BaseTk = tk.Tk

# ---------------------------------------------------------------- ფერები
NAVY, BLUE, BLUE_D = "#1F3A5F", "#2E6BD9", "#2457B5"
BG, CARD, BORDER = "#EEF2F7", "#FFFFFF", "#D5DCE6"
TEXT, MUTED = "#1E2A38", "#6B7785"
GREEN, GREEN_D = "#2E9E5B", "#24804A"
NAV_BAND = "#2A4870"
# საფასურის ღილაკები: ჩარჩოს ნაცვლად ოდნავ მუქი ფონი (Windows Radiobutton-ის ჩარჩოს სწორ მხარეებს არ ხატავს)
FEE_BG = "#E9EEF5"
FEE_SEL = "#A9C7FF"         # არჩეული საფასური


# ---------------------------------------------------------------- ✔ ✕ ✖ ⚠ ✎ ⏳ • ○ → ხატულები
# ადრე ეს სიმბოლოები ტექსტად იწერებოდა და Windows-ის შრიფტით იხატებოდა — ძველმოდურად, სხვადასხვა ზომით.
# ახლა ყოველი tk.Label, რომლის ტექსტიც ასეთი სიმბოლოთი იწყება, მის ნაცვლად icons.py-ის ხატულას აჩვენებს
# (ტექსტის ფერით და შრიფტის სიმაღლით). კოდში ტექსტი ისევ „✔ 3 წყარო“ რჩება — cget("text") ორიგინალს
# აბრუნებს, ამიტომ არსებული შემოწმებები (მაგ. == "✎ ხელით") არ იცვლება.
_GLYPH_RE = re.compile(r"^\s*([%s])\ufe0f?\s*" % "".join(icons.GLYPHS))
_lbl_init, _lbl_cfg, _lbl_cget = tk.Label.__init__, tk.Label.configure, tk.Label.cget
_line_px = {}


def _glyph_image(w, kw):
    try:
        font = kw.get("font") or _lbl_cget(w, "font")
        key = str(font)
        if key not in _line_px:
            _line_px[key] = tkfont.Font(root=w, font=font).metrics("linespace")
        size = max(11, int(_line_px[key] * 0.78))
        col = kw.get("fg") or kw.get("foreground") or _lbl_cget(w, "fg")
        col = "#%02X%02X%02X" % tuple(v // 257 for v in w.winfo_rgb(col))
        bgc = kw.get("bg") or kw.get("background") or _lbl_cget(w, "bg")
        try:
            bgc = "#%02X%02X%02X" % tuple(v // 257 for v in w.winfo_rgb(bgc))
        except Exception:
            bgc = None
        return icons.icon(w, w._gname, size, col, stroke=2.4, ctx=bgc)
    except Exception:
        return ""


def _glyph_kw(w, kw):
    if "image" in kw:                         # საკუთარი სურათი (ფილის ხატულა და სხვ.) — არ ვეხებით
        w._gname = None
        return kw
    if "text" in kw:
        t = "" if kw["text"] is None else str(kw["text"])
        m = _GLYPH_RE.match(t)
        if m:
            if not getattr(w, "_gname", None):
                wd = kw.get("width", _lbl_cget(w, "width"))
                w._gwidth = wd                   # სურათიან Label-ში width პიქსელებშია — ვიმახსოვრებთ
                kw["width"] = 0
            w._gname, w._gtext = icons.GLYPHS[m.group(1)], t
            rest = t[m.end():]
            kw["text"] = (" " + rest) if rest else ""
            kw["compound"] = "left"
            kw["image"] = _glyph_image(w, kw)
        elif getattr(w, "_gname", None):
            w._gname = None
            kw["image"], kw["compound"] = "", "none"
            kw.setdefault("width", getattr(w, "_gwidth", 0))
    elif getattr(w, "_gname", None) and kw.keys() & {"fg", "foreground", "font"}:
        kw["image"] = _glyph_image(w, kw)     # ფერი შეიცვალა (მაგ. hover) — ხატულაც
    return kw


def _lbl_init_p(self, master=None, cnf={}, **kw):
    kw = {**(cnf or {}), **kw}
    text = kw.pop("text", None)
    _lbl_init(self, master, **kw)
    if text is not None:
        _lbl_cfg_p(self, text=text)


def _lbl_cfg_p(self, cnf=None, **kw):
    if isinstance(cnf, str):
        return _lbl_cget_p(self, cnf) if cnf == "text" else _lbl_cfg(self, cnf)
    if isinstance(cnf, dict):
        kw = {**cnf, **kw}
    if not kw:
        return _lbl_cfg(self)
    # v43: tk.Misc.configure — გაშვების მომენტის (Rounder-ის _configure_hook-იანი) ვერსია. ადრე აქ პირდაპირ ძველი
    # configure იძახებოდა და Label-ის ფერის ცვლილებას მომრგვალებული კუთხეები ვერ „იგებდა“ — კუთხეები მხოლოდ
    # 0.25 წამიანი შემოწმებით (გადახვევისას — უფრო გვიან) ახლდებოდა: სტატუსის ნიშნის გაქრობისას (ახალი ქეისი)
    # მის კუთხეებში ძველი ფერის რკალები („სიმბოლოები“) რჩებოდა, ახლად გაფერადებულ წარწერას კი ჯერ წვეტიანი კუთხეები ჰქონდა.
    return tk.Misc.configure(self, **_glyph_kw(self, kw))


def _lbl_cget_p(self, key):
    if key == "text" and getattr(self, "_gname", None):
        return self._gtext
    return _lbl_cget(self, key)


tk.Label.__init__ = _lbl_init_p
tk.Label.configure = tk.Label.config = _lbl_cfg_p
tk.Label.cget = tk.Label.__getitem__ = _lbl_cget_p
_lbl_setitem = tk.Label.__setitem__
tk.Label.__setitem__ = lambda self, k, v: _lbl_cfg_p(self, **{k: v})


def _rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    """ფერების შერევა: a → b, t წილით (0..1)."""
    try:
        x, y = _rgb(a), _rgb(b)
        return "#%02X%02X%02X" % tuple(round(x[i] + (y[i] - x[i]) * t) for i in range(3))
    except Exception:
        return a


def _lum(c):
    try:
        r, g, b = _rgb(c)
        return (0.299 * r + 0.587 * g + 0.114 * b) / 255
    except Exception:
        return 1.0
ST = {  # სტატუსი: (ველის ფონი, ჩიპის ფონი, ჩიპის ტექსტი)
    "ok": ("#F1FAF4", "#DDF3E5", "#1E7A45"),
    "single": ("#FFFBEA", "#FFF0BF", "#7A5D00"),
    "conflict": ("#FFF3E8", "#FFDDBF", "#A34A00"),
    "missing": ("#FFF1F1", "#FDD8D8", "#B42318"),
    "manual": ("#FFFFFF", "#E4E9FF", "#3A4DB0"),
    "empty": ("#FFFFFF", CARD, MUTED),
}
KIND_COLOR = {"pending": "#A7B1BF", "contract": "#2E6BD9", "cover": "#7A4FD6", "letter": "#9B59B6", "extract": "#0E9F8E",
              "poa": "#D9822B", "order": "#C2417A", "other": "#8A94A3"}

SHORT_KIND = {"pending": "⏳ ამოცნობა…", "contract": "ხელშეკრულება", "cover": "თავფურცელი", "letter": "წერილი", "extract": "ამონაწერი",
              "poa": "მინდობილობა", "order": "ბრძანება", "other": "სხვა"}

# v36: ჩასაგდები ველის წარწერა — სამივე ეკრანზე ერთნაირი (შრიფტი, ფორმა), ფრჩხილებში — რა ფაილები სჭირდება
def drop_text(docs):
    return f"ჩააგდე ფაილები აქ\n({docs})"


# v36: ველები ერთი სიგანისაა (სიმეტრია) — მისამართის გარდა, რომელიც მთელ სიგანეზეა
FIELD_W = 22
GROUPS = {
    "contract": ("ხელშეკრულება და ოქმი", "#2E6BD9", [
        ("contract_date", "ხელშეკრულების თარიღი", FIELD_W),
        ("contract_num", "ხელშეკრულების ნომერი  (ე-…)", FIELD_W),
        ("protocol_date", "ოქმის თარიღი", FIELD_W),
        ("protocol_num", "ოქმის ნომერი  (E-…)", FIELD_W)]),
    "property": ("ქონება", "#0E9F8E", [
        ("address", "მისამართი", FIELD_W),
        ("area", "ფართობი, კვ.მ.", FIELD_W),
        ("old_code", "თავდაპირველი საკადასტრო კოდი", FIELD_W),
        ("new_code", "ამჟამინდელი საკადასტრო კოდი", FIELD_W)]),
    "app": ("განცხადება და წერილი", "#7A4FD6", [
        ("cover_date", "განცხადების თარიღი", FIELD_W),
        ("qn", "განცხადების ნომერი  (QN… ან …-61)", FIELD_W),
        ("letter_date", "ურბანული სააგენტოს წერილის თარიღი", FIELD_W),
        ("letter_num", "წერილის ნომერი", FIELD_W)]),
    "registry": ("საჯარო რეესტრი", "#3C6E8F", [
        ("oblig_num", "განცხადების სარეგისტრაციო ნომერი  (88… / 89…)", FIELD_W)]),
}
ALL_FIELDS = [(k, lbl) for g in GROUPS.values() for k, lbl, _ in g[2]]
DATE_KEYS = {"contract_date", "protocol_date", "cover_date", "letter_date"}


def expand_paths(paths):
    """ჩაგდებული/არჩეული ელემენტები → მხარდაჭერილი ფაილები. საქაღალდის ჩაგდებისას მისი
    PDF/DjVu ფაილებიც ემატება (ქვესაქაღალდეების ჩათვლით)."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in sorted(names):
                    if n.lower().endswith(engine.SUPPORTED) and not n.startswith("~$"):
                        out.append(os.path.join(root, n))
        elif p.lower().endswith(engine.SUPPORTED):
            out.append(p)
    return out


def path_key(p):
    """ერთი და იგივე ფაილი სხვადასხვა ჩაწერით (C:/… და c:\…) — ორჯერ არ დაემატება."""
    return os.path.normcase(os.path.abspath(p))


class Worker:
    """ერთადერთი ფონური ნაკადი: დოკუმენტები მუშავდება რიგრიგობით, არასოდეს ერთდროულად.
    (ორი ერთდროული დამუშავება OCR-ს აზიანებდა და ფანჯარა „უხმოდ“ ითიშებოდა.)"""
    def __init__(self):
        import itertools
        self.q = queue.PriorityQueue()
        self._n = itertools.count()
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, fn, priority=1):
        """priority 0 — სწრაფი სამუშაო (ფაილის ტიპის ამოცნობა) რიგში წინ გადის."""
        self.q.put((priority, next(self._n), fn))

    running = False
    idle_since = 0.0

    def idle_for(self):
        """რამდენი წამია, რაც ნაკადი არაფერს აკეთებს (0 — მუშაობს ან რიგში რამე დგას)."""
        if self.running or not self.q.empty():
            return 0.0
        return time.perf_counter() - self.idle_since

    def _loop(self):
        while True:
            _, _, fn = self.q.get()
            self.running = True
            try:
                fn()
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self.running = False
                self.idle_since = time.perf_counter()


def log_error(text):
    try:
        import datetime as _dt
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        with open(os.path.join(ud.DATA_DIR, "errors.log"), "a", encoding="utf-8") as f:
            f.write(f"\n===== {_dt.datetime.now():%Y-%m-%d %H:%M:%S}  v{VERSION}\n{text}\n")
    except Exception:
        pass


class DocsFooter(tk.Frame):
    """დოკუმენტების სიის ქვედა ნაწილი (v39), სამივე ეკრანზე ერთნაირი:
      • საერთო მიმდინარეობა — ერთი თხელი ზოლი ყველა ჩაგდებულ დოკუმენტზე („კითხულობს · გვერდი 3 / 12“).
        ადრე ზოლი კონკრეტული ფაილის (მაგ. ხელშეკრულების) სტრიქონის ქვეშ ჩნდებოდა — ისე ჩანდა, თითქოს მხოლოდ
        ის მუშავდებოდა. ზოლი და წარწერა რბილად ჩნდება და ქრება;
      • „ყველას გახსნა“ — გამჭვირვალე ღილაკი, ჩნდება დოკუმენტების ჩაგდებისას, ხსნის ყველა ფაილს.
    ორივეს ადგილი ყოველთვის დაჯავშნულია — გამოჩენა სიას და ღილაკებს არ ძრავს."""
    POLL_MS = 400

    def __init__(self, parent, app, paths_fn, color=BLUE):
        super().__init__(parent, bg=CARD)
        self.app, self.paths_fn, self.color = app, paths_fn, color
        f = app.f
        self.zone = tk.Frame(self, bg=CARD, height=26); self.zone.pack(fill="x", pady=(4, 0))
        self.zone.pack_propagate(False)
        top = tk.Frame(self.zone, bg=CARD); top.pack(fill="x")
        self.cap = tk.Label(top, text="", bg=CARD, fg=CARD, font=f["tiny"], anchor="w")
        self.cap.pack(side="left")
        self.pct = tk.Label(top, text="", bg=CARD, fg=CARD, font=f["tiny"], anchor="e")
        self.pct.pack(side="right")
        self.bar = None
        self.btn = app._btn(self, "ყველას გახსნა", self.open_all, bg=CARD, active="#E4ECFB", fg=CARD,
                            font=f["small"], padx=10, pady=5, icon="files", state="disabled")
        self.btn.pack(fill="x", pady=(2, 0))
        Tooltip(self.btn).text = "ყველა ჩაგდებული დოკუმენტის გახსნა"
        self._shown = False
        self._active = False
        self._stamp = None
        app._footers.append(self)
        self.after(self.POLL_MS, self._poll)

    # ---------------------------------------------- „ყველას გახსნა“
    def _poll(self):
        try:
            if not self.winfo_exists():
                return
            n = len([p for p in self.paths_fn() if p])
            if n and not self._shown:
                self._shown = True
                self.btn.configure(state="normal", text=f"ყველას გახსნა  ·  {n}")
                animate(self.btn, {"fg": self.color}, 420)
            elif not n and self._shown:
                self._shown = False
                self.btn.configure(state="disabled")
                animate(self.btn, {"fg": CARD}, 300)
            elif n:
                self.btn.configure(text=f"ყველას გახსნა  ·  {n}")
        except tk.TclError:
            return
        except Exception:
            log_error(traceback.format_exc())
        self.after(self.POLL_MS, self._poll)

    def open_all(self):
        paths = [p for p in self.paths_fn() if p and os.path.exists(p)]
        for i, p in enumerate(paths):                    # ცოტა შუალედით — Windows-ს ფანჯრები რიგრიგობით გაეხსნას
            self.after(i * 180, lambda p=p: open_file(p))

    # ---------------------------------------------- საერთო მიმდინარეობა
    def keys(self):
        return {path_key(p) for p in self.paths_fn() if p}

    def progress(self, done, total, starting, fresh, page_sec):
        total = max(1, total)
        if not self._active:
            self._active = True
            if self.bar is not None:
                try:
                    self.bar.destroy()
                except tk.TclError:
                    pass
            self.bar = RProgress(self.zone, bg=CARD, track=CARD, color=self.color, height=4)
            self.bar.pack(fill="x", side="bottom", pady=(0, 3))
            self.bar.set_fraction(0.0)
            self._fade_track(_mix(self.color, "#FFFFFF", 0.82))
            animate(self.cap, {"fg": MUTED}, 360)
            animate(self.pct, {"fg": MUTED}, 360)
        self.cap.configure(text=f"დოკუმენტები იკითხება  ·  გვერდი {min(done + (1 if starting else 0), total)} / {total}")
        if fresh:
            if starting:
                self.bar.set_fraction(min(1.0, (done + 0.92) / total), secs=page_sec * 1.6)
            else:
                self.bar.set_fraction(min(1.0, done / total))
        self.pct.configure(text=f"{int(round(100 * min(1.0, getattr(self.bar, '_goal', done / total))))}%")

    def finish(self):
        if not self._active or self.bar is None:
            return
        self._active = False
        self._stamp = None
        bar = self.bar
        self.cap.configure(text="დოკუმენტები წაკითხულია")
        self.pct.configure(text="100%")

        def gone():
            animate(self.cap, {"fg": CARD}, 420, 250)
            animate(self.pct, {"fg": CARD}, 420, 250)
            self._fade_track(CARD, bar=bar, then=lambda: bar.destroy() if bar is not self.bar or not self._active else None)
        bar.set_fraction(1.0, done=lambda: self.after(350, gone))

    def _fade_track(self, to, bar=None, then=None, steps=8, ms=40):
        """ზოლის რბილი გამოჩენა/გაქრობა: ფონი (track) და შევსება ეტაპობრივად CARD ფერისკენ/ფერიდან."""
        bar = bar or self.bar
        if bar is None:
            return
        a0, c0 = bar.track, bar.color
        c1 = self.color if to != CARD else CARD

        def step(i=1):
            try:
                if not bar.winfo_exists():
                    return
                t = i / steps
                bar.track = _mix(a0, to, t)
                bar.color = _mix(c0, c1, t)
                bar._draw()
            except tk.TclError:
                return
            if i < steps:
                bar.after(ms, lambda: step(i + 1))
            elif then:
                then()
        step()


class History:
    """ველის ცვლილებების ისტორია: Ctrl+Z — უკან, Ctrl+Y — წინ. სწრაფად აკრეფილი ასოები ერთ ნაბიჯად ერთიანდება."""
    def __init__(self, var):
        self.var, self.applying = var, False
        self.reset()
        var.trace_add("write", self._on_write)

    def reset(self):
        self.states, self.i, self.t = [self.var.get()], 0, 0.0

    def _on_write(self, *_):
        import time
        if self.applying:
            return
        val = self.var.get()
        if val == self.states[self.i]:
            return
        now = time.monotonic()
        del self.states[self.i + 1:]
        if now - self.t < 0.8 and self.i > 0 and abs(len(val) - len(self.states[self.i])) <= 1:
            self.states[self.i] = val          # იგივე „სიტყვის“ აკრეფა
        else:
            self.states.append(val); self.i += 1
        self.t = now

    def _apply(self):
        self.applying = True
        try:
            self.var.set(self.states[self.i])
        finally:
            self.applying = False
        self.t = 0.0

    def undo(self):
        if self.i > 0:
            self.i -= 1; self._apply()

    def redo(self):
        if self.i < len(self.states) - 1:
            self.i += 1; self._apply()


# გადახვევა მიმდინარეობს? — მაუსის „hover“ ეფექტები, მინიშნებები და Rounder-ის პერიოდული შემოწმება ამ დროს
# ჩერდება (iPhone-ის მსგავსად: შიგთავსი თითის ქვეშ მოძრაობს და ღილაკები არ უნდა „ციმციმებდეს“)
_SCROLL_T = ui.SCROLL_T
scrolling = ui.scrolling


class ScrollArea(tk.Frame):
    """გადახვევადი არე Canvas-ის გარეშე: შიდა ჩარჩო place()-ით ერთიანად გადაადგილდება (Canvas-ში ჩასმული ფანჯარა
    Windows-ზე „იწელებოდა“). ინტერფეისი Canvas-ის მსგავსია: yview(), yview_scroll(), yview_moveto().

    v41 — iPhone-ის მსგავსი ფიზიკა (ადრე: მარტივი ექსპონენციალური „მიწევა“ — მოძრაობა მკვეთრად იწყებოდა,
    თაჩპადს ინერცია არ ჰქონდა, რეზინა წრფივი იყო, კადრები ეკრანის განახლებას არ ემთხვეოდა):
      • რგოლი — ზამბარა (critically damped): მოძრაობა რბილად იწყება და რბილად ჩერდება; სწრაფად ტრიალისას აჩქარდება;
      • თაჩპადი — თითს უშუალოდ მიჰყვება; აშვებისას ინერციით აგრძელებს და თანდათან ნელდება (iOS-ის შენელება);
      • კიდეზე — iOS-ის რეზინის ფორმულა (რაც უფრო გაწელილია, მით უფრო ჯიუტია), ინერციით მისვლისას — რბილი
        „ასხლეტა“, აშვებისას ზამბარით ბრუნდება;
      • ყოველი კადრი ბოლომდე იხატება (paint_sync) და ეკრანზე ერთხელ, ეკრანის განახლებასთან ერთად გამოდის
        (DwmFlush) — ტემპი თანაბარია, კადრები არ „ხტება“ და არ იხლიჩება;
      • გადახვევისას „hover“ ეფექტები/მინიშნებები ჩერდება (იხ. scrolling())."""
    UNIT = 1
    ARROW = 40
    W_WHEEL = 17.0           # რგოლის ზამბარის სიხისტე (რად/წმ): ~0.3 წმ რბილი სვლა
    W_BACK = 15.0            # კიდიდან დაბრუნების ზამბარა
    TAU_FLING = 0.45         # ინერციის შენელება (წმ) — iOS-ის „normal“ შენელების მსგავსი
    RUBBER_C = 0.55          # iOS-ის რეზინის კოეფიციენტი
    HOLD = 0.06              # თაჩპადი: ამდენი წამი მოვლენის გარეშე = თითი აშვებულია
    WHEEL_HOLD = 0.12        # რგოლი კიდეზე: ამდენ ხანში იწყება დაბრუნება
    MAX_STEP = 40.0          # ეკრანის მაქსიმალური გადაადგილება ერთ კადრში (px) — ~2400 px/წმ

    def __init__(self, parent, bg):
        super().__init__(parent, bg=bg)
        self.view = tk.Frame(self, bg=bg)
        self.sb = RScrollbar(self, command=self._sb_command, bg=bg)
        self.view.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y", padx=(4, 0))
        self.inner = tk.Frame(self.view, bg=bg)
        self.inner.place(x=0, y=0, relwidth=1)
        self.p = 0.0              # ხილული პოზიცია (px); კიდის მიღმა = რეზინა
        self.v = 0.0              # სიჩქარე (px/წმ)
        self.mode = None          # None | "wheel" | "finger" | "fling" | "back"
        self.goal = 0.0           # რგოლის სამიზნე
        self.raw = 0.0            # თითის „ნამდვილი“ პოზიცია (რეზინამდე)
        self._samples = []        # (დრო, raw) — თითის სიჩქარის დასათვლელად
        self._wheel_t = 0.0
        self._wheel_streak = 0
        self._y = 0
        self._disp = 0.0          # ეკრანზე ნაჩვენები პოზიცია (p-ს მისდევს, კადრში ≤ MAX_STEP)
        self._anim = None
        self._t = 0.0
        self._last_in = 0.0
        self._stats = None
        self.view.bind("<Configure>", lambda e: self._apply())
        self.inner.bind("<Configure>", lambda e: self._apply())

    # ---------------------------------------------------- თავსებადობა (ძველი სახელები)
    @property
    def off(self):
        _, _, mx = self._limits()
        return min(max(0.0, self.p), float(mx))

    @off.setter
    def off(self, v):
        self.p = float(v)
        self.v = 0.0

    @property
    def target(self):
        return self.goal if self.mode == "wheel" else self.off

    @target.setter
    def target(self, v):
        self.scroll_to(v)

    @property
    def over(self):
        _, _, mx = self._limits()
        return self.p - min(max(0.0, self.p), float(mx))

    @over.setter
    def over(self, v):
        pass

    def _tick(self):
        self._run()

    # ---------------------------------------------------- ზომები / რეზინა
    def _limits(self):
        total = max(1, self.inner.winfo_reqheight())
        vh = max(1, self.view.winfo_height())
        return total, vh, max(0, total - vh)

    def _dim(self):
        return float(max(120, min(260, self.view.winfo_height() // 3)))

    def _rubber(self, x):
        """iOS: f(x) = (1 − 1/(x·c/D + 1))·D — გაწელვა თითის გადაადგილებაზე ნაკლებია და D-ს უახლოვდება."""
        D, c = self._dim(), self.RUBBER_C
        s = 1 if x >= 0 else -1
        x = abs(x)
        return s * (1 - 1 / (x * c / D + 1)) * D

    def _unrubber(self, y):
        D, c = self._dim(), self.RUBBER_C
        s = 1 if y >= 0 else -1
        y = min(abs(y), D * 0.999)
        return s * (1 / (1 - y / D) - 1) * D / c

    def _vis_from_raw(self, raw, mx):
        if raw < 0:
            return self._rubber(raw)
        if raw > mx:
            return mx + self._rubber(raw - mx)
        return raw

    def _raw_from_vis(self, p, mx):
        if p < 0:
            return self._unrubber(p)
        if p > mx:
            return mx + self._unrubber(p - mx)
        return p

    # ---------------------------------------------------- შეყვანა
    def scroll_by(self, px, smooth=True):
        now = time.perf_counter()
        _SCROLL_T[0] = now
        total, vh, mx = self._limits()
        if smooth:                                        # რგოლი
            if self.mode != "wheel":
                self.goal = min(max(0.0, self.p), float(mx)) if self.mode in (None, "back") else self.p
                self._wheel_streak = 0
            # v43: სწრაფ ტრიალზე აჩქარება აღარ არის (ადრე ×2.4-მდე — გადახვევა „გარბოდა“); ყოველი ნაბიჯი ერთნაირია,
            # როგორც Chrome-ში
            self._wheel_t = now
            fac = 1.0
            g = self.goal + px * fac
            if g < 0:                                     # კიდის მიღმა — რეზინით, მერე ბრუნდება
                g = self._rubber(min(0.0, self._unrubber(min(0.0, self.goal)) + px * fac * 0.3))
            elif g > mx:
                g = mx + self._rubber(max(0.0, self._unrubber(max(0.0, self.goal - mx)) + px * fac * 0.3))
            self.goal = g
            self.mode = "wheel"
        else:                                             # თაჩპადი / თითი
            if self.mode != "finger":
                self.raw = self._raw_from_vis(self.p, mx)
                self._samples = []
                self.v = 0.0
            self.raw += px
            self.p = self._vis_from_raw(self.raw, mx)
            self._samples = [x for x in self._samples if now - x[0] < 0.1] + [(now, self.raw)]
            self.mode = "finger"
        self._last_in = now
        self._run()

    def scroll_to(self, y, smooth=True):
        _, _, mx = self._limits()
        y = float(min(max(0.0, y), mx))
        if not smooth:
            self.p, self.v, self.mode = y, 0.0, None
            self._place()
            return
        self.goal, self.mode = y, "wheel"
        self._last_in = time.perf_counter() - 1
        self._run()

    def _run(self):
        if self._anim is None:
            self._t = time.perf_counter()
            self._stats = [self._t, 0, 0.0, 0.0, 0.0]        # დაწყება, კადრები, ჯამი dt, max dt, ჯამი ხატვა
            self._frame()

    # ---------------------------------------------------- კადრი
    def _step(self, dt, now, mx):
        """ფიზიკის ერთი ნაბიჯი. აბრუნებს False-ს, როცა მოძრაობა დასრულდა."""
        m = self.mode
        if m == "finger":
            if now - self._last_in < self.HOLD:
                return True
            smp = self._samples
            if getattr(self, "_sb_drag", False):        # სახელურის გადათრევა — ინერცია არ სჭირდება
                self._sb_drag = False
                self.mode = None
                return False
            if len(smp) >= 2 and smp[-1][0] - smp[0][0] > 0.004:
                self.v = (smp[-1][1] - smp[0][1]) / (smp[-1][0] - smp[0][0])
            else:
                self.v = 0.0
            if self.p < 0 or self.p > mx:
                self.v *= 0.3
                self.mode = m = "back"
            else:
                # v43: საკუთარი ინერცია აღარ ემატება — თაჩპადის ინერციას Windows თავად აგზავნის (მოვლენები თითის
                # აშვების შემდეგაც მოდის და თანდათან მცირდება). ადრე ორივე ერთად მოქმედებდა და გადახვევა ზედმეტად შორს „გარბოდა“.
                self.mode = None
                return False
        if m == "fling":
            self.v *= math.exp(-dt / self.TAU_FLING)
            self.p += self.v * dt
            if self.p < 0 or self.p > mx:                 # ინერციით კიდეს მიაღწია — რბილი „ასხლეტა“
                self.v *= 0.55
                self.mode = m = "back"
            elif abs(self.v) < 12:
                self.mode = None
                return False
            else:
                return True
        if m == "wheel":
            if (self.goal < 0 or self.goal > mx) and now - self._last_in > self.WHEEL_HOLD:
                self.goal = min(max(0.0, self.goal), float(mx))
            self._spring(self.goal, self.W_WHEEL, dt)
            if abs(self.goal - self.p) < 0.35 and abs(self.v) < 6:
                self.p, self.v, self.mode = self.goal, 0.0, None
                return False
            return True
        if m == "back":
            edge = 0.0 if self.p < mx / 2 else float(mx)
            if 0 <= self.p <= mx and ((edge == 0 and self.v >= 0) or (edge == mx and self.v <= 0)) and abs(self.p - edge) > 1:
                # ზამბარამ უკვე შიგნით შემოაბრუნა — ჩვეულებრივი ინერცია
                self.mode = "fling" if abs(self.v) > 30 else None
                return self.mode is not None
            self._spring(edge, self.W_BACK, dt)
            if abs(edge - self.p) < 0.35 and abs(self.v) < 6:
                self.p, self.v, self.mode = edge, 0.0, None
                return False
            return True
        return False

    def _spring(self, goal, w, dt):
        n = max(1, int(dt / 0.004) + 1)                   # მცირე ქვენაბიჯები — სტაბილურობა ნელ კადრზეც
        h = dt / n
        for _ in range(n):
            a = w * w * (goal - self.p) - 2 * w * self.v
            self.v += a * h
            self.p += self.v * h

    def _frame(self):
        """კადრი. v42: ჯერ ველოდებით ეკრანის განახლებას (DwmFlush) და **მის შემდეგ** ვაადგილებთ და ვხატავთ.
        ადრე ჯერ ვაადგილებდით, მერე ველოდებოდით — after()-ის ტაიმერი Windows-ზე ~15 მწმ-ით გვიანდება, ამიტომ
        გადაადგილება ხშირად ზუსტად ეკრანის განახლების წინ ხდებოდა: Windows ძველ პიქსელებს ახალ ადგილზე აკოპირებდა,
        ეკრანზე ასე გადიოდა და ახალი ზოლი ჯერ დახატული არ იყო — ზემოთ გადახვევისას მუქი ზოლის ქვეშ სიმბოლოები
        „იწელებოდა“ და მხოლოდ გაჩერებისას სწორდებოდა. ახლა გადაადგილებასა და ხატვას მთელი კადრი (~16 მწმ) აქვს."""
        self._anim = "busy"
        try:
            if ud.IS_WIN:
                _dwm_flush()
            now = time.perf_counter()
            dt = min(0.05, max(0.001, now - self._t))
            self._t = now
            _SCROLL_T[0] = now
            total, vh, mx = self._limits()
            going = self._step(dt, now, mx)
            # v43: ერთ კადრში ეკრანი MAX_STEP px-ზე მეტით არ გადაადგილდება (უფრო სწრაფ მოძრაობას მომდევნო კადრები
            # „დაეწევა“). სწრაფი გადახვევისას ერთ კადრში დიდი ზოლი იხსნებოდა — მისი დახატვა ეკრანის განახლებას
            # ვეღარ ასწრებდა და Windows-ის გადაკოპირებული (ჯერ დაუხატავი) ზოლი ჩანდა: ზედა კიდესთან სიმბოლოები „იწელებოდა“.
            d = self.p - self._disp
            if abs(d) > self.MAX_STEP:
                self._disp += self.MAX_STEP if d > 0 else -self.MAX_STEP
                going = True
            else:
                self._disp = self.p
            t0 = time.perf_counter()
            if self._place(total, vh, mx, self._disp):
                paint_sync(self.view)                     # ბოლომდე, სინქრონულად (+ GdiFlush)
            st = self._stats
            if st:
                st[1] += 1; st[2] += dt; st[3] = max(st[3], dt); st[4] += time.perf_counter() - t0
        except tk.TclError:
            self._anim = None
            return
        self._anim = None
        if going or self.mode is not None:
            # ტემპს DwmFlush აწესრიგებს (ეკრანის სიხშირე); Windows-ის გარეთ — ~60 კადრი/წმ
            self._anim = self.after(0 if ud.IS_WIN else 16, self._frame)
        else:
            self._log_stats()

    def _log_stats(self):
        """გადახვევის ხარისხის ჩანაწერი (scroll.log): კადრები, საშუალო/მაქსიმალური ინტერვალი, ხატვის დრო."""
        st, self._stats = self._stats, None
        if not st or st[1] < 3:
            return
        try:
            path = os.path.join(ud.DATA_DIR, "scroll.log")
            if os.path.exists(path) and os.path.getsize(path) > 200_000:
                os.replace(path, path + ".old")
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} frames={st[1]} avg_dt={st[2] / st[1] * 1000:.1f}ms "
                        f"max_dt={st[3] * 1000:.1f}ms paint={st[4] / st[1] * 1000:.1f}ms\n")
        except Exception:
            pass

    def _place(self, total=None, vh=None, mx=None, disp=None):
        if total is None:
            total, vh, mx = self._limits()
        if disp is None:                                  # პირდაპირი გადასვლა (ანიმაციის გარეშე)
            disp = self._disp = self.p
        off = min(max(0.0, disp), mx)
        y = -int(round(disp))
        self.sb.set(off / total, min(1.0, (off + vh) / total))
        if y != self._y:
            self._y = y
            self.inner.place_configure(y=y)
            return True
        return False

    def _stop_anim(self):
        if self._anim is not None and self._anim != "busy":
            try:
                self.after_cancel(self._anim)
            except tk.TclError:
                pass
            self._anim = None
        self.mode = None
        self.v = 0.0

    def _apply(self):
        """ზომა შეიცვალა — საზღვრების შესწორება (მოძრაობისას რეზინას არ ვეხებით)."""
        total, vh, mx = self._limits()
        if self.mode is None:
            self.p = min(max(0.0, self.p), float(mx))
        # მოძრაობისას ნაჩვენებ პოზიციას ვინარჩუნებთ (inner-ის <Configure> ყოველ კადრზე მოდის — p-ზე არ „გადავხტეთ“)
        self._place(total, vh, mx, self._disp if self._anim is not None else None)

    def yview(self):
        total, vh, _ = self._limits()
        return (self.off / total, min(1.0, (self.off + vh) / total))

    def yview_moveto(self, f):
        total, _, _ = self._limits()
        self._stop_anim()
        self.p = float(int(float(f) * total))
        self._apply()

    def yview_scroll(self, n, what="units"):
        _, vh, _ = self._limits()
        if str(what).startswith("page"):                  # ზოლზე დაწკაპუნება — გვერდი, რბილად
            self.scroll_to(self.target + int(n) * int(vh * 0.9))
            return
        self._stop_anim()
        self.p = self.off + int(n) * self.UNIT
        self._apply()

    def scroll_into_view(self, w):
        """ვიჯეტი ხილულ არეში (ძებნისთვის): თუ არ ჩანს, რბილად ავიყვანთ ეკრანის ზედა მესამედში."""
        try:
            y = w.winfo_rooty() - self.inner.winfo_rooty()
            h = w.winfo_height()
        except tk.TclError:
            return
        _, vh, _ = self._limits()
        if y < self.off or y + h > self.off + vh:
            self.scroll_to(max(0, y - vh // 3))

    def _sb_command(self, *a):
        if not a:
            return
        if a[0] == "moveto":
            # სახელურის გადათრევა — პოზიცია კადრის ციკლით იხატება (თითის რეჟიმი, რეზინის გარეშე)
            total, _, mx = self._limits()
            self.p = float(min(max(0, int(float(a[1]) * total)), mx))
            self.raw, self.v, self.mode = self.p, 0.0, "finger"
            self._samples = []
            self._sb_drag = True
            self._last_in = _SCROLL_T[0] = time.perf_counter()
            self._run()
        elif a[0] == "scroll":
            n, what = int(a[1]), a[2]
            if str(what).startswith("page"):
                self.yview_scroll(n, "pages")
            else:
                self.scroll_to(self.target + n * self.ARROW)


_dwm = [None]


def _dwm_flush():
    try:
        if _dwm[0] is None:
            import ctypes
            _dwm[0] = ctypes.windll.dwmapi.DwmFlush
        _dwm[0]()
    except Exception:
        _dwm[0] = lambda: None


def _hexc(w, c):
    return "#%02X%02X%02X" % tuple(v // 257 for v in w.winfo_rgb(c))


def _ease(t):
    return t * t * (3 - 2 * t)


def animate(w, opts, ms=260, delay=0, done=None):
    """ვიჯეტის ფერების რბილი ცვლილება. opts: {"bg": "#…"} ან {"bg": [შუალედური, …, საბოლოო]} —
    პირველ კადრად მიმდინარე ფერი აიღება. ერთი და იმავე ოფციის ახალი ანიმაცია წინას აჩერებს.
    ხატულიანი Label-ის ტექსტის ფერი (ხატულაც მისი ფერისაა) 6 საფეხურით იცვლება — ყოველ ფერზე ხატულა
    ხელახლა იხატება და ქეშში რჩება, ამიტომ საფეხურები შეზღუდულია."""
    store = w.__dict__.setdefault("_anims", {})
    token = object()
    for o in opts:
        store[o] = token

    def start():
        try:
            if not w.winfo_exists():
                return
            seqs = {}
            for o, v in opts.items():
                ks = [_hexc(w, k) for k in (v if isinstance(v, (list, tuple)) else [v])]
                seqs[o] = [_hexc(w, w.cget(o))] + ks
        except tk.TclError:
            return
        if not w.winfo_ismapped():                       # არ ჩანს — ანიმაციას აზრი არ აქვს
            try:
                w.configure(**{o: ks[-1] for o, ks in seqs.items() if store.get(o) is token})
            except tk.TclError:
                pass
            if done:
                done()
            return
        stepped = {o for o in seqs if o in ("fg", "foreground") and getattr(w, "_gname", None)}
        stepped |= {o for o in seqs if isinstance(w, RButton)}
        t0 = time.perf_counter()

        def frame():
            live = {o: ks for o, ks in seqs.items() if store.get(o) is token}
            if not live:
                return
            t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
            cfg = {}
            for o, ks in live.items():
                tt = round(t * 6) / 6 if o in stepped else t
                n = len(ks) - 1
                seg = min(n - 1, int(tt * n))
                cfg[o] = _mix(ks[seg], ks[seg + 1], _ease(tt * n - seg))
            try:
                w.configure(**cfg)
            except tk.TclError:
                return
            if t < 1:
                w.after(16, frame)
            else:
                for o in live:
                    store.pop(o, None)
                if done:
                    done()
        frame()
    if delay:
        w.after(int(delay), start)
    else:
        start()


def fade_rbutton(b, c0, c1, ms, done=None, steps=24):
    """RButton-ის რბილი გაქრობა/გამოჩენა ზოლის ფერში (ფონი + ტექსტი/ხატულა ერთად). animate RButton-ს 6 საფეხურით
    ცვლის (ქეშის დასაზოგად) — გაქრობისთვის ეს „ხტუნვად“ ჩანდა; აქ 24 საფეხურია, smoothstep-ით."""
    t0 = time.perf_counter()
    tok = object()
    b._fade_tok = tok

    def step():
        if getattr(b, "_fade_tok", None) is not tok:
            return
        t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
        e = round(t * t * (3 - 2 * t) * steps) / steps
        try:
            b._hover = b._press = False          # მაუსის ქვეშ ღილაკი hover-ის ღია ფერით არ „ციმციმებს“
            b.configure(bg=_mix(c0[0], c1[0], e), fg=_mix(c0[1], c1[1], e))
        except tk.TclError:
            return
        if t < 1:
            b.after(15, step)
        elif done:
            done()
    step()


def fade_bg(w, color, ms=260):
    """ველის ფონის რბილი შეცვლა."""
    animate(w, {"bg": color}, ms)


# ---- ა1: ველის სტატუსის ფერის რბილი შეცვლა (ოთხივე ეკრანზე ერთნაირად)
# v33-ში ფონი 0.26 წმ-ში თეთრიდან ძალიან ღია ფერზე (#F1FAF4) გადადიოდა — თვალი ამას ვერ ამჩნევდა.
# ახლა ველი ჯერ ჩიპის უფრო მკვეთრ ფერს „აინთებს“ და შემდეგ რბილად ჩაქრება თავის ღია ფერამდე (~0.9 წმ);
# ჩიპიც რბილად ჩნდება. ერთდროულად შევსებული ველები ერთმანეთის მიყოლებით (ტალღად) იფერება.
_wave = [0.0, 0]


def status_anim(entry, chip, st, txt):
    fbg, cbg, cfg = ST[st]
    now = time.perf_counter()
    _wave[1] = _wave[1] + 1 if now - _wave[0] < 0.06 else 0
    _wave[0] = now
    delay = min(_wave[1] * 40, 900)
    chip_bg = cbg if st != "empty" else CARD
    if isinstance(entry, ttk.Combobox):
        entry.configure(style=f"{st}.TCombobox")
    elif st in ("empty", "manual"):
        try:
            same = _hexc(entry, entry.cget("bg")) == _hexc(entry, fbg)
        except tk.TclError:
            same = False
        if not same:                                # უკვე სწორი ფერია — ანიმაცია (ტაიმერი) საჭირო არ არის
            animate(entry, {"bg": fbg}, 300)
    else:
        animate(entry, {"bg": [cbg, fbg]}, 950, delay)
    try:
        old = chip.cget("text")
    except tk.TclError:
        return
    if old == txt:
        chip.configure(fg=cfg)
        animate(chip, {"bg": chip_bg}, 300)
        return
    if not txt:
        chip.configure(text="", bg=CARD, fg=cfg)
        return
    chip.configure(text=txt, fg=cfg, bg=CARD if not old else chip.cget("bg"))
    animate(chip, {"bg": chip_bg}, 450, delay)


def open_file(path):
    """ჩაგდებული ფაილის გახსნა ნაგულისხმევი პროგრამით (PDF — Edge/Acrobat, DjVu — მისი მნახველი)."""
    try:
        if ud.IS_WIN:
            os.startfile(path)
        else:
            import subprocess
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror("ფაილის გახსნა", f"ფაილი ვერ გაიხსნა:\n{path}\n\n{e}")


def hidden_toplevel(top):
    """v40: ახალი ფანჯარა იქმნება დამალული — შიგთავსი უხილავად იხატება, მერე show_built() რბილად აჩენს.
    ადრე Toplevel მაშინვე ჩანდა (alpha ჯერ არ მოქმედებდა), fade_window კი მას alpha 0-ზე აგდებდა — ფანჯარა წამიერად
    ჩნდებოდა, ქრებოდა და თავიდან ჩნდებოდა (ლექსიკონის ფანჯარა)."""
    top.withdraw()
    try:
        top.attributes("-alpha", 0.0)
    except tk.TclError:
        pass


def show_built(top, ms=200):
    """დამალულად აგებული ფანჯრის გამოჩენა: ბოლომდე დახატვა უხილავად → DwmFlush → fade-in."""
    try:
        top.update_idletasks()
        top.deiconify()
        round_tree(top)                      # v46: მომრგვალებული კუთხეები — გამოჩენამდე
        top.update()
        if ud.IS_WIN:
            try:
                import ctypes
                ctypes.windll.dwmapi.DwmFlush()
            except Exception:
                pass
    except tk.TclError:
        return
    fade_window(top, 0.0, 1.0, ms)


def fade_window(top, a0, a1, ms=160, done=None, top_alpha=1.0):
    """ფანჯრის რბილი გამოჩენა/გაქრობა (გამჭვირვალობით). Toast, მინიშნება, მთავარი ფანჯარა."""
    t0 = time.perf_counter()

    def step():
        t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
        e = t * t * (3 - 2 * t)
        try:
            top.attributes("-alpha", min(top_alpha, a0 + (a1 - a0) * e))
        except tk.TclError:
            return
        if t < 1:
            top.after(15, step)
        elif done:
            done()
    try:
        top.attributes("-alpha", a0)
    except tk.TclError:
        return
    step()


class Banner(tk.Frame):
    """გაფრთხილებების ზოლი: configure(text="⚠  a\n⚠  b") — თითო სტრიქონი თავისი ხატულით.
    v58: ზედა მარჯვენა კუთხეში ✕ (on_close) — ზოლი იმალება; ახალი დამუშავებისას (ფაილის დამატება, წაშლა,
    ტიპის შეცვლა) გაფრთხილებები ისევ ჩნდება. ✕ place()-ითაა — ტექსტს ადგილს არ უცვლის."""
    BG, FG = "#FFF4D6", "#7A4B00"

    def __init__(self, parent, font, on_close=None):
        super().__init__(parent, bg=self.BG)
        self._round_r = 10                        # მომრგვალებული ზოლი (Rounder — ფანჯრის ფორმა), როგორც ბარათები
        self._font, self._text, self._rows = font, "", []
        self._x = None
        if on_close:
            self._x = tk.Label(self, text="✕", bg=self.BG, fg="#B08A3A", cursor="hand2", font=font, padx=4)
            self._x.place(relx=1.0, x=-8, y=4, anchor="ne")
            on_click(self._x, lambda e: on_close())
            Tooltip(self._x).text = "დახურვა"
        self.bind("<Configure>", self._wrap, add="+")

    def _wrap(self, e=None):
        w = max(200, self.winfo_width() - 60)
        for r in self._rows:
            r.configure(wraplength=w)

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        if "text" in kw:
            self._text = str(kw.pop("text") or "")
            for c in self.winfo_children():
                if c is not self._x:
                    c.destroy()
            self._rows = []
            for i, line in enumerate(x for x in self._text.split("\n") if x.strip()):
                row = tk.Frame(self, bg=self.BG)
                row.pack(fill="x", padx=(12, 40 if self._x else 12), pady=(8 if i == 0 else 2, 0))
                lb = tk.Label(row, text=line.strip(), bg=self.BG, fg=self.FG, font=self._font, anchor="w",
                              justify="left", wraplength=max(200, self.winfo_width() - 60))
                lb.pack(side="left", fill="x")
                self._rows.append(lb)
            if self._rows:
                tk.Frame(self, bg=self.BG, height=8).pack(fill="x")
            if self._x is not None:
                self._x.lift()                    # სტრიქონები მის შემდეგ შეიქმნა — ✕ ზემოთ რჩება
        if kw:
            return super().configure(**kw)

    config = configure

    def cget(self, key):
        return self._text if key == "text" else super().cget(key)


def on_click(widgets, fn, group=None):
    """დაწკაპუნება = დაჭერა **და** აშვება ერთსა და იმავე ელემენტზე (როგორც Windows-ის ღილაკებზე).
    v58: ადრე ✕ ფანჯარას დაჭერისთანავე ხურავდა, აშვება კი ფანჯრის ქვეშ მდგარ ფილას/ღილაკს ხვდებოდა და
    ისიც ამუშავდებოდა; ფილა კი ნებისმიერ აშვებაზე რეაგირებდა, მასზე დაჭერა თუ არ ყოფილა. widgets — ერთი
    ან რამდენიმე ვიჯეტი (ერთი ელემენტის ნაწილები), group — ელემენტის საერთო ჩარჩო (ნაგულისხმევად პირველი)."""
    if not isinstance(widgets, (list, tuple)):
        widgets = [widgets]
    g = group or widgets[0]
    st = {"down": False}

    def inside():
        try:
            w = g.winfo_containing(*g.winfo_pointerxy())
        except (tk.TclError, KeyError):
            return False
        while w is not None:
            if w is g:
                return True
            w = getattr(w, "master", None)
        return False

    def press(_e):
        st["down"] = True

    def release(e):
        was, st["down"] = st["down"], False
        if was and inside():
            return fn(e)
    for w in widgets:
        w.bind("<ButtonPress-1>", press, add="+")
        w.bind("<ButtonRelease-1>", release, add="+")


def paint_sync(w, full=False):
    """ახლავე, ბოლომდე დახატვა: geometry → Windows-ის WM_PAINT ახლავე → Tk-ის Expose → idle-ში ხატვა.
    მოძრავი ელემენტების (გადახვევა, ამომავალი ზოლი) ყოველ კადრში — თორემ Windows დაუხატავ ზოლებს კოპირებს.
    full=True — ყველაფერი თავიდან (RDW_INVALIDATE)."""
    w.update_idletasks()
    if ud.IS_WIN:
        try:
            import ctypes
            ctypes.windll.user32.RedrawWindow(w.winfo_id(), None, None, 0x0100 | 0x0080 | (0x0001 if full else 0))
        except Exception:
            pass
    try:
        import _tkinter
        one = getattr(w.tk, "dooneevent", None)
        if one is not None:
            flags = _tkinter.WINDOW_EVENTS | _tkinter.DONT_WAIT
            for _ in range(3000):
                if not one(flags):
                    break
    except Exception:
        pass
    w.update_idletasks()
    if ud.IS_WIN:
        _gdi_flush()


_gdi = [None]


def _gdi_flush():
    """GDI ხატვის ბრძანებებს ნაკადი „პაკეტად“ აგროვებს და ეკრანის ბუფერში მოგვიანებით გზავნის — ამიტომ
    DWM-ს შეეძლო კადრი ისე აეღო, რომ Windows-ის მიერ გადაკოპირებული ზოლი უკვე ჩანდა, Tk-ის ახალი ტექსტი კი
    ჯერ არა (გადახვევისას ზემოთ „გაწელილი“ სიმბოლოები). GdiFlush პაკეტს ახლავე აგზავნის."""
    try:
        if _gdi[0] is None:
            import ctypes
            _gdi[0] = ctypes.windll.gdi32.GdiFlush
        _gdi[0]()
    except Exception:
        _gdi[0] = lambda: None


class BottomBanner(tk.Frame):
    """გაფრთხილებების ზოლი სამუშაო არის **ქვედა** ნაწილში.
    v36: ზოლი მთლიანად, როგორც ერთი ფანჯარა, ნელა ამოცურდება ქვემოდან (place-ით ფორმის თავზე, ~0.65 წმ,
    რბილი დაწყება და დასრულება). v34–v35-ში ზოლის „სიმაღლე“ იზრდებოდა და ყოველ კადრში მთელი ფორმა თავიდან
    ლაგდებოდა — მოძრაობა არათანაბარი იყო. ახლა მოძრაობს მხოლოდ ზოლი; ფორმის გადახვევის არე ზოლის ზომით
    მხოლოდ ბოლოს მცირდება (ზოლის უკან — უხილავად), რომ ბოლო ველებამდე ჩასვლა შეიძლებოდეს.
    show(text) / hide(); configure(text=…)/cget("text") — როგორც ადრე."""
    GAP, MAX_H, MS = 10, 220, 650

    def __init__(self, parent, font, bg, before):
        super().__init__(parent, bg=bg)
        self._sa, self._shown, self._vis, self._anim, self._pad = before, False, 0.0, None, 0
        self.b = Banner(self, font, on_close=self.hide)
        self.b.pack(fill="x", pady=(self.GAP, 0))

    def _target(self):
        return min(self.MAX_H, self.winfo_reqheight())

    def _set_pad(self, h):
        if h != self._pad:
            self._pad = h
            try:
                self._sa.pack_configure(pady=(0, h))
            except tk.TclError:
                pass

    def _go(self, dst, done=None):
        src, t0, token = self._vis, time.perf_counter(), object()
        self._anim = token

        def step():
            if self._anim is not token:
                return
            t = min(1.0, (time.perf_counter() - t0) * 1000 / self.MS)
            e = t * t * t * (t * (6 * t - 15) + 10)          # smootherstep
            self._vis = src + (dst - src) * e
            try:
                self.place_configure(y=-int(round(self._vis)))
                paint_sync(self)
            except tk.TclError:
                return
            if t < 1:
                self.after(10, step)
            else:
                self._anim = None
                if done:
                    done()
        step()

    def show(self, text):
        same = text == self.b.cget("text")
        if same and self._shown and self._anim is None:
            return
        self._shown = True
        if not self.winfo_manager():
            self._vis = 0.0
            self.place(in_=self.master, x=0, relx=0, rely=1.0, relwidth=1, anchor="nw", y=0)
        self.lift()
        if not same:
            self.b.configure(text=text)
        self.update_idletasks()
        h = self._target()
        self._go(h, lambda: self._set_pad(h))

    def hide(self):
        """ზოლი ისევე ნელა ჩადის ქვემოთ, როგორც ამოდის (იგივე დრო და smootherstep).
        v58: ადრე ფორმის ქვედა დაშორება მაშინვე ნულდებოდა — ფორმა ზოლის ქვეშ ხელახლა ლაგდებოდა და
        Windows-ზე ზოლი ჩასვლის ნაცვლად „ქრებოდა“. ახლა დაშორება მოიხსნება ჩასვლის შემდეგ (როგორც ამოსვლისას)."""
        if not self._shown:
            return
        self._shown = False
        try:
            self.lift()
        except tk.TclError:
            return

        def gone():
            if not self._shown:
                self._set_pad(0)                             # ფორმა ფართოვდება, როცა ზოლი უკვე ქვემოთაა
                self.place_forget()
                self.b.configure(text="")
        self._go(0.0, gone)

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        if "text" in kw:
            t = kw.pop("text")
            self.show(t) if t else self.hide()
        if kw:
            return super().configure(**kw)

    config = configure

    def cget(self, key):
        return self.b.cget("text") if key == "text" else super().cget(key)


def rounded_crop(master, pil, r=8, outside=CARD, border=BORDER):
    """დოკუმენტიდან ამოჭრილი სურათი — გლუვად მომრგვალებული კუთხეებით და 1px ჩარჩოთი, თავად სურათში დახატული.
    v57: ადრე ჩარჩოს Tk ხატავდა, კუთხეებს კი ცალკე პატარა ფანჯრები ფარავდა — ღამის რეჟიმში და გადართვისას
    მინდობილობის სურათის კუთხეებთან „სიმბოლოები“ (მუქი კვადრატები) ჩანდა. გარე ფერი რეჟიმს მიჰყვება (theme.photo)."""
    src = pil.convert("RGB")

    def render():
        from PIL import Image, ImageDraw
        w, h = src.size
        W, H = w + 2, h + 2
        S = 4
        mask = Image.new("L", (W * S, H * S), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, W * S - 1, H * S - 1], radius=r * S, fill=255)
        mask = mask.resize((W, H), Image.LANCZOS)
        inner = Image.new("L", (W * S, H * S), 0)
        ImageDraw.Draw(inner).rounded_rectangle([S, S, W * S - 1 - S, H * S - 1 - S], radius=max(1, r - 1) * S, fill=255)
        inner = inner.resize((W, H), Image.LANCZOS)
        out = Image.new("RGB", (W, H), theme.bg(outside))
        out.paste(Image.new("RGB", (W, H), theme.bg(border)), (0, 0), mask)
        pic = Image.new("RGB", (W, H), theme.bg(border))
        pic.paste(src, (1, 1))
        out.paste(pic, (0, 0), inner)
        return out
    return theme.photo(master, render)


class SideCrop:
    """ხელშეკრულებაში კალმით ჩაწერილი თარიღის სურათი — **ველის გვერდით** (v35), არა ქვემოთ.
    ადრე სურათი ველის ქვეშ ჩნდებოდა და ბარათის ყველა შემდეგ ველს ქვემოთ წევდა. ახლა ის სტრიქონის
    მარჯვენა, ცარიელ ნაწილს იკავებს (place — განლაგება არ იცვლება), სიმაღლით ველს და მის წარწერას არ
    აღემატება. მაუსის მიტანისას დიდი ვერსია ამოხტება."""
    H = 54            # ველი (~32) + მისი წარწერა (~24) — სტრიქონზე მაღალი არ არის

    def __init__(self, master, row):
        self.row, self.pic, self.pop = row, None, None
        self.lbl = tk.Label(master, bg=CARD, bd=0, highlightthickness=0, cursor="hand2")
        self.lbl._no_round = True                   # კუთხეები სურათშივეა დახატული (rounded_crop)
        self.lbl.bind("<Enter>", self._pop_show)
        self.lbl.bind("<Leave>", self._pop_hide)

    def show(self, pil):
        try:
            from PIL import ImageTk
            self.row.update_idletasks()
            used = max(c.winfo_x() + c.winfo_width() for c in self.row.winfo_children()) if self.row.winfo_children() else 0
            room = max(80, min(300, self.row.winfo_width() - used - 24))
            # თეთრი კიდეები იჭრება — პატარა სურათში ხელნაწერი ციფრები მაქსიმალურად დიდი ჩანს
            g = pil.convert("L")
            box = g.point(lambda v: 255 if v < 150 else 0).getbbox()
            if box:
                p = 6
                pil = pil.crop((max(0, box[0] - p), max(0, box[1] - p), min(pil.width, box[2] + p),
                                min(pil.height, box[3] + p)))
            small = pil.copy(); small.thumbnail((room, self.H))
            big = pil.copy(); big.thumbnail((480, 180))
            self._small, self._big = rounded_crop(self.lbl, small), ImageTk.PhotoImage(big)
            self.lbl.configure(image=self._small)
            self.lbl.place(in_=self.row, relx=1.0, x=-2, rely=1.0, y=0, anchor="se")
            self.lbl.lift()
        except Exception:
            log_error(traceback.format_exc())

    def hide(self):
        self._pop_hide()
        self.lbl.place_forget()
        self.lbl.configure(image="")
        self._small = self._big = None

    def _pop_show(self, _e=None):
        self._pop_hide()
        if not getattr(self, "_big", None):
            return
        x = self.lbl.winfo_rootx() + self.lbl.winfo_width() - 480
        y = self.lbl.winfo_rooty() + self.lbl.winfo_height() + 6
        t = self.pop = tk.Toplevel(self.lbl); t.wm_overrideredirect(True); t.wm_geometry(f"+{max(0, x)}+{y}")
        fr = tk.Frame(t, bg=CARD, highlightthickness=1, highlightbackground=BORDER); fr.pack()
        tk.Label(fr, text="ხელშეკრულებაში ხელით ჩაწერილი თარიღი (შესადარებლად)", bg=CARD, fg=MUTED,
                 font=("Sylfaen", 9)).pack(anchor="w", padx=8, pady=(6, 2))
        tk.Label(fr, image=self._big, bg=CARD, bd=0).pack(padx=8, pady=(0, 8))

    def _pop_hide(self, _e=None):
        if self.pop is not None:
            try:
                self.pop.destroy()
            except tk.TclError:
                pass
            self.pop = None


class Tooltip:
    def __init__(self, w):
        self.w, self.text, self.tip = w, "", None
        w.bind("<Enter>", self.show); w.bind("<Leave>", self.hide)

    def show(self, _e=None):
        self.hide()                     # განმეორებითი <Enter> — ძველი ფანჯარა არ უნდა დარჩეს
        if not self.text or not self.w.winfo_exists() or scrolling():
            return
        x, y = self.w.winfo_rootx() + 10, self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.tip = t = tk.Toplevel(self.w); t.wm_overrideredirect(True); t.wm_geometry(f"+{x}+{y}")
        # მომრგვალებული მინიშნება: ფანჯრის ფონი გამჭვირვალეა (Windows), შიგთავსი — მომრგვალებული სურათი
        if ui.rounded_popup(t, ud.IS_WIN):
            cv = tk.Canvas(t, bg=ui.KEY, highlightthickness=0, bd=0)
            tid = cv.create_text(9, 6, text=self.text, anchor="nw", fill=TEXT, width=420, justify="left",
                                 font=tkfont.nametofont("TkDefaultFont"))
            x0, y0, x1, y1 = cv.bbox(tid)
            w, h = x1 + 9, y1 + 6
            cv.configure(width=w, height=h)
            img = ui.rrect(cv, w, h, 7, "#FFFFF0", ui.KEY, border="#D8D2A8", bw=1, aa=False)
            cv.create_image(0, 0, image=img, anchor="nw"); cv.tag_raise(tid)
            cv._img = img
            cv.pack()
        else:
            tk.Label(t, text=self.text, bg="#FFFFE8", fg=TEXT, relief="solid", bd=1, justify="left",
                     padx=6, pady=4, wraplength=420).pack()

    def hide(self, _e=None):
        if self.tip:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


def find_regex(q):
    """ძებნის ფრაზა → regex, რომელიც უგულებელყოფს ჰარებს/ხაზის გადატანას, ბრჭყალების სახეს,
    №/N/#-ს და ტირეების სახეს (დოკუმენტიდან კოპირებისას ესენი ხშირად იცვლება)."""
    out = []
    for ch in re.sub(r"\s+", "", q or "")[:300]:
        if ch in "\"„“”«»'’‚":
            out.append("[\"„“”«»'’‚]")
        elif ch in "№N#":
            out.append("(?:№|N|#)?")          # ველში ნომერი ხშირად „№“-ის გარეშე წერია
        elif ch in "-–—":
            out.append("[-–—]")
        else:
            out.append(re.escape(ch))
    return re.compile(r"\s*".join(out), re.IGNORECASE) if out else None


class FindBar(tk.Frame):
    """Ctrl+F — ფრაზის ძებნა მიმდინარე ეკრანის ველებში/წარწერებში და ჩაგდებული დოკუმენტების ტექსტში.
    Enter / F3 — შემდეგი, Shift+Enter — წინა, Esc — დახურვა. დოკუმენტის შედეგზე დაწკაპუნება ფაილს ხსნის."""
    HL, HL_CUR = "#FFE7A8", "#FFB648"

    def __init__(self, app):
        super().__init__(app, bg=NAVY)
        self._round_r = 10                    # მომრგვალებული ძებნის ზოლი
        self._rc_sample = True                # კუთხეების გარე ფერი — რაც ზოლის ქვეშაა (ზოლი ზემოდან დევს)
        self.app = A = app
        f = A.f
        top = tk.Frame(self, bg=NAVY); top.pack(fill="x", padx=8, pady=6)
        self._topbar = top
        tk.Label(top, image=icons.icon(A, "search", 18, "#FFFFFF"), bg=NAVY).pack(side="left", padx=(2, 0))
        self.q = tk.StringVar()
        self.entry = tk.Entry(top, textvariable=self.q, width=36, font=f["entry"], relief="flat", bd=0,
                              highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE)
        self.entry.pack(side="left", padx=6, ipady=3)
        self.count = tk.Label(top, text="", bg=NAVY, fg="#AFC3DD", font=f["small"], width=12, anchor="w")
        self.count.pack(side="left")
        for txt, cmd, tip in (("▲", lambda: self.step(-1), "წინა (Shift+Enter)"), ("▼", lambda: self.step(1), "შემდეგი (Enter)"),
                              ("✕", self.close, "დახურვა (Esc)")):
            b = A._btn(top, txt, cmd, bg="#2C4D78", active="#36598A", padx=8, pady=1)
            b.pack(side="left", padx=(4, 0)); Tooltip(b).text = tip
        self.docs = tk.Frame(self, bg=CARD)
        self.entry.bind("<Return>", lambda e: (self.step(1), "break")[1])
        self.entry.bind("<Shift-Return>", lambda e: (self.step(-1), "break")[1])
        self.entry.bind("<Escape>", lambda e: self.close())
        self.q.trace_add("write", lambda *a: self._schedule())
        self.hits, self.cur, self._after, self._marked, self._overlay = [], -1, None, [], {}
        self.is_open = False
        A.hist[str(self.q)] = History(self.q)

    # ---------------------------------------------------------------- გახსნა / დახურვა
    def open(self):
        sel = ""
        try:
            w = self.app.focus_get()
            if isinstance(w, tk.Text):
                sel = w.get("sel.first", "sel.last")
            elif isinstance(w, (tk.Entry, ttk.Combobox)) and w is not self.entry and w.selection_present():
                sel = w.selection_get()
        except Exception:
            sel = ""
        self.place(relx=1.0, x=-24, y=64, anchor="ne")
        self.lift()
        self.app.rounder.relift(self)
        self.is_open = True
        if sel.strip():
            self.q.set(sel.strip())
        self.entry.focus_set(); self.entry.select_range(0, "end"); self.entry.icursor("end")
        self.search()

    def close(self):
        if self._after:                       # აკრეფისთანავე Esc — დაგეგმილმა ძებნამ დახურვის შემდეგ აღარ უნდა მონიშნოს
            self.after_cancel(self._after); self._after = None
        self._unmark()
        self.place_forget()
        self.is_open = False
        self.hits, self.cur = [], -1

    def _schedule(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(220, self.search)

    # ---------------------------------------------------------------- ძებნა
    def _screen(self):
        A = self.app
        return A.current or A.home                    # ეკრანები ერთმანეთზეა დადებული — ყველა „mapped“-ია

    def _files(self, screen):
        A = self.app
        if screen is A.order_root:
            return [x["path"] for x in A.files]
        if screen is A.letter:
            return [x["path"] for s in A.letter.slots for x in s.files]
        if screen is A.send:
            return [x["path"] for x in A.send.files]
        if screen is getattr(A, "swap", None):
            return [x["path"] for x in A.swap.files]
        return []

    def _walk(self, w):
        for ch in w.winfo_children():
            if ch is self or isinstance(ch, tk.Toplevel) or isinstance(ch, tk.Menu):
                continue
            yield ch
            yield from self._walk(ch)

    def search(self):
        self._after = None
        self._unmark()
        if not self.is_open:
            return
        rx = find_regex(self.q.get())
        self.hits, self.cur = [], -1
        for ch in self.docs.winfo_children():
            ch.destroy()
        self.docs.pack_forget()
        self._rc_in = {}
        self.__dict__.pop("_rc_inner", None)
        self.after(40, lambda: self.app.rounder.touch(self))
        if not rx:
            self.count.configure(text="")
            return
        scr = self._screen()
        for w in self._walk(scr):
            if any(w is ov or str(w).startswith(str(ov) + ".") for ov in self._overlay.values()):
                continue
            try:
                if not w.winfo_ismapped():
                    continue
                if isinstance(w, (tk.Entry, ttk.Combobox)):
                    txt = w.get()
                elif isinstance(w, tk.Text):
                    txt = w.get("1.0", "end")
                elif isinstance(w, tk.Label):
                    txt = w.cget("text")
                else:
                    continue
            except tk.TclError:
                continue
            if txt:
                txt = str(txt)
                for m in rx.finditer(txt):
                    if m.end() > m.start():
                        self.hits.append((w, m.start(), m.end(), txt))
        self._mark_all()
        self._search_docs(rx, scr)
        if self.hits:
            self.step(1)
        else:
            self.count.configure(text="ეკრანზე: 0")

    def _search_docs(self, rx, scr):
        A = self.app
        res = []
        for path in self._files(scr):
            d = engine.cached_doc(path)
            if d is None:
                continue
            pages = list(d.pages)
            for i, t in getattr(d, "ocr", {}).items():
                if 0 <= i < len(pages) and len(pages[i].strip()) < 80:
                    pages[i] = t
            for i, t in enumerate(pages):
                for m in rx.finditer(t or ""):
                    a, b = max(0, m.start() - 40), min(len(t), m.end() + 40)
                    ctx = re.sub(r"\s+", " ", t[a:b]).strip()
                    res.append((path, i + 1, ctx))
                    if len(res) > 60:
                        break
        if not res:
            return
        self.docs.pack(fill="x", padx=1, pady=(0, 1))
        # v52: ქვედა კუთხეებში შიგთავსი თეთრი სიაა — ადრე კუთხეები ზოლის მუქ ფერს იღებდა და თეთრ ფონზე
        # მუქი „სიმბოლოები“ ჩანდა
        self._rc_inner = self.docs                          # ქვემოთ: თეთრი სია მუქი 1px ჩარჩოთი (რკალიც)
        self._rc_in = {"nw": self._topbar, "ne": self._topbar}   # ზემოთ: მუქი ზოლი
        self.after(40, lambda: self.app.rounder.touch(self))
        tk.Label(self.docs, text=f"დოკუმენტებში: {len(res)}" + ("+" if len(res) > 60 else "") + "   (დააწკაპუნეთ — ფაილი გაიხსნება)",
                 bg=CARD, fg=NAVY, font=A.f["smallb"], anchor="w").pack(fill="x", padx=8, pady=(6, 2))
        for path, pg, ctx in res[:10]:
            lb = tk.Label(self.docs, text=f" {os.path.basename(path)} — გვ. {pg}:  …{ctx}…", bg=CARD, fg=TEXT,
                          image=icons.icon(A, "doc", 14, BLUE), compound="left",
                          font=A.f["small"], anchor="w", justify="left", wraplength=560, cursor="hand2")
            lb.pack(fill="x", padx=8, pady=1)
            lb.bind("<Button-1>", lambda e, p=path: ud.open_path(p))
        if len(res) > 10:
            tk.Label(self.docs, text=f"… და კიდევ {len(res) - 10}", bg=CARD, fg=MUTED, font=A.f["tiny"]).pack(anchor="w", padx=8)
        tk.Frame(self.docs, bg=CARD, height=4).pack()

    # ---------------------------------------------------------------- მონიშვნა / გადასვლა
    # ---------------------------------------------------------------- მონიშვნა (მხოლოდ ნაპოვნი სიმბოლოები)
    # ადრე მთელი ველი იცვლიდა ფერს; ახლა მარკერივით ფერდება მხოლოდ ნაპოვნი ფრაზა:
    #   Text — ტეგით; Entry — საკუთარი მონიშვნით (exportselection=0, რომ რამდენიმე ველი ერთდროულად ჩანდეს);
    #   Label — დროებითი Text-ის „გადაკვრით“ ზუსტად იმავე ადგილას, იმავე შრიფტით (დახურვისას ქრება).
    def _mark_all(self):
        by_w = {}
        for w, a, b, txt in self.hits:
            by_w.setdefault(w, []).append((a, b, txt))
        self._overlay = {}
        for w, spans in by_w.items():
            try:
                if isinstance(w, tk.Text):
                    self._marked.append((w, "text", None))
                    for a, b, _ in spans:
                        w.tag_add("find_hl", f"1.0 + {a} chars", f"1.0 + {b} chars")
                    w.tag_configure("find_hl", background=self.HL)
                    w.tag_configure("find_cur", background=self.HL_CUR)
                    w.tag_raise("find_hl"); w.tag_raise("find_cur")
                elif isinstance(w, (tk.Entry, ttk.Combobox)):
                    # ადრე აქ ველის მონიშვნა (selection) იყო, მაგრამ Windows-ზე Tk მას მხოლოდ აქტიურ ველში ხატავს —
                    # ძებნისას კი აქტიური ძებნის ველია, ამიტომ ფერი არ ჩანდა. ახლა — იგივე „გადაკრული“ ფენა.
                    ov = self._entry_overlay(w, spans)
                    if ov is not None:
                        self._overlay[w] = ov
                        self._marked.append((w, "label", ov))
                elif isinstance(w, tk.Label):
                    ov = self._label_overlay(w, spans)
                    if ov is not None:
                        self._overlay[w] = ov
                        self._marked.append((w, "label", ov))
            except tk.TclError:
                pass

    def _label_overlay(self, lab, spans):
        """Label-ის ზემოთ დროებითი „გადაკრული“ იგივე ტექსტით, ნაპოვნი ნაწილი ფერადი.
        ერთხაზიანი წარწერა — ნაწილებად დაყოფილი ჩვეულებრივი Label-ები (შრიფტი ზუსტად იგივე რჩება;
        Text-ში Windows შრიფტს ოდნავ სხვაგვარად, თხლად ხატავდა); მრავალხაზიანი — Text."""
        if not lab.winfo_ismapped() or lab.winfo_width() < 4:
            return None
        txt = spans[0][2]
        wrapl0 = int(float(str(lab.cget("wraplength")) or 0))
        try:
            fits = tkfont.Font(font=lab.cget("font")).measure(txt) <= (wrapl0 or 10 ** 6)
        except Exception:
            fits = False
        if "\n" not in txt and fits:
            return self._seg_overlay(lab, spans)
        bd = int(float(str(lab.cget("borderwidth")) or 0)) + int(float(str(lab.cget("highlightthickness")) or 0))
        padx = int(float(str(lab.cget("padx")) or 0)) + bd
        pady = int(float(str(lab.cget("pady")) or 0)) + bd
        extra = max(0, lab.winfo_height() - lab.winfo_reqheight())
        anchor = str(lab.cget("anchor"))
        if "n" not in anchor and "s" not in anchor:      # ვერტიკალურად ცენტრში
            pady += extra // 2
        elif "s" in anchor:
            pady += extra
        wrapl = int(float(str(lab.cget("wraplength")) or 0))
        ov = tk.Text(lab.master, font=lab.cget("font"), bg=lab.cget("bg"), fg=lab.cget("fg"), bd=0,
                     highlightthickness=0, relief="flat", padx=padx, pady=pady, width=1, height=1,
                     insertwidth=0, spacing1=0, spacing2=0, spacing3=0,
                     wrap="word" if wrapl else "none", cursor=lab.cget("cursor") or "", takefocus=0)
        ov._no_round = True
        ov.insert("1.0", txt)
        just = str(lab.cget("justify"))
        if just == "left" and ("e" in anchor or anchor == "center") and "\n" not in txt and not wrapl:
            just = "right" if "e" in anchor else "center"
        ov.tag_add("j", "1.0", "end"); ov.tag_configure("j", justify=just)
        for a, b, _ in spans:
            ov.tag_add("find_hl", f"1.0 + {a} chars", f"1.0 + {b} chars")
        ov.tag_configure("find_hl", background=self.HL)
        ov.tag_configure("find_cur", background=self.HL_CUR)
        ov.configure(state="disabled")
        # Text-ს Label-ზე ოდნავ მეტი ადგილი სჭირდება — თორემ ბოლო სიმბოლო ეჭრებოდა („…-61“ → „…-6“)
        grow = 10
        ov.place(in_=lab, x=-grow // 2 if just == "center" else 0, y=0, relwidth=1, relheight=1, width=grow)
        ov.lift(lab)
        self.app.rounder.relift(lab)              # მომრგვალებული კუთხეები ფენის ზემოთ რჩება
        # დაწკაპუნება „გადაკრულზე“ — როგორც თავად Label-ზე (მაგ. ფაილის ასარჩევი ველი)
        ov.bind("<Button-1>", lambda e, l=lab: l.event_generate("<Button-1>", x=e.x, y=e.y))
        return ov

    def _entry_overlay(self, w, spans):
        """შევსებული ველის ტექსტის თავზე — იგივე ტექსტი ნაწილებად (ნაპოვნი შეფერილი). ველზე დაწკაპუნებისას
        ფენა ქრება და კურსორი იქ დგება, სადაც დააწკაპუნეთ — ველი ჩვეულებრივად რედაქტირდება."""
        if not w.winfo_ismapped() or w.winfo_width() < 8:
            return None
        try:
            if float(w.xview()[0]) > 0:            # ველი გადახვეულია (გრძელი ტექსტი) — პოზიცია აღარ ემთხვევა
                w.xview_moveto(0)
                if float(w.xview()[0]) > 0:
                    return None
        except tk.TclError:
            return None
        if isinstance(w, tk.Entry):
            ins = int(float(str(w.cget("borderwidth")) or 0)) + int(float(str(w.cget("highlightthickness")) or 0))
            bg, fg, font = w.cget("bg"), w.cget("fg"), w.cget("font")
            place = dict(x=ins + 1, y=ins, relwidth=1, width=-(2 * ins + 2), relheight=1, height=-2 * ins)
        else:                                          # ttk.Combobox: ისარი მარჯვნივ არ უნდა დაიფაროს
            st = ttk.Style()
            bg = st.lookup("TCombobox", "fieldbackground") or "white"
            fg = st.lookup("TCombobox", "foreground") or TEXT
            font = w.cget("font") or self.app.f["entry"]
            place = dict(x=4, y=3, relwidth=1, width=-26, relheight=1, height=-6)
        fr = self._seg_frame(w, spans, bg, fg, font, "w", 0, place)

        def to_edit(e, w=w, fr=fr):
            x = e.x_root - w.winfo_rootx()
            self._overlay.pop(w, None)
            fr.destroy()
            w.focus_set()
            try:
                w.icursor(f"@{x}")
            except tk.TclError:
                pass
        for c in [fr] + list(fr.winfo_children()) + [g for ch in fr.winfo_children() for g in ch.winfo_children()]:
            c.unbind("<Button-1>")
            c.bind("<Button-1>", to_edit)
            c.configure(cursor="xterm")
        return fr

    def _seg_overlay(self, lab, spans):
        bg, fg, font = lab.cget("bg"), lab.cget("fg"), lab.cget("font")
        bd = int(float(str(lab.cget("borderwidth")) or 0)) + int(float(str(lab.cget("highlightthickness")) or 0))
        padx = int(float(str(lab.cget("padx")) or 0)) + bd
        anchor = str(lab.cget("anchor"))
        fr = self._seg_frame(lab, spans, bg, fg, font, anchor, padx, dict(x=0, y=0, relwidth=1, relheight=1))
        fr.configure(cursor=lab.cget("cursor") or "")
        for w in [fr] + list(fr.winfo_children()) + [g for ch in fr.winfo_children() for g in ch.winfo_children()]:
            w.bind("<Button-1>", lambda e, l=lab: l.event_generate("<Button-1>"))
        return fr

    def _seg_frame(self, target, spans, bg, fg, font, anchor, padx, place):
        """ტექსტი ნაწილებად (ჩვეულებრივი Label-ები — შრიფტი ზუსტად იგივეა), ნაპოვნი ნაწილი შეფერილი;
        ჩარჩო ზუსტად target-ის თავზე დგება."""
        fr = tk.Frame(target.master, bg=bg, bd=0, highlightthickness=0)
        fr._no_round = True
        inner = tk.Frame(fr, bg=bg)
        txt = spans[0][2]
        segs, pos = {}, 0
        for a, b, _ in sorted(spans):
            if a < pos:
                continue
            if a > pos:
                tk.Label(inner, text=txt[pos:a], bg=bg, fg=fg, font=font, bd=0, padx=0, pady=0).pack(side="left")
            l = tk.Label(inner, text=txt[a:b], bg=self.HL, fg=TEXT, font=font, bd=0, padx=0, pady=0)
            l._no_round = True                    # მარკერი — კუთხეების გარეშე (სწრაფად იცვლება)
            l.pack(side="left"); segs[(a, b)] = l
            pos = b
        if pos < len(txt):
            tk.Label(inner, text=txt[pos:], bg=bg, fg=fg, font=font, bd=0, padx=0, pady=0).pack(side="left")
        if anchor in ("w", "nw", "sw"):
            inner.place(relx=0, x=padx, rely=0.5, anchor="w")
        elif anchor in ("e", "ne", "se"):
            inner.place(relx=1, x=-padx, rely=0.5, anchor="e")
        else:
            inner.place(relx=0.5, rely=0.5, anchor="center")
        fr.place(in_=target, **place)
        fr.lift(target)
        self.app.rounder.relift(target)           # ველის მომრგვალებული კუთხეები ფენის ზემოთ რჩება
        fr.segs = segs
        return fr

    def _unmark(self):
        for w, kind, data in reversed(self._marked):
            try:
                if not w.winfo_exists():
                    continue
                if kind == "text":
                    w.tag_remove("find_hl", "1.0", "end"); w.tag_remove("find_cur", "1.0", "end")
                elif kind == "entry":
                    w.selection_clear()
                    if data:
                        w.configure(**data)
                elif kind == "label":
                    data.destroy()
            except tk.TclError:
                pass
        self._marked = []
        self._overlay = {}

    def step(self, d):
        if not self.hits:
            return
        if 0 <= self.cur < len(self.hits):
            self._current(self.hits[self.cur], False)
        self.cur = (self.cur + d) % len(self.hits)
        hit = self.hits[self.cur]
        self._current(hit, True)
        self.count.configure(text=f"ეკრანზე: {self.cur + 1}/{len(self.hits)}")
        w = hit[0]
        p = w
        while p is not None:
            if p in self.app.scrollables:
                p.scroll_into_view(w)
                break
            p = p.master

    def _current(self, hit, on):
        """მიმდინარე შედეგი — ნარინჯისფრად, დანარჩენი — ყვითლად."""
        w, a, b, _ = hit
        try:
            ov = getattr(self, "_overlay", {}).get(w)
            if ov is not None and hasattr(ov, "segs"):
                seg = ov.segs.get((a, b))
                if seg is not None:
                    seg.configure(bg=self.HL_CUR if on else self.HL)
            elif isinstance(w, tk.Text) or ov is not None:
                t = ov if ov is not None else w
                rng = (f"1.0 + {a} chars", f"1.0 + {b} chars")
                if on:
                    t.tag_add("find_cur", *rng)
                    t.see(rng[0])
                else:
                    t.tag_remove("find_cur", *rng)
            elif isinstance(w, (tk.Entry, ttk.Combobox)) and on:
                w.xview(max(0, a - 3))              # ფენა ვერ დაიდო (გრძელი ტექსტი) — მაინც ვაჩვენებთ ადგილს
        except tk.TclError:
            pass



# ---------------------------------------------------------------- მომრგვალებული კუთხეები (ყველა ღილაკი/ველი)
_COLOR_KEYS = {"bg", "background", "highlightbackground", "highlightcolor", "highlightthickness", "state", "style",
               "disabledbackground", "readonlybackground", "selectcolor", "activebackground"}
_ROUNDER = None
_orig_configure = tk.Misc.configure


def _configure_hook(self, cnf=None, **kw):
    """ვიჯეტის ფერის შეცვლისას (სტატუსი, მაუსის მიტანა, ფოკუსი…) მისი მომრგვალებული კუთხეებიც მაშინვე
    იცვლება — ადრე კუთხეები 0.25 წამში ერთხელ მოწმდებოდა და ამ შუალედში ძველ ფერში ჩანდა („სიმბოლოები“)."""
    res = _orig_configure(self, cnf, **kw)
    if _ROUNDER is not None and (kw or isinstance(cnf, dict)) and not getattr(self, "_corner", False):
        keys = set(kw) | (set(cnf) if isinstance(cnf, dict) else set())
        if keys & _COLOR_KEYS:
            _ROUNDER.touch(self)
    return res


tk.Misc.configure = tk.Misc.config = _configure_hook

_orig_deletecommand = tk.Misc.deletecommand


def _safe_deletecommand(self, name):
    """v50: ვიჯეტი თავისივე after()-ის შიგნით იშლება (რბილი გაქრობის ბოლოს) → Python 3.15-ის tkinter after-ის
    დასრულებისას ბრძანებას უკვე წაშლილ ვიჯეტზე შლის და „'NoneType' object has no attribute 'remove'“ ვარდებოდა."""
    if getattr(self, "_tclCommands", None) is None:
        try:
            self.tk.deletecommand(name)
        except tk.TclError:
            pass
        return
    try:
        _orig_deletecommand(self, name)
    except ValueError:
        pass


tk.Misc.deletecommand = _safe_deletecommand


class Rounder:
    """მომრგვალებული ბარათები, ფილები, ველები და ფერადი წარწერები.

    v57 — ხატვის ახალი წესი. ადრე ყოველი მომრგვალებული ელემენტის ოთხ კუთხეზე ცალკე პატარა ფანჯარა (Label
    სურათით) იდებოდა: პროგრამაში ~470 ასეთი ფანჯარა იყო (ყველა ელემენტის ~40%). Windows თითოეულ ფანჯარას
    ცალკე ხატავს, ამიტომ გაშვებისას, აკეცვისას და ეკრანის გადართვისას ბარათები ნაწილ-ნაწილ, შავად ჩნდებოდა,
    ფერის ყოველი ცვლილებისას კი კუთხეები თავიდან იხატებოდა და წამიერად ძველ ფერში რჩებოდა („სიმბოლოები“).
    ახლა თავად ელემენტის ფანჯარას აქვს მომრგვალებული ფორმა (Windows-ის „ფანჯრის არე“, SetWindowRgn): კუთხეში
    ის, რაც ქვეშაა (მშობელი, ჩრდილი), Windows-ის მიერ ავტომატურად ჩანს. დამატებითი ფანჯარა აღარ არსებობს,
    ფერის შეცვლა კუთხეებს აღარ ეხება, ხატვა კი ერთ ნაბიჯად ხდება. გამონაკლისი: `_no_round = True`."""
    IMG_MAX = 3000

    def __init__(self, app):
        global _ROUNDER
        _ROUNDER = self
        self.app = app
        self.items = {}                      # ვიჯეტი → [რადიუსი, ბოლო ზომა (w, h)]
        self.imgs = {}                       # (თავსებადობა — toggle_theme ასუფთავებს)
        self.cb_imgs = None
        self._api = None
        if ud.IS_WIN:
            try:
                import ctypes
                from ctypes import wintypes
                g, u = ctypes.windll.gdi32, ctypes.windll.user32
                g.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
                g.CreateRoundRectRgn.restype = wintypes.HRGN
                g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
                u.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
                u.SetWindowRgn.restype = ctypes.c_int
                self._api = (g, u)
            except Exception:
                self._api = None
        app.after(300, self._discover)

    # -------------------------------------------------- მოსანიშნი კვადრატი (Checkbutton)
    def _checkbox_imgs(self):
        if self.cb_imgs:
            return self.cb_imgs
        out = []
        for on in (False, True):
            def draw_cb(on=on):
                from PIL import Image, ImageDraw
                S, n = 4, 18
                pic = Image.new("RGBA", (n * S, n * S), (0, 0, 0, 0))
                d = ImageDraw.Draw(pic)
                d.rounded_rectangle([S, S, (n - 1) * S, (n - 1) * S], radius=5 * S,
                                    fill=theme.bg(BLUE if on else "#FFFFFF"), outline=theme.bg(BLUE if on else "#9AA9BC"),
                                    width=int(1.6 * S))
                if on:
                    d.line([(5 * S, 9.5 * S), (8 * S, 12.5 * S), (13.5 * S, 6 * S)], fill="#FFFFFF", width=int(2.2 * S), joint="curve")
                return pic.resize((n, n), Image.LANCZOS)
            out.append(theme.photo(self.app, draw_cb))
        self.cb_imgs = out
        return out

    # -------------------------------------------------- რომელი ელემენტი მრგვალდება
    def _hex(self, w, c):
        c = str(c)
        if c.startswith("#") and len(c) == 7:
            return c.upper()
        try:
            r, g, b = w.winfo_rgb(c)
            return "#%02X%02X%02X" % (r // 257, g // 257, b // 257)
        except Exception:
            return None

    def _wants(self, w):
        if getattr(w, "_no_round", False):
            return None
        if getattr(w, "_round_r", None):                 # ბარათები/ფილები/ჩრდილები — რადიუსი მითითებულია
            return w._round_r
        cls = w.winfo_class()
        try:
            if cls in ("Entry", "TCombobox"):
                return 5
            if cls == "Text":
                hl = int(float(str(w.cget("highlightthickness"))))
                return 5 if hl > 0 or self._hex(w, w.cget("bg")) != self._hex(w, w.master.cget("bg")) else None
            if cls == "Label":
                # ფერადი წარწერა (სტატუსის ნიშანი, გაფრთხილება, ჩასაგდები ველი, ამოჭრილი სურათი ჩარჩოთი)
                hl = int(float(str(w.cget("highlightthickness"))))
                if hl > 0 or self._hex(w, w.cget("bg")) != self._hex(w, w.master.cget("bg")):
                    return 8
        except Exception:
            return None
        return None

    # -------------------------------------------------- ფორმა
    def _apply(self, w, force=False):
        it = self.items.get(w)
        if it is None:
            return
        try:
            ww, hh = w.winfo_width(), w.winfo_height()
        except tk.TclError:
            return
        if (ww, hh) == it[1] and not force:
            return
        it[1] = (ww, hh)
        if self._api is None or ww < 3 or hh < 3:
            return
        r = max(2, min(it[0], ww // 2, hh // 2))
        try:
            g, u = self._api
            rgn = g.CreateRoundRectRgn(0, 0, ww + 1, hh + 1, 2 * r, 2 * r)
            if rgn and not u.SetWindowRgn(w.winfo_id(), rgn, True):
                g.DeleteObject(rgn)                     # წარმატებისას რეგიონი Windows-ს ეკუთვნის
        except Exception:
            pass

    def _add(self, w, r):
        self.items[w] = [r, None]
        w.bind("<Configure>", lambda e, w=w: self._apply(w) if e.widget is w else None, add="+")
        w.bind("<Destroy>", lambda e, w=w: self.items.pop(w, None) if e.widget is w else None, add="+")
        self._apply(w)
        iw = getattr(w, "_rc_inner", None)               # ფილა/ბარათი: ჩარჩო (გარე) + შიგთავსი (1px-ით შიგნით)
        if iw is not None and iw not in self.items and not getattr(iw, "_no_round", False):
            self._add(iw, max(2, r - 1))

    # -------------------------------------------------- აღმოჩენა
    def _walk(self, w):
        yield w
        for ch in w.winfo_children():
            yield from self._walk(ch)

    def _hidden_screens(self):
        a = self.app
        try:
            cur = a.current
            return {fr for fr in a._screens() if fr is not cur}
        except Exception:
            return set()

    def _walk_live(self, root=None):
        """ხილული ვიჯეტები: მიმდინარე ეკრანი + ღია ფანჯრები (დამალული ეკრანების გარეშე)."""
        hid = self._hidden_screens()

        def walk(w):
            if w in hid:
                return
            yield w
            for ch in w.winfo_children():
                yield from walk(ch)
        return walk(root or self.app)

    def sync(self, frame):
        """ეკრანი ახლა გამოჩნდება — მისი ახალი ელემენტები ახლავე (_show-იდან, გამოჩენამდე)."""
        try:
            self._discover_in(self._walk(frame))
        except Exception:
            pass

    def _discover(self):
        if scrolling(0.4):
            self.app.after(900, self._discover)
            return
        try:
            self._discover_in(self._walk_live())
        except Exception:
            pass
        self.app.after(900, self._discover)

    def _discover_in(self, widgets):
        for w in widgets:
            if w in self.items:
                continue
            try:
                if w.winfo_class() == "Checkbutton" and str(w.cget("indicatoron")) not in ("0", "false"):
                    off, on = self._checkbox_imgs()
                    bg = w.cget("bg")
                    w.configure(indicatoron=0, image=off, selectimage=on, compound="left", relief="flat",
                                offrelief="flat", overrelief="flat", bd=0, selectcolor=bg, activebackground=bg,
                                padx=4, cursor="hand2")
                    w._no_hover = True
                    self.items[w] = [0, (0, 0)]
                    continue
            except tk.TclError:
                continue
            r = self._wants(w)
            if r:
                self._add(w, r)

    # -------------------------------------------------- ძველი ინტერფეისი (გამოძახებები სხვა ადგილებიდან)
    def touch(self, w):
        """ვიჯეტის ფერი/მდგომარეობა შეიცვალა. ფორმას ფერი არ ეხება — მხოლოდ ახალი ფერადი წარწერა ემატება."""
        if w in self.items:
            return
        try:
            if w.winfo_class() == "Label":
                r = self._wants(w)
                if r:
                    self._add(w, r)
        except (tk.TclError, RuntimeError):
            pass

    def _paint(self, w):
        if w in self.items:
            self._apply(w)

    def relift(self, w):
        pass

    def _hide(self, w):
        pass


class App(BaseTk):
    def __init__(self):
        super().__init__()
        _APP[0] = self                           # v46: თანამედროვე დიალოგები/მენიუები (PopMenu, MsgDialog)
        # v36: ფანჯარა აშენების დროს დამალულია. ადრე state("zoomed") მას მაშინვე აჩენდა — ჯერ ცარიელი თეთრი
        # ფანჯარა მთელ ეკრანზე, შემდეგ (alpha 0) ქრებოდა და მხოლოდ შემდეგ ჩნდებოდა ფილები. ახლა ფანჯარა
        # გამოჩნდება ერთხელ — უკვე დახატული, რბილად (იხ. main → _reveal).
        self.withdraw()
        try:                                     # v39: ფონური შემოწმება (fonuri.py) ამით იგებს, რომ პროგრამა ღიაა
            import fonuri
            fonuri.hold_mutex()
        except Exception:
            pass
        ud.ensure()
        self.settings = ud.load_settings()
        # დღის/ღამის რეჟიმი (theme.py) — ვიჯეტების აწყობამდე, რომ პირველივე კადრი სწორ ფერებში დაიხატოს
        theme.install(self, self.settings.get("theme", "light"))
        self._perf = None
        if self.settings.get("perf_log"):              # დიაგნოსტიკა (perf.py) — ჩვეულებრივ გამორთულია
            try:
                import perf
                self._perf = os.path.join(ud.DATA_DIR, "perf.log")
                perf.start(self, self._perf)
            except Exception:
                self._perf = None
        self.title("გენერაცია")
        self.configure(bg=BG)
        self.geometry("1360x780")
        self.minsize(1100, 640)
        if ud.IS_WIN:
            try:
                # default= — ხატულა ყველა შემდგომ ფანჯარასაც (დიალოგები, შეტყობინებები) ავტომატურად ედება
                self.iconbitmap(default=ud.ICON)
            except Exception:
                pass
        self.files = []          # [{"path", "kind", "row", "badge"}]
        self.extra = {}
        self.q = queue.Queue()
        self.worker = Worker()
        self.gen = 0                 # ფაილების ნაკრების „ვერსია“ — მოძველებული შედეგი არ ჩაიწერება
        self._proc_after = None
        self._jobs = 0               # რიგში/მიმდინარე დამუშავებების რაოდენობა (ღილაკის მდგომარეობისთვის)
        self._img = None
        self._filling = False
        self._fonts()
        self.hist = {}           # StringVar-ის სახელი → History (Ctrl+Z / Ctrl+Y)
        self.scrollables = []    # გადახვევადი ტილოები (მაუსის რგოლი / თაჩპადი)
        self._wacc = 0.0
        self._cover = None           # გადასვლისას ძველი ეკრანის ფოტო (იხ. _show)
        self._footers = []           # დოკუმენტების სიის ქვედა ნაწილები (DocsFooter) — საერთო მიმდინარეობა
        self.current = None          # ხილული ეკრანი (ყველა ეკრანი დადებულია ერთმანეთზე — იხ. _show)
        self._build()
        self._build_home()
        self.letter = LetterView(self)
        self.send = SendView(self)
        self.swap = SwapView(self)
        self.round2 = Round2(self)
        self.findbar = FindBar(self)
        self._edit_bindings()
        self.show_home()
        self.after(100, self._poll)
        # გ15: სკანის წაკითხვის (OCR) მიმდინარეობა ფაილის სტრიქონის ქვეშ თხელი ზოლით
        self._prog, self._prog_rows, self._prog_bars = {}, {}, {}
        engine.on_progress = lambda path, done, total, starting: self._prog.__setitem__(
            path_key(path), (done, total, starting, time.perf_counter()))
        self.after(120, self._prog_tick)
        self.after(600, self._startup_checks)
        self.after(1500, self._premap_screens)
        self._hover_setup()
        self.rounder = Rounder(self)
        # v57: ჩაკეცვა-აკეცვა — ეკრანების ზომა „იყინება“ და აკეცვისას ყველაფერი ერთიანად იხატება (იხ. _on_unmap)
        self._frozen = None
        self.bind("<Unmap>", lambda e: self._on_unmap() if e.widget is self else None, add="+")
        self.bind("<Configure>", lambda e: self._on_root_conf(e) if e.widget is self else None, add="+")

    def _on_unmap(self):
        """ჩაკეცვა. Windows ჩაკეცილ ფანჯარას ზომას 0×0-მდე უმცირებს და აკეცვისას Tk ჯერ 0×0-ზე, მერე ისევ სრულ
        ზომაზე ალაგებს ყველა ელემენტს — ასობით ელემენტის ხელახალი განლაგება და გადახატვა ~0.3–0.7 წმ გრძელდებოდა
        (აკეცვისას ფილები შავად, ნაწილ-ნაწილ ჩნდებოდა, ზოგჯერ აკეცვა „არ ხდებოდა“). v57: ჩაკეცვისას ეკრანებს
        ზომა ფიქსირდება (პიქსელებში) — 0×0 მათ აღარ ეხება და აკეცვისას არაფერი ლაგდება თავიდან."""
        try:
            if self.wm_state() != "iconic" or self._frozen:
                return
            w, h = self.winfo_width(), self.winfo_height()
            if w < 50 or h < 50:
                return
            self._frozen = (w, h)
            for fr in self._screens():
                if fr.winfo_manager():
                    # ფანჯრის გარეთ მდგარი (დამალული) ეკრანებიც ფიქსირდება — 0×0 არც მათ ეხება
                    fr.place(relx=0, x=0 if fr is self.current else -2 * w, rely=0, y=0, relwidth=0, relheight=0,
                             width=w, height=h)
        except tk.TclError:
            pass

    def _on_root_conf(self, e):
        """აკეცვა (ან ზომის შეცვლა) — ეკრანები ისევ ფანჯრის ზომას მიჰყვება; ზომა იგივეა → თავიდან არაფერი ლაგდება.
        შემდეგ ყველაფერი ერთიანად იხატება (paint_sync) — Windows-ის რიგ-რიგობით, ელემენტ-ელემენტ ხატვის ნაცვლად."""
        if not self._frozen or e.width < 50 or e.height < 50:
            return
        try:
            if self.wm_state() == "iconic":
                return
        except tk.TclError:
            return
        self._frozen = None
        try:
            for fr in self._screens():
                if fr is self.current:
                    self._unpark(fr)
                elif fr.winfo_manager():
                    self._park(fr)
        except tk.TclError:
            pass
        self._repaint_burst()

    def _premap_screens(self):
        """გაშვების შემდეგ, როცა მომხმარებელი არაფერს აჭერს — დანარჩენი ეკრანები სათითაოდ, ფანჯრის გარეთ (უხილავად)
        იდება: Windows მათ ელემენტებს წინასწარ ქმნის და ფილაზე პირველი დაჭერისას ეკრანი მყისიერად ჩნდება (ადრე
        პირველ გახსნას ~0.4–0.5 წმ სჭირდებოდა). გაშვებისას კი მხოლოდ მთავარი ეკრანი იქმნება — ფანჯარა სწრაფად ჩნდება."""
        if not getattr(self, "_input_hook", False):
            self._input_hook = True
            for ev in ("<ButtonPress>", "<KeyPress>"):
                self.bind_all(ev, lambda e: setattr(self, "_last_input", time.perf_counter()), add="+")
        pend = [fr for fr in self._screens() if fr is not self.current and not fr.winfo_manager()]
        if not pend:
            return
        busy = (time.perf_counter() - getattr(self, "_last_input", 0) < 0.8 or getattr(self, "_sec_drag", None)
                or self._frozen or getattr(self, "_trans", None) is not None)
        try:
            if self.wm_state() == "iconic":
                busy = True
        except tk.TclError:
            return
        if busy:
            self.after(400, self._premap_screens)
            return
        fr = pend[0]
        try:
            theme.ensure(fr)
            self._park(fr)
            rd = getattr(self, "rounder", None)
            if rd is not None:
                rd.sync(fr)
            self.update_idletasks()
        except tk.TclError:
            pass
        self.after(250, self._premap_screens)

    def _repaint_burst(self, ms=700):
        """აკეცვის შემდეგ ~0.7 წმ-ის განმავლობაში ყოველ ~15 მწმ-ში: Windows-მა რაც „გაასუფთავა“, Tk მას ახლავე,
        ერთიანად ხატავს (paint_sync) — და არა ელემენტ-ელემენტ, რიგ-რიგობით. Windows აკეცვის ანიმაციის ბოლოს
        ფანჯრის გამოსახულებას თავიდან ქმნის; ეს შემოწმება მაშინვე ამჩნევს და ავსებს (ცარიელზე ~1 მწმ)."""
        end = time.perf_counter() + ms / 1000

        def tick():
            try:
                if self.wm_state() == "iconic":
                    return
                paint_sync(self)
            except tk.TclError:
                return
            if time.perf_counter() < end:
                self.after(15, tick)
        self.after(1, tick)

    # ------------------------------------------------------------ შრიფტები / სტილი
    def _fonts(self):
        fam = "Sylfaen" if ud.IS_WIN else "DejaVu Sans"
        self.f = {k: (fam, *v) for k, v in {
            "base": (10,), "small": (9,), "smallb": (9, "bold"), "entry": (11,), "h1": (16, "bold"),
            "h2": (12, "bold"), "btn": (12, "bold"), "fee": (11, "bold"), "tiny": (8,)}.items()}
        self.option_add("*Font", self.f["base"])
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Vertical.TScrollbar", background="#C9D2DE", troughcolor=BG, bordercolor=BG, arrowcolor=MUTED)
        for k, (bg, _, _) in ST.items():
            st.configure(f"{k}.TCombobox", fieldbackground=bg, background=CARD, arrowcolor=TEXT, padding=4,
                         bordercolor=BORDER, lightcolor=bg, darkcolor=bg)   # 1px ჩარჩო — მომრგვალებულ კუთხეებს რომ ემთხვეოდეს
            st.map(f"{k}.TCombobox", fieldbackground=[("readonly", bg), ("!disabled", bg)], bordercolor=[("focus", BLUE)],
                   lightcolor=[("focus", bg)], darkcolor=[("focus", bg)])
        st.configure("TCombobox", bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD, arrowcolor=TEXT, fieldbackground=CARD,
                     background=CARD, foreground=TEXT)
        # v57: მხოლოდ-ასარჩევ (readonly) ჩამოსაშლელს clam-ის ნაცრისფერი ფონი ჰქონდა — ღამის რეჟიმში ღია ზოლად
        # ჩანდა (მინდობილი პირის არჩევანი) და კუთხეები მას არ ემთხვეოდა
        st.map("TCombobox", bordercolor=[("focus", BLUE)], lightcolor=[("focus", CARD)], darkcolor=[("focus", CARD)],
               fieldbackground=[("readonly", CARD), ("!disabled", CARD)],
               selectbackground=[("readonly", CARD)], selectforeground=[("readonly", TEXT)],
               foreground=[("readonly", TEXT)])

    # ------------------------------------------------------------ UI
    def _btn(self, parent, text, cmd, bg=BLUE, active=BLUE_D, fg="white", font=None, **kw):
        """მომრგვალებული ღილაკი (ui.RButton — მთლიანად პროგრამა ხატავს; Windows-ის ღილაკი აღარ არის:
        მისი კუთხეები მაუსის მიტანისას/დაჭერისას ოთხკუთხა ჩარჩოდ და ღია „სიმბოლოებად“ ჩანდა)."""
        return RButton(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=active,
                       activeforeground=fg, font=font or self.f["base"], **kw)

    PROG_IDLE = 1.8          # წამი — ფონური ნაკადი ამდენ ხანს უქმადაა → დოკუმენტების წაკითხვა დასრულდა
    PAGE_SEC = 2.5           # ერთი სკანირებული გვერდის წაკითხვის საწყისი შეფასება (შემდეგ — გაზომილი საშუალო)

    def _reg_row(self, path, row):
        """ფაილის სტრიქონის რეგისტრაცია გ15-ის ზოლისთვის (სამივე ეკრანი)."""
        self._prog_rows.setdefault(path_key(path), []).append(row)

    def _prog_tick(self):
        """გ15: მიმდინარეობა — წაკითხული სკანირებული გვერდები / ყველა სკანირებული გვერდი; ზოლი მხოლოდ წინ მიიწევს
        (გვერდის კითხვისას შემდეგი ზღვრისკენ ნელა „ცოცავს“), ქრება ფონური დამუშავების სრულად დასრულებისას.
        v39: ზოლი ერთია **ყველა დოკუმენტზე** — დოკუმენტების სიის ქვეშ (DocsFooter). ადრე ზოლი კონკრეტული ფაილის
        სტრიქონის ქვეშ იდგა და ისე ჩანდა, თითქოს მხოლოდ ის (მაგ. ხელშეკრულება) მუშავდებოდა."""
        try:
            all_done = self.worker.idle_for() > self.PROG_IDLE
            times = []
            for key, (done, total, starting, t) in list(self._prog.items()):
                st = self._prog_bars.setdefault(key, {}).setdefault("_st", {"seen": None, "t0": None, "times": []})
                stamp = (done, total, starting, t)
                if st["seen"] != stamp:
                    if starting:
                        st["t0"] = t
                    elif st["t0"]:
                        st["times"] = (st["times"] + [t - st["t0"]])[-6:]
                        st["t0"] = None
                    st["seen"] = stamp
                times += st["times"]
            page_sec = (sum(times) / len(times)) if times else self.PAGE_SEC
            for foot in list(self._footers):
                try:
                    if not foot.winfo_exists():
                        self._footers.remove(foot)
                        continue
                except tk.TclError:
                    continue
                keys = foot.keys()
                mine = [self._prog[k] for k in keys if k in self._prog]
                if all_done or not mine:
                    foot.finish()
                    continue
                d = sum(x[0] for x in mine)
                tot = sum(max(1, x[1]) for x in mine)
                starting = any(x[2] for x in mine)
                stamp = tuple(sorted(mine))
                fresh = stamp != foot._stamp
                foot._stamp = stamp
                foot.progress(d, tot, starting, fresh, page_sec)
            if all_done:
                self._prog.clear()
                self._prog_bars.clear()
        except Exception:
            log_error(traceback.format_exc())
        self.after(120, self._prog_tick)

    CLEAR_MS = 380

    def _smooth_clear(self, screen, then):
        """„↺ ახალი ქეისი“ (v36): ჯერ ფორმა რბილად ადის თავში (თუ ჩასქროლილია), შემდეგ შიგთავსი — ველების
        ტექსტი და ფერადი ფონი, სტატუსის ნიშნები, ფაილების სია, გადახედვა — ერთი, საერთო ანიმაციით
        (~0.38 წმ) ქრება და მხოლოდ ამის შემდეგ სუფთავდება. გასუფთავება აღარაფერს ცვლის ეკრანზე — ყველაფერი
        უკვე ჩამქრალია. ადრე თითო ვიჯეტს თავისი ცალკე ანიმაცია ჰქონდა (ათობით ტაიმერი ერთდროულად — ლაგი),
        ფერადი ფონი კი გასუფთავების შემდეგ ცალკე ქრებოდა — ორ ეტაპად, „თავიდან ჩატვირთვის“ შეგრძნებით."""
        if getattr(screen, "_clearing", False):
            return
        cv = getattr(screen, "canvas", None)
        if isinstance(cv, ScrollArea) and cv.off > 1:
            screen._clearing = True

            def wait(n=0):
                if cv.off <= 1 or n > 60:
                    screen._clearing = False
                    if cv.off > 1:                       # (ვერ ავიდა — მაშინვე, ანიმაციის გარეშე)
                        cv.yview_moveto(0)
                    self._smooth_clear(screen, then)
                else:
                    self.after(16, lambda: wait(n + 1))
            cv.scroll_to(0)
            wait()
            return
        items = []                                   # (ვიჯეტი, ოფცია, საბოლოო ფერი)

        def add(w, o, dst):
            items.append((w, o, dst))

        def walk(w):
            for c in w.winfo_children():
                try:
                    if isinstance(c, tk.Entry):
                        if c.get():
                            add(c, "fg", WHITE_OR(c))
                        if _hexc(c, c.cget("bg")) != "#FFFFFF" and str(c.cget("state")) == "normal":
                            add(c, "bg", "#FFFFFF")
                    elif isinstance(c, tk.Text) and c.get("1.0", "end").strip():
                        add(c, "fg", c.cget("bg"))
                except tk.TclError:
                    pass
                walk(c)

        def WHITE_OR(c):
            return "#FFFFFF" if str(c.cget("state")) == "normal" else c.cget("bg")
        try:
            walk(screen)
            chips = list(getattr(screen, "chips", {}).values()) + list(getattr(screen, "schips", {}).values())
            recs = list(getattr(screen, "files", []))
            for sl in getattr(screen, "slots", []):
                chips += list(sl.chips.values()); recs += list(sl.files)
            for c in chips:
                if c.cget("text"):
                    add(c, "fg", CARD); add(c, "bg", CARD)
            for name in ("preview", "addressee", "cond_info", "rep_info", "dl_info"):
                w = getattr(screen, name, None)
                if isinstance(w, tk.Label) and w.cget("text") not in ("", "—"):
                    add(w, "fg", w.cget("bg"))
            for r in recs:
                stack = [r["row"]]
                while stack:
                    w = stack.pop(); stack += w.winfo_children()
                    if isinstance(w, RButton):
                        add(w, "bg", CARD); add(w, "fg", CARD)
                    elif isinstance(w, tk.Label):
                        add(w, "fg", CARD)
        except tk.TclError:
            items = []
        ban = getattr(screen, "banner", None)
        if isinstance(ban, BottomBanner):
            ban.hide()                                   # ზოლი ქვემოთ ჩადის — ფერების გაქრობასთან ერთად
        crop = getattr(screen, "crop_side", None)
        if crop is not None:
            crop.hide()
        for sl in getattr(screen, "slots", []):
            sl.crop.hide()
        if not items:
            then()
            return
        orig, tracks = [], []
        for w, o, dst in items:                          # ვიჯეტი, რომელსაც ეს ოფცია არ აქვს, გამოიტოვება
            try:
                val = w.cget(o)
                stepped = isinstance(w, RButton) or (o == "fg" and getattr(w, "_gname", None))
                tracks.append((w, o, _hexc(w, val), _hexc(w, dst), stepped))
                orig.append((w, o, val, dst))
            except (tk.TclError, ValueError):
                pass
        if not tracks:
            then()
            return
        screen._clearing = True
        for w, o, *_ in tracks:                          # სხვა (ძველი) ანიმაციები ამ ოფციებზე ჩერდება
            w.__dict__.setdefault("_anims", {})[o] = None
        t0 = time.perf_counter()

        def frame():
            t = min(1.0, (time.perf_counter() - t0) * 1000 / self.CLEAR_MS)
            e = t * t * (3 - 2 * t)
            cfg = {}
            for w, o, c0, c1, stepped in tracks:
                ee = round(e * 6) / 6 if stepped else e
                cfg.setdefault(w, {})[o] = _mix(c0, c1, ee)
            for w, kw in cfg.items():
                try:
                    w.configure(**kw)
                except tk.TclError:
                    pass
            try:
                self.update_idletasks()
            except tk.TclError:
                return
            if t < 1:
                self.after(16, frame)
            else:
                finish()

        def finish():
            screen._clearing = False
            try:
                then()
            except Exception:
                log_error(traceback.format_exc())
            for w, o, val, dst in orig:                  # ცარიელ ველებს ტექსტის ჩვეული ფერი უბრუნდება
                try:
                    if w.winfo_exists() and o == "fg" and isinstance(w, (tk.Entry, tk.Text, tk.Label)) \
                            and not isinstance(w, RButton) and w not in chips:
                        w.configure(fg=val)
                except tk.TclError:
                    pass
        frame()

    UNDO_SEC = 10

    NC_FADE = 320                    # „ახალი ქეისის“ ღილაკის / „დაბრუნების“ რბილი გაქრობა-გამოჩენა (მწმ)

    def _offer_undo(self, screen, snap):
        """„ახალი ქეისის“ შემდეგ 10 წამით „დაბრუნება“ — შემთხვევით გასუფთავებული ქეისი (ფაილები, ტიპები, ხელით
        შეცვლილი ველები, საფასური) ბრუნდება. ცარიელ ქეისზე არ ჩნდება.
        v46: „ახალი ქეისის“ ღილაკი რბილად ქრება (ზოლის ფერში იხსნება) და მის ადგილას რბილად ჩნდება „დაბრუნება“
        (ხატულა + რგოლი-უკუთვლა); ვადის გასვლისას — პირიქით. ღილაკი ადგილზე რჩება (უხილავი), ამიტომ ზოლში არაფერი
        გადაადგილდება და დაშორებები არ იცვლება."""
        old = getattr(screen, "_undo_btn", None)
        if old is not None:
            old._finish(instant=True)
        has = snap.get("files") or any(x["files"] for x in snap.get("slots", []))
        if not has:
            return
        nc = getattr(screen, "_nc_btn", None)
        head_bg = NAVY

        def restore():
            kill()
            screen._restore_case(snap)
            screen.status.configure(text="ქეისი დაბრუნდა — ფაილები ხელახლა მუშავდება…")

        ring = UndoRing(nc.master if nc is not None else screen.status.master, self.UNDO_SEC, restore,
                        lambda: kill(), size=30, tip="ქეისის დაბრუნება", alpha=0.0, dark=nc is not None)
        screen._undo_btn = ring

        def show_btn(instant=False):
            if nc is None:
                return
            try:
                nc._fade_tok = None              # მიმდინარე გაქრობა წყდება (სწრაფი ორმაგი დაჭერისას ღილაკი უხილავი რჩებოდა)
                for it in (nc._ic_item, nc._tx_item):
                    tk.Canvas.itemconfigure(nc, it, state="normal")
                nc.configure(state="normal")
                if instant:
                    nc.configure(bg="#2C4D78", fg="white")
                else:
                    fade_rbutton(nc, (head_bg, head_bg), ("#2C4D78", "#FFFFFF"), self.NC_FADE)
            except tk.TclError:
                pass

        def kill(instant=False):
            if getattr(screen, "_undo_btn", None) is ring:
                screen._undo_btn = None
            try:
                ring.tip.hide()
            except Exception:
                pass

            def gone():
                try:
                    ring.destroy()
                except tk.TclError:
                    pass
                show_btn(instant)
            if instant:
                gone()
            else:
                ring.fade(0.0, self.NC_FADE, gone)
        ring._finish = kill

        if nc is not None:
            def swap():
                if getattr(screen, "_undo_btn", None) is not ring:
                    if getattr(screen, "_undo_btn", None) is None:
                        show_btn(instant=True)       # „დაბრუნება“ უკვე გაუქმდა — ღილაკი არ უნდა დარჩეს უხილავი
                    return
                try:
                    nc.configure(state="disabled", disabledforeground=head_bg)
                    for it in (nc._ic_item, nc._tx_item):    # ხატულის კიდეები ფონზე მკრთალად მაინც ჩანდა
                        tk.Canvas.itemconfigure(nc, it, state="hidden")
                    ring.place(in_=nc, relx=0.5, rely=0.5, anchor="center")
                    tk.Misc.lift(ring)               # (Canvas.lift = ელემენტების ამოწევა — აქ ფანჯარა გვჭირდება)
                    ring.fade(1.0, self.NC_FADE)
                except tk.TclError:
                    pass
            fade_rbutton(nc, ("#2C4D78", "#FFFFFF"), (head_bg, head_bg), self.NC_FADE, swap)
        else:
            ring.pack(side="right", padx=(0, 6), pady=10)
            ring.fade(1.0, self.NC_FADE)

    def _banner(self, parent, before):
        """გაფრთხილებების ყვითელი ზოლი — სამივე ეკრანზე ერთნაირი (ფერი, შრიფტი, ადგილი: სამუშაო არის
        ქვედა ნაწილი, გადახვევის არის ქვემოთ — `before` არის ScrollArea). ყოველი სტრიქონი ცალკეა — ⚠ ხატულად."""
        return BottomBanner(parent, self.f["base"], parent.cget("bg"), before)

    def _status_label(self, bot, text):
        """ქვედა ზოლის სტატუსი. ადრე გრძელი ტექსტი (მაგ. „შენახულია: C:\…\წერილი.docx“) მთელ სიგანეს
        ითხოვდა და მარჯვნივ მდგარ ღილაკებს ავიწროებდა — „docflow-ის ნახვა“ ღილაკში ვეღარ ეტეოდა. ახლა
        სტატუსი მხოლოდ დარჩენილ ადგილს იკავებს (width=1) და საჭიროებისას მეორე სტრიქონზე გადადის."""
        # v36: ქვედა ზოლი სამივე ეკრანზე სუფთაა — სტატუსის ტექსტი აღარ ჩანს (ვიჯეტი რჩება, რომ კოდი,
        # რომელიც მას წერს, არ შეიცვალოს, მაგრამ ზოლში არ იდება). მომხმარებელს ზედმეტი წარწერები არ უნდა.
        lb = tk.Label(bot, text=text, bg=CARD, fg=MUTED, font=self.f["small"], anchor="w", justify="left", width=1)
        return lb

    def _menubtn(self, parent, text, **kw):
        """ჩამოსაშლელი მენიუს ღილაკი (ადრე tk.Menubutton) — იგივე RButton, menu=… configure-ით."""
        kw.setdefault("bg", "#2C4D78")
        kw.setdefault("fg", "white")
        kw.setdefault("activebackground", "#36598A")
        kw.setdefault("font", self.f["base"])
        return RButton(parent, text=text, **kw)

    def _fee_btn(self, parent, text, var, value, cmd, pady):
        """საფასურის ასარჩევი ღილაკი (ადრე tk.Radiobutton: Windows-ზე კუთხეებთან „კანტი“ ჩანდა)."""
        return RButton(parent, text=text, variable=var, value=value, command=cmd, width=14, pady=pady, padx=6,
                       font=self.f["fee"], bg=FEE_BG, fg=TEXT, selectcolor=FEE_SEL, activebackground="#DDE5F0",
                       radius=10)

    def _card(self, parent, title, color):
        outer = tk.Frame(parent, bg=BORDER)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        stripe = tk.Frame(inner, bg=color, height=5); stripe.pack(fill="x")
        # ბარათი მომრგვალებულია (ფილების მსგავსად): ჩარჩო, შიგთავსი, ზედა კუთხეებში — ფერადი ზოლი
        outer._round_r, outer._rc_inner, outer._rc_in = 10, inner, {"nw": stripe, "ne": stripe}
        hdr = tk.Frame(inner, bg=CARD); hdr.pack(fill="x", padx=14, pady=(8, 0))
        title_lbl = tk.Label(hdr, text=title, bg=CARD, fg=color, font=self.f["h2"])
        title_lbl.pack(side="left")
        body = tk.Frame(inner, bg=CARD)
        body.pack(fill="both", expand=True, padx=14, pady=(2, 12))
        return outer, body, hdr

    def _flat(self, parent, title, color):
        """v46: ბარათის „ბრტყელი“ ვარიანტი თეთრ ფანჯარაში (ჩარჩოს გარეშე) — იგივე სიგნატურა, რაც _card-ს."""
        outer = tk.Frame(parent, bg=CARD)
        hdr = tk.Frame(outer, bg=CARD); hdr.pack(fill="x", pady=(4, 0))
        tk.Label(hdr, text=title, bg=CARD, fg=color, font=self.f["h2"]).pack(side="left")
        body = tk.Frame(outer, bg=CARD)
        body.pack(fill="both", expand=True, pady=(2, 4))
        return outer, body, hdr

    def _build(self):
        # ---------- header
        self.order_root = tk.Frame(self, bg=BG)
        head = tk.Frame(self.order_root, bg=NAVY, height=60); head.pack(fill="x")
        self._btn(head, "⌂  მთავარი", self.show_home, bg="#2C4D78", active="#36598A",
                  padx=12, pady=6).pack(side="left", padx=(14, 0), pady=12)
        self._stage_head(head, "order")
        self._nc_btn = self._btn(head, "ახალი ქეისი", self.new_case, bg="#2C4D78", active="#36598A", icon="reset",
                                 padx=12, pady=6)
        self._nc_btn.pack(side="right", padx=(6, 18), pady=12)
        mb = self._menubtn(head, "ბრძანების შაბლონი  ▾", padx=12, pady=6, icon="template")
        self.template_menu(mb, ["order"])
        mb.pack(side="right", pady=12)

        # ---------- bottom bar
        bot = tk.Frame(self.order_root, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        bot.pack(side="bottom", fill="x")
        self.status = self._status_label(bot, "")
        self.btn_gen = self._btn(bot, "ბრძანების შექმნა", self.generate, bg=GREEN, active=GREEN_D,
                                 font=self.f["btn"], padx=26, pady=10)
        self.btn_gen.pack(side="right", padx=16, pady=10)

        body = tk.Frame(self.order_root, bg=BG); body.pack(fill="both", expand=True, padx=14, pady=12)

        # ---------- left: documents
        left = tk.Frame(body, bg=BG, width=350); left.pack(side="left", fill="y"); left.pack_propagate(False)
        c, b, _ = self._card(left, "დოკუმენტები", BLUE)
        c.pack(fill="both", expand=True)
        self.drop = tk.Label(b, text=drop_text("ხელშეკრულება, ამონაწერები, თავფურცელი, წერილი, მინდობილობა"),
                             bg="#EAF1FD", fg=BLUE, font=self.f["base"], cursor="hand2", wraplength=290,
                             highlightthickness=2, highlightbackground="#9DBCF0", pady=16)
        self.drop.pack(fill="x", pady=(6, 8))
        self.drop.bind("<Button-1>", lambda e: self.add_files())
        self.flist = tk.Frame(b, bg=CARD); self.flist.pack(fill="both", expand=True)
        if TkinterDnD:
            for w in (self.drop, self.flist, left):
                try:
                    w.drop_target_register(DND_FILES); w.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:
                    pass
        self.docs_foot = DocsFooter(b, self, lambda: [f["path"] for f in self.files], BLUE)
        self.docs_foot.pack(fill="x")
        # v43: „დამუშავება ▶“ ღილაკი მოხსნილია — დამუშავება ფაილების დამატებისას ავტომატურად იწყება (სხვა ეკრანებზეც
        # ასეა). ობიექტი რჩება (ეკრანზე არ ჩანს), რომ process()-ის „მუშავდება…“ მდგომარეობის კოდი არ შეიცვალოს.
        self.btn_proc = self._btn(b, "დამუშავება  ▶", self.process, font=self.f["btn"], pady=9)
        # დამუშავების ჟურნალი (OCR: …) ეკრანზე აღარ ჩანს (v36 — მინიმალისტური ინტერფეისი); ჩანაწერები რჩება
        self.log = tk.Text(b, height=5, wrap="word", bg="#F7F9FC", fg=MUTED, relief="flat", font=self.f["tiny"],
                           bd=0, padx=8, pady=6)

        # ---------- right: scrollable form
        right = tk.Frame(body, bg=BG); right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.canvas = cv = ScrollArea(right, BG)
        cv.pack(fill="both", expand=True)
        self.form = cv.inner
        self.scrollables.append(cv)

        F = self.form
        F.columnconfigure(0, weight=1, uniform="c"); F.columnconfigure(1, weight=1, uniform="c")
        # გაფრთხილებები — ქვემოთ (BottomBanner)
        self.banner = self._banner(right, cv)
        # fee
        self._build_fee(F).grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 10))
        # groups
        self.vars, self.entries, self.chips, self.tips = {}, {}, {}, {}
        g = self._group(F, "contract"); g.grid(row=2, column=0, sticky="nsew", padx=(0, 5), pady=(0, 10))
        g = self._group(F, "property"); g.grid(row=2, column=1, sticky="nsew", padx=(5, 0), pady=(0, 10))
        g = self._group(F, "app"); g.grid(row=3, column=0, sticky="nsew", padx=(0, 5), pady=(0, 10))
        col = tk.Frame(F, bg=BG); col.grid(row=3, column=1, sticky="nsew", padx=(5, 0), pady=(0, 10))
        self._group(col, "registry").pack(fill="x")
        self._build_point2(col).pack(fill="x", pady=(10, 0))
        self._build_persons(F).grid(row=4, column=0, columnspan=2, sticky="we", pady=(0, 10))
        self.reset_form()

    def _build_fee(self, parent):
        c, b, hdr = self._card(parent, "საფასური", NAVY)
        self.fee_warn = tk.Label(hdr, text="", bg=CARD, fg="#B42318", font=self.f["smallb"])
        self.fee_warn.pack(side="left", padx=10)
        self.fee = tk.StringVar(value="")
        row = tk.Frame(b, bg=CARD); row.pack(fill="x", pady=(6, 0))
        for letter, label in render.FEES:
            rb = self._fee_btn(row, f"{label}\n„{letter}“ ქვეპუნქტი", self.fee, letter, self._fee_changed, 8)
            rb.pack(side="left", padx=(0, 10), expand=True, fill="x")
        return c

    def _fee_changed(self):
        self.fee_warn.configure(text="")

    def _group(self, parent, key):
        title, color, fields = GROUPS[key]
        c, b, _ = self._card(parent, title, color)
        for k, label, width in fields:
            tk.Label(b, text=label, bg=CARD, fg=MUTED, font=self.f["small"]).pack(anchor="w", pady=(8, 1))
            row = tk.Frame(b, bg=CARD); row.pack(fill="x")
            v = tk.StringVar()
            if k == "oblig_num":
                e = ttk.Combobox(row, textvariable=v, width=width, font=self.f["entry"], style="empty.TCombobox")
            else:
                e = tk.Entry(row, textvariable=v, width=width, font=self.f["entry"], relief="flat", bd=0,
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
            chip = tk.Label(row, text="", font=self.f["smallb"], padx=7, pady=2, bg=CARD)
            if k == "address":          # გრძელი ტექსტი — ველი მთელ სიგანეზე
                # v39: ლექსიკონის ხატულა — სტატუსის მარჯვნივ (ველი | სტატუსი | ხატულა); ადრე ველსა და სტატუსს შორის იდგა
                self._lex_slot(row, self)
                chip.pack(side="right")
                e.pack(side="left", ipady=4, padx=(0, 8), fill="x", expand=True)
            else:
                e.pack(side="left", ipady=4, padx=(0, 8))
                chip.pack(side="left")
            self.tips[k] = Tooltip(chip)
            v.trace_add("write", lambda *a, kk=k: self._edited(kk))
            self.vars[k], self.entries[k], self.chips[k] = v, e, chip
            if k == "address":
                v.trace_add("write", lambda *a: self._lex_soon(self))
                e.bind("<FocusOut>", lambda ev: self._lex_check(self), add="+")
            if k == "contract_date":
                self.crop_side = SideCrop(b, row)          # ხელნაწერი თარიღის სურათი — ველის გვერდით
        return c

    def _build_point2(self, parent):
        c, b, _ = self._card(parent, "მე-2 პუნქტი  —  მისასვლელის პირობა", "#C2417A")
        self.cond_var = tk.BooleanVar(value=False)
        tk.Checkbutton(b, text="ხელშეკრულებაში არის მისასვლელის პირობა", variable=self.cond_var,
                       bg=CARD, activebackground=CARD, font=self.f["base"], anchor="w", highlightthickness=0,
                       command=self._cond_toggle).pack(anchor="w", pady=(6, 2))
        row = tk.Frame(b, bg=CARD); row.pack(fill="x")
        tk.Label(row, text="მისასვლელი ნაკვეთის ს.კ.:", bg=CARD, fg=MUTED, font=self.f["small"]).pack(side="left")
        self.cond_code = tk.StringVar()
        self.cond_entry = tk.Entry(row, textvariable=self.cond_code, width=FIELD_W, font=self.f["entry"], relief="flat",
                                   highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE)
        self.cond_entry.pack(side="left", padx=6, ipady=3)
        self.cond_info = tk.Label(b, text="", bg=CARD, fg=MUTED, font=self.f["small"], wraplength=420, justify="left")
        self.cond_info.pack(anchor="w", pady=(4, 0))
        return c

    def _cond_toggle(self):
        self.cond_entry.configure(state="normal" if self.cond_var.get() else "disabled")

    def _build_persons(self, parent):
        c, b, _ = self._card(parent, "განმცხადებელი / მესაკუთრეები / წარმომადგენელი", "#D9822B")
        tk.Label(b, text="სახელი გვარი ; პირადი ნომერი — თითო ხაზზე", bg=CARD, fg=MUTED,
                 font=self.f["small"]).pack(anchor="w", pady=(6, 2))
        self.persons = tk.Text(b, height=3, font=self.f["entry"], relief="flat", highlightthickness=1, padx=6, pady=4,
                               highlightbackground=BORDER, highlightcolor=BLUE, wrap="none",
                               undo=True, maxundo=-1, autoseparators=True)
        self.persons.pack(fill="x")
        self.persons.bind("<<Modified>>", self._persons_mod)
        self.rep_var = tk.BooleanVar(value=False)
        tk.Checkbutton(b, text="საქმეს ჰყავს წარმომადგენელი (მინდობილი პირი)", variable=self.rep_var,
                       bg=CARD, activebackground=CARD, highlightthickness=0, command=self._rep_toggle).pack(anchor="w", pady=(8, 0))
        self.rep_frame = tk.Frame(b, bg=CARD); self.rep_frame.pack(anchor="w", pady=(2, 0))
        tk.Label(self.rep_frame, text="სახელი გვარი:", bg=CARD, fg=MUTED, font=self.f["small"]).pack(side="left")
        self.rep_name = tk.StringVar(); self.rep_pn = tk.StringVar()
        for var, w in ((self.rep_name, 26), (self.rep_pn, 14)):
            if var is self.rep_pn:
                tk.Label(self.rep_frame, text="პირადი ნომერი:", bg=CARD, fg=MUTED, font=self.f["small"]).pack(side="left", padx=(8, 0))
            tk.Entry(self.rep_frame, textvariable=var, width=w, font=self.f["entry"], relief="flat", highlightthickness=1,
                     highlightbackground=BORDER, highlightcolor=BLUE).pack(side="left", padx=6, ipady=3)
            var.trace_add("write", lambda *a: self._preview())
        self.rep_entries = [w for w in self.rep_frame.winfo_children() if isinstance(w, tk.Entry)]
        self.rep_cands = ttk.Combobox(self.rep_frame, width=32, state="readonly")
        self.rep_cands.bind("<<ComboboxSelected>>", self._rep_pick)
        self.rep_info = tk.Label(b, text="", bg=CARD, fg=MUTED, font=self.f["small"], justify="left", anchor="w")
        self.rep_crop = tk.Label(b, bg=CARD, bd=0, highlightthickness=0)
        self.rep_crop._no_round = True              # კუთხეები სურათშივეა დახატული (rounded_crop)
        self._rep_img = None
        self.preview = tk.Label(b, text="", bg="#F2F6FD", fg=NAVY, wraplength=900, justify="left", anchor="w",
                                font=self.f["base"], padx=10, pady=6)
        self.preview.pack(fill="x", pady=(10, 0))
        return c

    def _legend(self, parent):
        f = tk.Frame(parent, bg=BG)
        for k, t in (("ok", "✔ დადასტურდა რამდენიმე დოკუმენტით"), ("single", "⚠ ერთი წყარო — გადახედეთ"),
                     ("conflict", "⚠ დოკუმენტები არ ემთხვევა"), ("missing", "✖ ვერ მოიძებნა — შეავსეთ"),
                     ("manual", "✎ შეცვლილია ხელით")):
            tk.Label(f, text=" " + t + " ", bg=ST[k][1], fg=ST[k][2], font=self.f["tiny"], padx=4, pady=2).pack(side="left", padx=(0, 6))
        tk.Label(f, text="   (მიიტანეთ მაუსი ნიშანზე — ნახავთ, რომელი დოკუმენტიდანაა)", bg=BG, fg=MUTED,
                 font=self.f["tiny"]).pack(side="left")
        return f

    # ------------------------------------------------------------ მთავარი ეკრანი
    def _build_home(self):
        """მთავარი ეკრანი (v46). ზემოთ — მუქი ზოლი: სათაური (მარცხნივ) და „მართვის პანელი“ (მარჯვნივ, სიმეტრიულად).
        ქვემოთ — ცენტრში ბადე: მარცხნივ, მთელ სიმაღლეზე, „დღეს“ (თარიღი, ვადების მთვლელები, უახლოესი ვადები,
        „შეხსენებები“ წითელი რიცხვით); მარჯვნივ — განყოფილებები ერთმანეთის ქვეშ (HOME_SECTIONS): „კონფიგურაციის
        მოხსნა“ (სამი ფილა), „მხარის ჩანაცვლება (სარგებლობა)“ (ორი ფილა + ცარიელი ადგილი). ვიწრო ფანჯარაში „დღეს“ იმალება."""
        self.home = h = tk.Frame(self, bg=BG)
        f = self.f
        head = tk.Frame(h, bg=NAVY); head.pack(fill="x")
        logo = tk.Label(head, image=icons.icon(self, "doc", 22, "#FFFFFF"), bg=BLUE, padx=8, pady=8)
        logo._round_r = 8
        logo.pack(side="left", padx=(18, 10), pady=11)
        tk.Label(head, text="გენერაცია", bg=NAVY, fg="white", font=f["h1"]).pack(side="left")
        # მართვის პანელი — მარჯვენა კიდიდან ისევე დაშორებული, როგორც სათაურის ხატულა მარცხენიდან (18px);
        # სიმაღლე ხატულისას უდრის (38px), ამიტომ ზოლში ორივე ერთ ხაზზე ზის
        self.panel_btn = self._btn(head, "მართვის პანელი", self.open_panel, bg="#2C4D78", active="#36598A",
                                   padx=14, pady=9, icon="sliders")
        self.panel_btn.pack(side="right", padx=(0, 18), pady=11)
        # დღის/ღამის რეჟიმი — მართვის პანელის მარცხნივ, იმავე სიმაღლის კვადრატული ღილაკი (მთვარე/მზე)
        self.theme_btn = self._btn(head, "", self.toggle_theme, bg="#2C4D78", active="#36598A", padx=11, pady=9,
                                   icon="sun" if theme.is_dark() else "moon")
        self.theme_btn.pack(side="right", padx=(0, 10), pady=11)
        self.theme_tip = Tooltip(self.theme_btn)
        self.theme_tip.text = "დღის რეჟიმი" if theme.is_dark() else "ღამის რეჟიმი"

        tk.Label(h, text="ყველაფერი თქვენს კომპიუტერზე მუშავდება — ფაილები ინტერნეტში არ იგზავნება.",
                 bg=BG, fg=MUTED, font=f["small"]).pack(side="bottom", pady=12)
        # v52: მთავარი ეკრანიც გადახვევადია (იგივე ScrollArea — რბილი, iPhone-ის მსგავსი); განყოფილებები მატულობს
        # და პატარა ეკრანზე ქვედა ფილები აღარ იჭრება
        self.home_scroll = sa = ScrollArea(h, BG); sa.pack(fill="both", expand=True, padx=(28, 6))
        self.scrollables.append(sa)
        body = tk.Frame(sa.inner, bg=BG); body.pack(fill="x", pady=(26, 18))
        # v55: განყოფილებები place()-ით დგას (არა grid) — ხელით გადასაადგილებლად (გადათრევა, რბილი ანიმაცია);
        # ზომას _home_layout ითვლის
        wrap = tk.Frame(body, bg=BG, width=1, height=1); wrap.pack(anchor="n")
        self.home_wrap = wrap
        self.ov_card = self._build_overview(wrap)
        # „დღეს“ — მხოლოდ „კონფიგურაციის მოხსნის“ გვერდით (ურბანულის ვადები მხოლოდ მას ეხება) — მასთან ერთად მოძრაობს
        self._secs, self._sec_y, self._sec_tw, self._sec_geo = {}, {}, {}, {}
        self._sec_tick_on, self._sec_drag = False, None
        # v52: განყოფილებები (HOME_SECTIONS) — თითოეულში 3 ადგილი; ცარიელი ადგილი — წყვეტილი ჩარჩო ფილის ზომით
        # (ფილები სვეტებად ერთმანეთის ქვეშ დგას — სიმეტრია). ადრე მეორე სექცია „სხვა დოკუმენტები“ ცარიელი იყო.
        for i, (title, icon, color, keys) in enumerate(self.HOME_SECTIONS):
            sec, sb = self._home_section(wrap, title, icon, color)
            self._secs[title] = sec
            if i == 0:
                self.home_sec = sec
            row = tk.Frame(sb, bg=CARD); row.pack(pady=(4, 2))
            keys = [k for k in keys if k in STAGES]
            for key in keys:
                self._home_tile(row, key, self._screen_cmd(key)).pack(side="left", padx=6, pady=(0, 4))
            for _ in range(max(0, 3 - len(keys))):
                g = tk.Canvas(row, width=self.TILE_W + 9, height=self.TILE_H + 6 + 8, bg=CARD, highlightthickness=0, bd=0)
                g._no_round = True
                g.pack(side="left", padx=6, pady=(0, 4))
                self._paint_ghost(g)
        # შენახული რიგი (settings.json → "home_order"); ახალი განყოფილება — ბოლოში
        saved = [t for t in (self.settings.get("home_order") or []) if t in self._secs]
        self._sec_order = saved + [t for t, *_ in self.HOME_SECTIONS if t not in saved]
        h.bind("<Configure>", lambda e: self._home_fit() if e.widget is h else None, add="+")
        self._ov_shown = True
        self.after_idle(lambda: self._home_layout(animate=False))
        self.after(200, self.reminders_changed)
        self.after(60000, self._rem_minute)

    def toggle_theme(self):
        """დღის ↔ ღამის რეჟიმი — ერთიანად, ერთ კადრში. v55: ადრე ეკრანის ფოტო ზემოდან რბილად ქრებოდა და
        მთელი პროგრამა (ყველა ეკრანი) ერთბაშად გადაირთვებოდა — ~1 წამი. ახლა ხატვა წამით ჩერდება (_freeze),
        გადაირთვება მხოლოდ ხილული ეკრანი + ღია ფანჯრები და ყველაფერი ერთად ჩნდება; დამალული ეკრანები —
        ფონურად ან მათი გამოჩენისას (theme.ensure). ქეისი, ველები და ღია ეკრანი უცვლელი რჩება."""
        mode = "light" if theme.is_dark() else "dark"
        self.settings["theme"] = mode
        ud.save_settings(self.settings)
        t0 = time.perf_counter()
        cur = self.current
        self._snaps_clear()                     # შენახული კადრები ძველი ფერებითაა
        trans = self._trans_begin(cur, cur)     # ძველი ფერები ზემოდან — ახალი ერთიანად, რბილად „გამოჩნდება“
        # ზემოდან ძველი კადრი დევს → ხატვის შეჩერება არ სჭირდება (შეჩერებისას Tk ყველაფერს ორჯერ ხატავდა)
        frz = trans is None
        if frz:
            self._freeze(True)
        others = [fr for fr in self._screens() if fr is not cur]
        try:
            # დამალული ეკრანები ამ დროს ეკრანიდან იხსნება: დადებულ (თუნდაც დაფარულ) ეკრანს Tk ფერის შეცვლისას
            # მთლიანად ხელახლა ხატავს — ოთხივეს გადახატვა ~1 წამს იკავებდა. უკან ფონურად დაიდება (_remap_later)
            for fr in others:
                fr.place_forget()
            # ქეშში დარჩენილი (ეკრანზე აღარ ნაჩვენები) სურათები თავიდან აღარ დაიხატოს — მხოლოდ ხილულები.
            # ხატულების (icons._cache) და მოსანიშნი კვადრატების (Rounder.cb_imgs) ქეში არ იშლება: Label/Checkbutton
            # მათ საკუთარ მითითებას არ ინახავს — სურათი წაიშლებოდა (თეთრი კვადრატი / თეთრი მოსანიშნი სტრიქონი)
            ui._imgs.clear()
            if getattr(self, "rounder", None) is not None:
                self.rounder.imgs.clear()
            theme.set_mode(self, mode, defer=others)
            for w in theme._walk(cur):
                if isinstance(w, RButton):
                    w.refresh()
            for w in (self.theme_btn, getattr(self, "bell_btn", None)):
                if w is not None:
                    w.refresh()
            self.theme_btn.configure(icon="sun" if mode == "dark" else "moon")
            self.theme_tip.text = "დღის რეჟიმი" if mode == "dark" else "ღამის რეჟიმი"
        except Exception:
            log_error(traceback.format_exc())
        finally:
            if frz:
                self._freeze(False)
        paint_sync(self)
        self._remap_later()
        self.after(1500, self._premap_screens)      # დამალული ეკრანები — ფონურად, უხილავად, თავიდან
        if trans is not None:
            trans["prev"] = None                  # ძველი ფერების კადრი არ ინახება
            self._trans_end(trans)
            sn = self.__dict__.get("_snaps", {}).pop(None, None)
            if sn is not None:
                sn.free()
        try:                                      # გადართვის ხანგრძლივობა (დიაგნოსტიკა)
            with open(os.path.join(ud.DATA_DIR, "theme.log"), "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {mode} {time.perf_counter() - t0:.2f}s "
                         f"images={len(theme._live)} pending={len(theme._pending)}\n")
        except OSError:
            pass

    def _remap_later(self, delay=1200):
        """რეჟიმის გადართვის შემდეგ დამალული ეკრანები სათითაოდ, ფონურად ბრუნდება (ფერები — ჯერ ეკრანის
        დადებამდე, როცა გადახატვა არ ღირს). ერთი ეკრანის დადებას ~0.3 წმ სჭირდება, ამიტომ მხოლოდ მაშინ, როცა
        მომხმარებელი წამზე მეტია არაფერს აჭერს; თუ მანამდე გახსნის — _show თავად დადებს."""
        done = set()

        def step():
            pend = [fr for fr in self._screens() if not fr.winfo_manager() and fr not in done]
            if not pend:
                return
            if time.perf_counter() - getattr(self, "_last_input", 0) < 1.0 or getattr(self, "_sec_drag", None):
                self.after(500, step)
                return
            fr = pend[0]
            try:
                theme.ensure(fr)                 # ეკრანი ფანჯარაში თავისი პირველი გახსნისას დაიდება (_show)
                done.add(fr)
            except tk.TclError:
                pass
            self.after(400, step)
        if not getattr(self, "_input_hook", False):
            self._input_hook = True
            for ev in ("<ButtonPress>", "<KeyPress>"):
                self.bind_all(ev, lambda e: setattr(self, "_last_input", time.perf_counter()), add="+")
        self.after(delay, step)

    def _freeze(self, on):
        """ხატვის შეჩერება/გაგრძელება (WM_SETREDRAW) პროგრამის შიდა არეზე. შეჩერებისას Tk ეკრანზე არაფერს ხატავს —
        ეკრანზე ძველი კადრი რჩება; გაგრძელებისას ახალი მდგომარეობა ერთიანად, ერთ კადრში ჩნდება (paint_sync)."""
        if not ud.IS_WIN:
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = self.winfo_id()
            if on:
                u.SendMessageW(hwnd, 0x000B, 0, 0)
            else:
                u.SendMessageW(hwnd, 0x000B, 1, 0)
                u.RedrawWindow(hwnd, None, None, 0x0001 | 0x0080)       # INVALIDATE | ALLCHILDREN
        except Exception:
            pass

    # მთავარი ეკრანის განყოფილებები: (სათაური, ხატულა, ზოლის ფერი, ფილები — STAGES-ის გასაღებები). ახალი დოკუმენტი →
    # STAGES + აქ შესაბამის განყოფილებაში (ან ახალი განყოფილება). ეკრანის ეტაპების ზოლი იმავე განყოფილების ფილებს აჩვენებს.
    HOME_SECTIONS = (
        ("კონფიგურაციის მოხსნა", "sliders", NAVY, ("letter", "order", "send")),
        ("მხარის ჩანაცვლება (სარგებლობა)", "user", NAVY, ("swap", "swap_send")),
    )
    TILE_W, TILE_H = 276, 262

    def _screen_cmd(self, key):
        return {"letter": self.show_letter, "order": self.show_order, "send": self.show_send,
                "swap": self.show_swap, "swap_send": self.show_swap_send}.get(key, getattr(self, "show_" + key, self.show_home))

    def _home_section(self, parent, title, icon, color):
        """მთავარი ეკრანის სექცია: მომრგვალებული ბარათი, ზემოთ ფერადი ზოლი, სათაური ხატულით (რბილ კვადრატში)."""
        outer = tk.Frame(parent, bg=BORDER)
        inner = tk.Frame(outer, bg=CARD); inner.pack(fill="both", expand=True, padx=1, pady=1)
        stripe = tk.Frame(inner, bg=color, height=5); stripe.pack(fill="x")
        outer._round_r, outer._rc_inner, outer._rc_in = 10, inner, {"nw": stripe, "ne": stripe}
        hdr = tk.Frame(inner, bg=CARD); hdr.pack(fill="x", padx=16, pady=(12, 8))
        tl = tk.Label(hdr, text=title, bg=CARD, fg=NAVY, font=self.f["h2"])
        tl.pack(side="left")
        # v55: განყოფილების გადაადგილება — სათაურის ზოლს „ხელი მოკიდე“ და გადაათრიე (სახელური მარჯვნივ)
        grip = tk.Label(hdr, image=icons.icon(self, "grip", 18, "#A3ADBA"), bg=CARD, cursor="fleur")
        grip.pack(side="right")
        Tooltip(grip).text = "გადაათრიეთ განყოფილების ადგილის შესაცვლელად"
        for w in (hdr, tl, grip, stripe, inner):
            if w is not inner:
                w.configure(cursor="fleur")
            w.bind("<ButtonPress-1>", lambda e, t=title: self._sec_press(e, t), add="+")
            w.bind("<B1-Motion>", self._sec_motion, add="+")
            w.bind("<ButtonRelease-1>", self._sec_release, add="+")
        body = tk.Frame(inner, bg=CARD); body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        return outer, body

    # ------------------------------------------------------------ განყოფილებების განლაგება და გადათრევა
    SEC_GAP = 18
    SEC_MS = 260             # სხვა განყოფილებების „გადაწევის“ ხანგრძლივობა

    def _sec_slots(self, order):
        """რიგი → {სათაური: (y, სიმაღლე)}."""
        out, y = {}, 0
        for t in order:
            h = self._secs[t].winfo_reqheight()
            out[t] = (y, h)
            y += h + self.SEC_GAP
        return out, max(0, y - self.SEC_GAP)

    def _home_layout(self, animate=True):
        try:
            self.update_idletasks()
            W = max(s.winfo_reqwidth() for s in self._secs.values())
            x0 = (self.OV_W + 18) if self._ov_shown else 0
            slots, total = self._sec_slots(self._sec_order)
            self._sec_x, self._sec_W = x0, W
            self.home_wrap.configure(width=x0 + W, height=total)
            drag = self._sec_drag["sid"] if self._sec_drag and self._sec_drag.get("on") else None
            for t, (y, h) in slots.items():
                if t == drag:
                    continue
                if animate and t in self._sec_y:
                    self._sec_anim(t, y)
                else:
                    self._sec_put(t, y)
        except tk.TclError:
            pass

    def _sec_put(self, t, y):
        w = self._secs[t]
        h = w.winfo_reqheight()
        y = int(round(y))
        self._sec_y[t] = y
        w.place(x=self._sec_x, y=y, width=self._sec_W, height=h)
        rd = getattr(self, "rounder", None)
        if rd is not None:
            rd._paint(w)
        if t == self.HOME_SECTIONS[0][0] and self._ov_shown:      # „დღეს“ — თავის განყოფილებასთან ერთად
            self.ov_card.place(x=0, y=y, width=self.OV_W, height=h)
            if rd is not None:
                rd._paint(self.ov_card)

    def _sec_anim(self, t, y1, ms=None):
        y0 = self._sec_y.get(t, y1)
        if abs(y0 - y1) < 0.5 and t not in self._sec_tw:
            self._sec_put(t, y1)
            return
        self._sec_tw[t] = (y0, y1, time.perf_counter(), ms or self.SEC_MS)
        self._sec_kick()

    def _sec_kick(self):
        if not self._sec_tick_on:
            self._sec_tick_on = True
            self.after(0, self._sec_tick)

    SEC_FOLLOW = 0.045       # გადაწეული განყოფილება გადათრეულს მიჰყვება (წმ, რბილი „მიწევა“ — ჯანჯღარის გარეშე)

    def _sec_targets(self):
        """გადათრევისას: გადათრეული — მაუსთან; სხვები — უწყვეტად, გადათრეულის მდებარეობის პროპორციულად
        (როცა გადათრეულის ცენტრი სხვის ცენტრს კვეთს, ის თანდათან, მასთან ერთად გადაიწევა მის ადგილზე)."""
        d = self._sec_drag
        t = d["sid"]
        w = self._secs[t]
        hd = w.winfo_reqheight()
        g = self.SEC_GAP
        _, total = self._sec_slots(self._sec_order)
        y = d["py"] - d["grab"]
        y = max(-10, min(total - hd + 10, y))
        cd = y + hd / 2
        out, base = {t: y}, 0
        for o in [x for x in d["order0"] if x != t]:
            ho = self._secs[o].winfo_reqheight()
            pivot = base + ho / 2 + (hd + g) / 2
            f = max(0.0, min(1.0, 0.5 + (pivot - cd) / (ho + g)))
            out[o] = base + f * (hd + g)
            d["f"][o] = f
            base += ho + g
        return out

    def _sec_tick(self):
        """ერთი კადრი: ჯერ ეკრანის განახლების ლოდინი (DwmFlush), შემდეგ ყველა მოძრავის გადაადგილება და სრული
        დახატვა — როგორც ScrollArea-ში (განყოფილება „არ იწელება“, კუთხეები ფილასთან ერთად მოძრაობს)."""
        busy = False
        try:
            if ud.IS_WIN:
                _dwm_flush()
            now = time.perf_counter()
            ui.SCROLL_T[0] = now                  # მოძრაობისას ფილების „hover“ არ ირთვება
            d = self._sec_drag
            if d and d.get("on"):
                busy = True
                dt = max(0.001, now - d.get("tt", now))
                d["tt"] = now
                k = 1 - math.exp(-dt / self.SEC_FOLLOW)
                for t, ty in self._sec_targets().items():
                    if t == d["sid"]:
                        self._sec_put(t, ty)              # თითს უშუალოდ მიჰყვება
                    else:
                        cy = self._sec_y.get(t, ty)
                        self._sec_put(t, ty if abs(ty - cy) < 0.5 else cy + (ty - cy) * k)
            for t, (y0, y1, t0, ms) in list(self._sec_tw.items()):
                k = min(1.0, (now - t0) * 1000 / ms)
                e = 1 - (1 - k) ** 3                  # ease-out: სწრაფი დასაწყისი, რბილი გაჩერება
                self._sec_put(t, y0 + (y1 - y0) * e)
                if k >= 1:
                    self._sec_tw.pop(t, None)
            paint_sync(self.home_wrap)
        except tk.TclError:
            self._sec_tw.clear()
        if busy or self._sec_tw:
            self.after(1, self._sec_tick)
        else:
            self._sec_tick_on = False

    def _sec_press(self, e, t):
        self._sec_drag = {"sid": t, "y0": e.y_root, "on": False}

    def _sec_motion(self, e):
        d = self._sec_drag
        if not d:
            return
        t = d["sid"]
        w = self._secs[t]
        if not d["on"]:
            if abs(e.y_root - d["y0"]) < 5:
                return
            d["on"] = True
            for x in list(self._sec_tw):
                self._sec_tw.pop(x, None)
            d["grab"] = d["y0"] - self.home_wrap.winfo_rooty() - self._sec_y.get(t, 0)
            d["order0"] = list(self._sec_order)
            d["f"], d["tt"] = {}, time.perf_counter()
            w.lift()
            if t == self.HOME_SECTIONS[0][0]:
                self.ov_card.lift()
            rd = getattr(self, "rounder", None)
            if rd is not None:
                rd.relift(w)
                if t == self.HOME_SECTIONS[0][0]:
                    rd.relift(self.ov_card)
        d["py"] = e.y_root - self.home_wrap.winfo_rooty()
        self._sec_kick()

    def _sec_release(self, e):
        d, self._sec_drag = self._sec_drag, None
        if not d or not d.get("on"):
            return
        t = d["sid"]
        # საბოლოო რიგი: ვინც ნახევარზე მეტად გადაიწია (f ≥ 0.5) — გადათრეულის შემდეგ დგება
        others = [x for x in d["order0"] if x != t]
        before = [x for x in others if d["f"].get(x, 0) < 0.5]
        after = [x for x in others if d["f"].get(x, 0) >= 0.5]
        self._sec_order = before + [t] + after
        slots, _ = self._sec_slots(self._sec_order)
        for x, (y, _h) in slots.items():
            self._sec_anim(x, y, ms=230)                 # ყველა რბილად „ჩაჯდება“ თავის ადგილზე
        if self.settings.get("home_order") != self._sec_order:
            self.settings["home_order"] = list(self._sec_order)
            ud.save_settings(self.settings)

    def _home_tile(self, parent, key, cmd):
        """მთავარი ეკრანის ფილა (STAGES-იდან): ფერადი ზოლი, ხატულა, სათაური, თემა/ადრესატი. მთელი ფილა
        დასაწკაპუნებელია (ცალკე „გახსნა“ ღილაკი აღარ არის)."""
        icon, title, topic, addressee, color = STAGES[key]
        f, TW, TH = self.f, self.TILE_W, self.TILE_H

        def build(t):
            tk.Frame(t, bg=color, height=7).pack(fill="x")
            # ხატულები — ხაზოვანი სურათები (icons.py), არა ემოჯი: ყველა ერთი ზომის და სისქისაა
            tk.Label(t, image=icons.icon(self, icon, 46, color), bg=CARD).pack(pady=(18, 0))
            tk.Label(t, text=title, bg=CARD, fg=color, font=(f["h1"][0], 17, "bold")).pack(pady=(6, 10))
            info = tk.Frame(t, bg=CARD); info.pack(fill="x", padx=20)
            rows = [("📝", "თემატიკა", topic)]
            if addressee:
                rows.append((addressee[0], "ადრესატი", addressee[1]))
            for j, (ic, tip, val) in enumerate(rows):
                if j:
                    tk.Frame(info, bg=BORDER, height=1).pack(fill="x", pady=7)
                r = tk.Frame(info, bg=CARD); r.pack(fill="x", pady=(3, 0))
                il = tk.Label(r, image=icons.icon(self, ic, 18, color), bg=CARD)
                il.pack(side="left", anchor="n", pady=(1, 0))
                Tooltip(il).text = tip
                tk.Label(r, text=val, bg=CARD, fg=MUTED, font=f["small"], anchor="w", justify="left",
                         wraplength=TW - 2 * 20 - 30).pack(side="left", fill="x", expand=True, padx=(8, 0))
        return self._lift_tile(parent, TW, TH, build, color, cmd, bg=CARD, lift=6, shadow=False)

    def _paint_ghost(self, cv):
        """ცარიელი ფილის ადგილი: წყვეტილი მომრგვალებული ჩარჩო, შუაში რბილ წრეში „+“ და წარწერა."""
        w, h = int(cv.cget("width")), int(cv.cget("height"))
        S, r, x0, y0, x1, y1 = 3, 12, 2, 6, w - 7, h - 2
        cx, cy, cr = (x0 + x1) / 2, (y0 + 34 if h < 150 else (y0 + y1) / 2 - 14), 17

        def render():
            from PIL import Image, ImageDraw
            B = theme.bg                                # theme: ღამის რეჟიმის ფერები
            card, fill = B(CARD), B("#F7F9FC")
            pic = Image.new("RGB", (w * S, h * S), card)
            d = ImageDraw.Draw(pic)
            d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=fill, outline=B("#C3CEDD"),
                                width=int(1.4 * S))
            dash, gap = 8, 6
            for x in range(x0 + r + 3, x1 - r - 3, dash + gap):               # წყვეტები — მხოლოდ სწორ კიდეებზე
                d.rectangle([(x + dash) * S, (y0 - 1) * S, (x + dash + gap) * S, (y0 + 2) * S], fill=fill)
                d.rectangle([(x + dash) * S, (y1 - 2) * S, (x + dash + gap) * S, (y1 + 1) * S], fill=fill)
                d.rectangle([(x + dash) * S, (y0 - 2) * S, (x + dash + gap) * S, (y0 - 0.5) * S], fill=card)
                d.rectangle([(x + dash) * S, (y1 + 0.5) * S, (x + dash + gap) * S, (y1 + 2) * S], fill=card)
            for y in range(y0 + r + 3, y1 - r - 3, dash + gap):
                d.rectangle([(x0 - 1) * S, (y + dash) * S, (x0 + 2) * S, (y + dash + gap) * S], fill=fill)
                d.rectangle([(x1 - 2) * S, (y + dash) * S, (x1 + 1) * S, (y + dash + gap) * S], fill=fill)
                d.rectangle([(x0 - 2) * S, (y + dash) * S, (x0 - 0.5) * S, (y + dash + gap) * S], fill=card)
                d.rectangle([(x1 + 0.5) * S, (y + dash) * S, (x1 + 2) * S, (y + dash + gap) * S], fill=card)
            d.ellipse([(cx - cr) * S, (cy - cr) * S, (cx + cr) * S, (cy + cr) * S], fill=B("#E6EEFB"))
            return pic.resize((w, h), Image.LANCZOS)
        cv._bgimg = theme.photo(cv, render)
        cv.create_image(0, 0, anchor="nw", image=cv._bgimg)
        cv._ic = icons.icon(self, "plus", 18, BLUE)
        cv.create_image(cx, cy, anchor="center", image=cv._ic)
        cv.create_text(cx, cy + 34, anchor="center", text="ახალი დოკუმენტი — მალე", fill="#8A97A8",
                       font=self.f["small"])

    def _home_fit(self):
        """„დღეს“ ბარათი ჩანს მხოლოდ მაშინ, თუ მის გვერდით ფილები ეტევა."""
        try:
            need = self.home_sec.winfo_reqwidth() + int(self.ov_card.cget("width")) + 18 + 56
            show = self.home.winfo_width() >= need
        except tk.TclError:
            return
        if show != self._ov_shown:
            self._ov_shown = show
            if not show:
                self.ov_card.place_forget()
            self._home_layout(animate=False)

    # ------------------------------------------------------------ „დღეს“ — თარიღი, მთვლელები, უახლოესი ვადები
    WEEKDAYS = ("ორშაბათი", "სამშაბათი", "ოთხშაბათი", "ხუთშაბათი", "პარასკევი", "შაბათი", "კვირა")
    MONTHS = ("იანვარი", "თებერვალი", "მარტი", "აპრილი", "მაისი", "ივნისი", "ივლისი", "აგვისტო", "სექტემბერი",
              "ოქტომბერი", "ნოემბერი", "დეკემბერი")
    OV_W = 300

    def _build_overview(self, parent):
        f = self.f
        outer = tk.Frame(parent, bg=BORDER, width=self.OV_W)
        outer.pack_propagate(False)              # სიგანე ფიქსირებულია, სიმაღლე — ბადის (sticky="ns")
        inner = tk.Frame(outer, bg=CARD); inner.pack(fill="both", expand=True, padx=1, pady=1)
        stripe = tk.Frame(inner, bg=BLUE, height=5); stripe.pack(fill="x")
        outer._round_r, outer._rc_inner, outer._rc_in = 10, inner, {"nw": stripe, "ne": stripe}
        b = tk.Frame(inner, bg=CARD); b.pack(fill="both", expand=True, padx=16, pady=(16, 14))
        # თარიღი: „კალენდრის ფურცელი“ (თვე + რიცხვი) და კვირის დღე
        top = tk.Frame(b, bg=CARD); top.pack(fill="x")
        self.ov_cal = tk.Canvas(top, width=58, height=62, bg=CARD, highlightthickness=0, bd=0)
        self.ov_cal._no_round = True
        self.ov_cal.pack(side="left")
        tx = tk.Frame(top, bg=CARD); tx.pack(side="left", fill="x", expand=True, padx=(14, 0))
        self.ov_wd = tk.Label(tx, text="", bg=CARD, fg=NAVY, font=(f["h1"][0], 15, "bold"), anchor="w")
        self.ov_wd.pack(fill="x", pady=(8, 0))
        self.ov_date = tk.Label(tx, text="", bg=CARD, fg=MUTED, font=f["base"], anchor="w")
        self.ov_date.pack(fill="x")
        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(16, 14))
        # მთვლელები — სამი თანაბარი უჯრა
        st = tk.Frame(b, bg=CARD); st.pack(fill="x")
        self.ov_stats = []
        for i, (lbl, col, tint) in enumerate((("ვადაგასული", "#D92D20", "#FDECEC"), ("≤ 2 დღე", "#B54708", "#FFF4D6"),
                                               ("აქტიური", BLUE, "#EAF1FD"))):
            st.columnconfigure(i, weight=1, uniform="st")
            cv = tk.Canvas(st, width=80, height=58, bg=CARD, highlightthickness=0, bd=0, cursor="hand2")
            cv._no_round = True
            cv.grid(row=0, column=i, padx=(0 if i == 0 else 4, 0 if i == 2 else 4), sticky="we")
            on_click(cv, lambda e: self.open_reminders())
            cv.bind("<Configure>", lambda e, k=i: self._paint_stat(k), add="+")
            self.ov_stats.append({"cv": cv, "lbl": lbl, "col": col, "tint": tint, "n": None})
        section_label(self, b, "უახლოესი ვადები").pack(fill="x", pady=(16, 6))
        self.ov_list = tk.Frame(b, bg=CARD); self.ov_list.pack(fill="both", expand=True)
        self._ov_sig = None
        self.bell_btn = BellButton(b, text="შეხსენებები", command=self.open_reminders, bg=LIGHT_BTN[0],
                                   activebackground=LIGHT_BTN[1], fg=NAVY, font=f["base"], padx=12, pady=8,
                                   icon="bell")
        self.bell_btn.pack(side="bottom", fill="x")
        self.bell_tip = Tooltip(self.bell_btn)
        return outer

    def _paint_stat(self, k):
        s = self.ov_stats[k]
        cv = s["cv"]
        w, h = cv.winfo_width(), int(cv.cget("height"))
        if w < 20:
            return
        n = s["n"] or 0
        on = n > 0
        im = ui.rrect(cv, w, h, 10, s["tint"] if on else "#F4F6F9", CARD)
        cv._im = im
        cv.delete("all")
        cv.create_image(0, 0, anchor="nw", image=im)
        cv.create_text(w / 2, 22, text=str(n), fill=s["col"] if on else "#A3ADBA", font=(self.f["h1"][0], 17, "bold"))
        cv.create_text(w / 2, 44, text=s["lbl"], fill=s["col"] if on else MUTED, font=self.f["tiny"])

    def _paint_cal(self, d):
        cv = self.ov_cal
        S, w, h = 4, 58, 62

        def render():
            from PIL import Image, ImageDraw
            B = theme.bg
            pic = Image.new("RGB", (w * S, h * S), B(CARD))
            dr = ImageDraw.Draw(pic)
            dr.rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=12 * S, fill=B(BORDER))
            dr.rounded_rectangle([S, S, (w - 1) * S - 1, (h - 1) * S - 1], radius=11 * S, fill=B(CARD))
            dr.rounded_rectangle([S, S, (w - 1) * S - 1, 20 * S], radius=11 * S, fill=B(BLUE))   # თვის ზოლი
            dr.rectangle([S, 10 * S, (w - 1) * S - 1, 20 * S], fill=B(BLUE))                       # ქვედა კუთხეები სწორი
            return pic.resize((w, h), Image.LANCZOS)
        cv._im = theme.photo(cv, render)
        cv.delete("all")
        cv.create_image(0, 0, anchor="nw", image=cv._im)
        cv.create_text(w / 2, 10, text=self.MONTHS[d.month - 1][:3], fill="white", font=self.f["smallb"])
        cv.create_text(w / 2, 41, text=str(d.day), fill=NAVY, font=(self.f["h1"][0], 19, "bold"))

    def _refresh_overview(self, items):
        import datetime as _dt
        import reminders
        d = _dt.date.today()
        f = self.f
        act = [x for x in items if not x.get("done")]
        counts = (sum(1 for x in act if reminders.state(x) == "red"),
                  sum(1 for x in act if reminders.state(x) == "yellow"), len(act))
        near = sorted((x for x in act if reminders.days_left(x) is not None), key=lambda x: reminders.days_left(x))[:4]
        sig = (d, counts, tuple((x.get("id"), x.get("name"), x.get("deadline")) for x in near), len(act))
        if sig == self._ov_sig:                  # არაფერი შეცვლილა — ხელახლა აღარ ვხატავთ (ადრე ყოველ წუთში ციმციმებდა)
            return
        self._ov_sig = sig
        self.ov_wd.configure(text=self.WEEKDAYS[d.weekday()])
        self.ov_date.configure(text=f"{d.day} {self.MONTHS[d.month - 1]}, {d.year}")
        self._paint_cal(d)
        for s, n in zip(self.ov_stats, counts):
            s["n"] = n
        for k in range(3):
            self._paint_stat(k)
        for w in self.ov_list.winfo_children():
            w.destroy()
        if not near:
            e = tk.Frame(self.ov_list, bg=CARD); e.pack(fill="x", pady=(6, 0))
            tk.Label(e, image=icons.icon(self, "check", 16, GREEN), bg=CARD).pack(side="left")
            tk.Label(e, text="აქტიური ვადა არ არის", bg=CARD, fg=MUTED, font=f["small"]).pack(side="left", padx=(6, 0))
            return
        for x in near:
            st = reminders.state(x)
            _bg, _bd, pb, pf = REM_COLORS[st]
            dl = reminders.days_left(x)
            r = tk.Frame(self.ov_list, bg=CARD, cursor="hand2"); r.pack(fill="x", pady=3)
            pill = pill_label(r, "გასულია" if dl < 0 else reminders.days_text(x), pb, pf, f["smallb"], minw=78)
            pill.configure(cursor="hand2")
            pill.pack(side="left")
            nm = x.get("name") or x.get("qn") or "—"
            nl = tk.Label(r, text=_elide(self, nm, f["small"], self.OV_W - 32 - 78 - 12), bg=CARD, fg=TEXT,
                          font=f["small"], anchor="w", cursor="hand2")
            nl.pack(side="left", fill="x", expand=True, padx=(10, 0))
            Tooltip(nl).text = (f"{nm}\nგანცხადება: {x.get('qn') or '—'}\nურბანულის ვადა: {x.get('deadline') or '—'}"
                                f"\nგანცხადებაზე პასუხი: {x.get('answer_by') or '—'}")
            for w in (r, pill, nl):
                w._no_hover = True
            on_click([r, pill, nl], lambda e: self.open_reminders(), group=r)

    # ------------------------------------------------------------ შეხსენებები / მართვის პანელი (v46)
    def reminders_changed(self, skip=None):
        """შეხსენებები შეიცვალა — ზარის რიცხვი, „დღეს“ და (თუ ღიაა) შეხსენებების ფანჯარა."""
        import reminders
        items = reminders.load()
        n = reminders.red_count(items)
        try:
            self.bell_btn.set_count(n)
            self.bell_tip.text = (f"ვადა ამოიწურა: {n}" if n else "ურბანულის პასუხის ვადები")
            self._refresh_overview(items)
        except (tk.TclError, AttributeError):
            pass
        w = getattr(self, "_rem_win", None)
        if w is not None and w is not skip:
            try:
                if w.winfo_exists():
                    w.refresh()
            except tk.TclError:
                pass

    def _rem_minute(self):
        """შუაღამისას დღეები იცვლება — ყოველ წუთში თავიდან ვითვლით (იაფია: პატარა JSON)."""
        try:
            self.reminders_changed()
        except Exception:
            log_error(traceback.format_exc())
        self.after(60000, self._rem_minute)

    def open_reminders(self, anchor=None):
        w = getattr(self, "_rem_win", None)
        try:
            if w is not None and w.winfo_exists() and not w._closing:
                w.close()
                return
        except tk.TclError:
            pass
        self._rem_win = RemindersWindow(self, None)          # ცენტრში

    def open_panel(self):
        w = getattr(self, "_panel_win", None)
        try:
            if w is not None and w.winfo_exists() and not w._closing:
                w.close()
                return
        except tk.TclError:
            pass
        self._panel_win = ControlPanel(self, self.panel_btn)

    def holidays_dialog(self):
        w = getattr(self, "_hol_win", None)
        try:
            if w is not None and w.winfo_exists() and not w._closing:
                w.lift(); w.focus_force()
                return
        except tk.TclError:
            pass
        self._hol_win = HolidaysDialog(self)

    def _stage_head(self, head, key):
        """ეკრანის სათაური — იგივე, რაც ფილაზე: ფერადი ხატულა, სათაური, ქვემოთ 📝 თემა და ადრესატი
        (პატარა, ნაცრისფერი). სათაურის ქვეშ — ფილის ფერის ზოლი."""
        icon, title, topic, addressee, color = STAGES[key]
        f = self.f
        badge = tk.Label(head, image=icons.icon(self, icon, 22, "#FFFFFF"), bg=color, padx=8, pady=8)
        badge._round_r = 8                       # მომრგვალებული ფერადი კვადრატი (Rounder)
        badge.pack(side="left", padx=(18, 10), pady=10)
        tk.Label(head, text=title, bg=NAVY, fg="white", font=f["h1"]).pack(side="left", padx=(0, 16))
        info = tk.Frame(head, bg=NAVY); info.pack(side="left", pady=6)
        rows = [("📝", "თემატიკა", topic)] + ([(addressee[0], "ადრესატი", addressee[1])] if addressee else [])
        for ic, tip, val in rows:
            r = tk.Frame(info, bg=NAVY); r.pack(anchor="w")
            il = tk.Label(r, image=icons.icon(self, ic, 14, "#AFC3DD"), bg=NAVY); il.pack(side="left")
            Tooltip(il).text = tip
            tk.Label(r, text=val, bg=NAVY, fg="#AFC3DD", font=f["small"]).pack(side="left", padx=(4, 0))
        band = self._stage_nav(head.master, key, after=head)
        tk.Frame(head.master, bg=color, height=3).pack(fill="x", after=band)

    # ------------------------------------------------------------ ეტაპების ზოლი (ფილების მცირე ვერსია)
    NAV_ORDER = ("letter", "order", "send")

    def _nav_keys(self, key):
        """ეტაპების ზოლში — იმ განყოფილების ფილები, რომელსაც ეკრანი ეკუთვნის."""
        for _t, _i, _c, keys in self.HOME_SECTIONS:
            if key in keys:
                return keys
        return self.NAV_ORDER

    def _stage_nav(self, parent, key, after):
        """ეტაპების მენიუ: სამი ეტაპის მცირე ფილა (იგივე ვიზუალი, რაც მთავარ ეკრანზე — ფერადი ზოლი
        ზემოთ, ხატულა, ფერადი სათაური, ნაცრისფერი განმარტება). მიმდინარე ეტაპი — მთლიანად თავის ფერში.
        ზოლი მუქია (სათაურის გაგრძელება), რომ მენიუდ იკითხებოდეს და დოკუმენტების ველებში არ აირიოს.
        ეკრანები არ იშლება — გადასვლისას არაფერი იკარგება, დამუშავება ფონურად გრძელდება."""
        f = self.f
        band = tk.Frame(parent, bg=NAV_BAND); band.pack(fill="x", after=after)
        row = tk.Frame(band, bg=NAV_BAND); row.pack(padx=12, pady=(2, 6), anchor="w")
        for k in self._nav_keys(key):
            icon, title, topic, _addr, color = STAGES[k]
            cur = k == key

            def build(t, icon=icon, title=title, topic=topic, color=color, cur=cur):
                bg = color if cur else CARD
                t.configure(bg=bg)
                tk.Frame(t, bg=_mix(color, "#000000", 0.25) if cur else color, height=4).pack(fill="x")
                r = tk.Frame(t, bg=bg); r.pack(fill="both", expand=True, padx=(10, 8))
                tk.Label(r, image=icons.icon(self, icon, 22, "#FFFFFF" if cur else color), bg=bg).pack(side="left", padx=(2, 10))
                tx = tk.Frame(r, bg=bg); tx.pack(side="left", fill="x", expand=True)
                tk.Label(tx, text=title, bg=bg, fg="white" if cur else color,
                         font=(f["base"][0], f["base"][1], "bold"), anchor="w").pack(anchor="w", pady=(2, 0))
                tk.Label(tx, text=topic, bg=bg, fg="#F1F4FA" if cur else MUTED, font=f["tiny"], anchor="w").pack(anchor="w")
            holder = self._lift_tile(row, 350, 52, build, color, None if cur else self._screen_cmd(k), bg=NAV_BAND, lift=3,
                                     selected=cur)
            holder.pack(side="left", padx=(0, 6))
        return band

    def _lift_tile(self, parent, w, h, build, color, cmd, bg=BG, lift=4, selected=False, shadow=True):
        """ფილა „სივრცული“ ქცევით: მაუსის მიტანისას ამოიწევა (ზემოთ გადაადგილდება), ქვეშ ჩრდილი
        მუქდება და ჩარჩო ფილის ფერს იღებს; დაჭერისას ოდნავ „ჩაიწევა“. გამოიყენება მთავარი ეკრანის
        ფილებზე და ეკრანების მენიუში — ორივე ერთნაირად იქცევა (ვიზუალური კავშირი).
        shadow=False — ჩრდილის გარეშე (v58: მთავარი ეკრანის ფილები; ზომა და ადგილი იგივე რჩება)."""
        holder = tk.Frame(parent, bg=bg, width=w + 9, height=h + lift + 8)
        holder.pack_propagate(False)
        shadow = tk.Frame(holder, bg=_mix(bg, "#000000", 0.12)) if shadow else None
        outer = tk.Frame(holder, bg=color if selected else BORDER, cursor="arrow" if cmd is None else "hand2")
        inner = tk.Frame(outer, bg=CARD); inner.pack(fill="both", expand=True, padx=1, pady=1)
        inner.pack_propagate(False)
        build(inner)
        # მომრგვალებული კუთხეები (Rounder): ფილა, ჩრდილი; ზედა კუთხეებში — ფერადი ზოლის ფერი
        rad = 12 if h > 100 else 8
        outer._round_r, outer._rc_inner = rad, inner
        kids = inner.winfo_children()
        if kids and isinstance(kids[0], tk.Frame):
            outer._rc_in = {"nw": kids[0], "ne": kids[0]}
        if shadow is not None:
            outer._rc_outside = {"se": shadow}
            shadow._round_r = rad
        st = {"on": False}

        def place(mode):
            up = {"rest": 0, "hover": lift, "press": max(1, lift // 3)}[mode] if cmd else 0
            outer.place(x=2, y=lift - up, width=w + 2, height=h + 2)
            if shadow is not None:
                shadow.place(x=4 + up // 2, y=lift + 2 + up, width=w + 2, height=h + 2)
                shadow.configure(bg=_mix(bg, "#000000", 0.12 + 0.10 * (up > 0)))
            if cmd:
                outer.configure(bg=color if mode != "rest" else BORDER)
            outer.lift()
            try:
                self.rounder.relift(outer)
                self.rounder._paint(outer)
                if shadow is not None:
                    self.rounder._paint(shadow)
            except AttributeError:
                pass
        place("rest")
        if cmd is None:
            return holder

        def walk(x):
            yield x
            for ch in x.winfo_children():
                yield from walk(ch)

        def inside():
            # კოორდინატები საკმარისი არ არის: ეკრანები ერთმანეთზეა დადებული და დაფარული ეკრანის ფილაც
            # „მაუსის ქვეშ“ იქნებოდა — ამოწეული დარჩებოდა. ვამოწმებთ, რომელი ვიჯეტია რეალურად მაუსის ქვეშ.
            try:
                w = holder.winfo_containing(*holder.winfo_pointerxy())
            except (tk.TclError, KeyError):
                return False
            while w is not None:
                if w is holder:
                    return True
                w = w.master
            return False

        def enter(_e=None):
            if not st["on"]:
                st["on"] = True; place("hover")

        def leave(_e=None):
            def chk():
                if st["on"] and not inside():
                    st["on"] = False; place("rest")
            holder.after(30, chk)
        for x in walk(holder):
            x._no_hover = isinstance(x, (tk.Frame, tk.Label))
            x.bind("<Enter>", enter, add="+")
            x.bind("<Leave>", leave, add="+")
        parts = [x for x in walk(holder) if not isinstance(x, (tk.Button, RButton))]
        for x in parts:
            x.bind("<ButtonPress-1>", lambda e: place("press"), add="+")
            x.bind("<ButtonRelease-1>", lambda e: place("hover" if inside() else "rest"), add="+")
        on_click(parts, lambda e, c=cmd: c(), group=holder)     # მხოლოდ ფილაზე დაწყებული დაწკაპუნება
        return holder

    # ------------------------------------------------------------ ღილაკების რეაქცია მაუსზე (ყველგან)
    def _hover_setup(self):
        """ყველა ღილაკი (Button, Menubutton, ფასის Radiobutton, დასაწკაპუნებელი Label) მაუსის მიტანისას
        ფერს იცვლის (ღია ფერი — მუქდება, მუქი — ნათდება), ჩარჩოიანს ჩარჩო უმუქდება, დაჭერისას — კიდევ
        უფრო. კოდი, რომელიც ღილაკის ფერს თავად ცვლის (მაგ. არჩეული ფასი), არ ფუჭდება: ფერი აღდგება
        მხოლოდ მაშინ, თუ ის ჯერ კიდევ ჩვენ მიერ დაყენებულია."""
        for cls in ("Button", "Menubutton", "Radiobutton", "Label"):
            self.bind_class(cls, "<Enter>", self._hv_in, add="+")
            self.bind_class(cls, "<Leave>", self._hv_out, add="+")
            self.bind_class(cls, "<ButtonPress-1>", lambda e: self._hv_set(e.widget, 2), add="+")
            self.bind_class(cls, "<ButtonRelease-1>", lambda e: self._hv_set(e.widget, 1), add="+")

    def _hv_ok(self, w):
        try:
            if getattr(w, "_no_hover", False) or str(w.cget("state")) == "disabled":
                return False
            if w.winfo_class() == "Label" and str(w.cget("cursor")) != "hand2":
                return False
            return True
        except Exception:
            return False

    def _hv_in(self, e):
        w = e.widget
        if not self._hv_ok(w) or scrolling():
            return
        if not hasattr(w, "_hv"):
            hl = int(float(str(w.cget("highlightthickness") or 0)))
            w._hv = {"bg": str(w.cget("bg")), "fg": str(w.cget("fg")),
                     "hb": str(w.cget("highlightbackground")) if hl else None}
        self._hv_set(w, 1)

    def _hv_set(self, w, level):
        d = getattr(w, "_hv", None)
        if d is None:
            return
        try:
            base = d["bg"]
            if not base.startswith("#"):
                base = "#%02X%02X%02X" % tuple(v // 257 for v in w.winfo_rgb(base))
            light = _lum(base) > 0.75
            if light:
                nb = _mix(base, "#000000", 0.06 * level)
            else:
                nb = _mix(base, "#FFFFFF", 0.16) if level == 1 else _mix(base, "#000000", 0.12)
            d["cur"] = nb
            w.configure(bg=nb)
            if d["hb"] is not None and d["hb"].startswith("#"):
                w.configure(highlightbackground=_mix(d["hb"], "#000000", 0.25))
            if str(w.cget("text")).startswith("✕"):
                w.configure(fg="#C0392B")
            self._round_now(w)
        except Exception:
            pass

    def _round_now(self, w):
        """ფერი შეიცვალა — მომრგვალებული კუთხეები ახლავე. ადრე კუთხეები ძველი ფერით რჩებოდა (Rounder-ის
        <Enter> ფერის შეცვლამდე ეშვება) და ჩასაგდებ ველზე მაუსის მიტანისას კუთხეებში რკალები ჩანდა."""
        r = getattr(self, "rounder", None)
        if r is not None:
            r.touch(w)

    def _hv_out(self, e):
        w = e.widget
        d = getattr(w, "_hv", None)
        if d is None:
            return
        try:
            if str(w.cget("bg")).upper() == str(d.get("cur")).upper():
                w.configure(bg=d["bg"])
            if d["hb"] is not None:
                w.configure(highlightbackground=d["hb"])
            if str(w.cget("text")).startswith("✕"):
                w.configure(fg=d["fg"])
            self._round_now(w)
        except Exception:
            pass
        try:
            del w._hv
        except AttributeError:
            pass

    # ------------------------------------------------------------ ეკრანებს შორის გადასვლა
    FADE_MS = 200                        # ძველი ეკრანის „ფოტოს“ გაქრობის ხანგრძლივობა

    def _screens(self):
        return (self.home, self.letter, self.order_root, self.send, self.swap)

    def _show(self, frame):
        """ეკრანის გადართვა.
        v23-მდე: pack_forget()/pack() — Windows ახალ ეკრანს ყოველ ჯერზე თავიდან ალაგებდა რამდენიმე ნაბიჯად.
        v24: ეკრანები ერთმანეთზე დადებული + „შემოცურება“ — მაგრამ ეკრანის გადაადგილებისას Windows ველებს
        თავიდან ხატავდა და ისინი წამიერად თეთრდებოდა.
        ახლა: ოთხივე ეკრანი ერთმანეთზეა დადებული და ყოველთვის დალაგებულია (არაფერი გადაადგილდება).
        გადართვამდე ვიღებთ მიმდინარე ეკრანის ფოტოს (wincap) და ზუსტად იმავე ადგილას ვაჩენთ ცალკე უჩარჩოო
        ფანჯარაში — ვიზუალურად არაფერი იცვლება. მის ქვეშ ახალი ეკრანი სრულად იხატება, შემდეგ ფოტო რბილად
        ქრება (გადადნობა). შუალედური მდგომარეობა (თეთრი ველები, ნახევრად დახატული ეკრანი) აღარ ჩანს.
        ფოტოს ვერ გადაღებისას (სხვა სისტემა, ჩაკეცილი ფანჯარა) — უბრალოდ წინ ამოწევა."""
        if hasattr(self, "findbar") and self.findbar.is_open:
            self.findbar.close()
        # v26: ეკრანზე მხოლოდ ხილული ეკრანი დგას. v25-ში ოთხივე ერთმანეთზე იდო და ყოველთვის იხატებოდა —
        # ჩაკეცილი პროგრამის აკეცვისას Windows ოთხივეს თავიდან ხატავდა და ~1 წამი ფანჯარა შავი ჩანდა.
        # დამალული ეკრანი ეკრანიდან იხსნება (place_forget) — მისი შიგთავსი და განლაგება ხელუხლებელია.
        prev = self.current
        if prev is frame:
            self._unpark(frame)
            return
        self.current = frame
        try:                                         # ფოკუსი დამალულ ეკრანის ველში არ უნდა დარჩეს (აკრეფა იქ წავიდოდა)
            fw = self.focus_get()
            if fw is not None and prev is not None and str(fw).startswith(str(prev) + "."):
                self.focus_set()
        except Exception:
            pass
        # v55: ეკრანის ფოტო (wincap) აღარ გამოიყენება — მისი გადაღება/ჩვენება 0.5–1.7 წამს იკავებდა და ახალი
        # ეკრანი ამ დროს ქვემოდან ნელა „ამოდიოდა“. ახლა ხატვა ჩერდება, ახალი ეკრანი ფარულად ლაგდება და იხატება,
        # შემდეგ ერთ კადრში ჩნდება — ძველიდან ახალზე პირდაპირ, შუალედური მდგომარეობის გარეშე.
        t0 = time.perf_counter()
        trans = self._trans_begin(prev, frame) if prev is not None else None
        t1 = time.perf_counter()
        frz = trans is None
        if frz:
            self._freeze(True)
        try:
            theme.ensure(frame)                      # ღამის/დღის რეჟიმი ჯერ არ გადაერთო ამ ეკრანზე
            rd = getattr(self, "rounder", None)
            if rd is not None:
                rd.sync(frame)                       # კუთხეები — გამოჩენამდე (დამალულზე არ ახლდებოდა)
            t2 = time.perf_counter()
            # v55: ყველა ეკრანი ერთხელ დაიდება და დადებული რჩება — გადართვა = მხოლოდ წინ ამოწევა. ადრე დამალული
            # ეკრანი ეკრანიდან იხსნებოდა (place_forget) და ყოველ გამოჩენაზე Windows მის ათასობით ელემენტს თავიდან
            # ქმნიდა/ალაგებდა (~0.5 წმ). 
            # v57: დამალული ეკრანები ფანჯრის გარეთ (მარცხნივ) დგას — დადებული, მაგრამ ხილული არეს გარეთ. ადრე ოთხივე
            # ხილულ ეკრანის ქვეშ იდო და ჩაკეცვა-აკეცვისას/გაშვებისას Windows-ი ოთხივეს ხატავდა (~1–2 წმ შავი
            # მართკუთხედები). ფანჯრის გარეთ მდგარ ელემენტს Windows არ ხატავს, გადართვა კი მხოლოდ გადაადგილებაა.
            # v57: ეკრანი ფანჯარაში პირველად მისი პირველი გახსნისას დაიდება (გაშვებისას — მხოლოდ მთავარი ეკრანი: Windows-ს
            # ხუთის ნაცვლად ერთი ეკრანის ელემენტები ექმნება და ეხატება)
            for fr in self._screens():
                if fr is frame:
                    self._unpark(fr)
                elif fr is prev:
                    self._park(fr)
            frame.lift()
            if frz:
                self.update_idletasks()
        except tk.TclError:
            pass
        finally:
            if frz:
                self._freeze(False)
        t3 = time.perf_counter()
        paint_sync(self)
        if self._perf:
            import perf
            t4 = time.perf_counter()
            perf.mark(f"show {frame.winfo_name()}: {1000 * (t4 - t0):.0f}ms (cover {1000 * (t1 - t0):.0f}, "
                      f"sync {1000 * (t2 - t1):.0f}, place {1000 * (t3 - t2):.0f}, paint {1000 * (t4 - t3):.0f}) "
                      f"theme={theme.MODE}", self._perf)
        self._trans_end(trans)

    @staticmethod
    def _park(fr):
        """დამალული ეკრანი — ფანჯრის მარცხნივ, ხილული არეს გარეთ (ზომა უცვლელია — ხელახალი განლაგება არ სჭირდება)."""
        fr.place(relx=-2.0, x=0, rely=0, y=0, relwidth=1, relheight=1, width="", height="")

    @staticmethod
    def _unpark(fr):
        fr.place(relx=0, x=0, rely=0, y=0, relwidth=1, relheight=1, width="", height="")

    XFADE_MS = 130                           # ძველი ეკრანიდან ახალზე გადადნობა (რბილი გახსნა)

    def _trans_begin(self, prev, frame):
        """გადასვლის დასაწყისი (დაჭერისთანავე): ძველი ეკრანის კადრი ზემოდან. თუ ახალი ეკრანი უკვე გვინახავს
        (მისი ბოლო კადრი შენახულია), ის ძველის ქვეშ იდება და გადადნობა მაშინვე იწყება — ცალკე ნაკადში, სანამ
        Tk ნამდვილ ეკრანს ხატავს. პირველ გახსნაზე გადადნობა ეკრანის დახატვის შემდეგ იწყება."""
        self._trans_abort()
        if not ud.IS_WIN or self.state() not in ("zoomed", "normal"):
            return None
        try:
            import wincap
            old = wincap.Snapshot(self)
        except Exception:
            return None
        # v57: ახალი ეკრანის ძველი (წინა ნახვისას გადაღებული) კადრი აღარ გამოიყენება — ის ხშირად ნამდვილს აღარ
        # ემთხვეოდა (შევსებული ველები, მონიშვნები, კუთხეები) და გადადნობის ბოლოს გამოსახულება „ხტებოდა“. ახლა ახალი
        # ეკრანი ძველი ეკრანის კადრის ქვეშ ბოლომდე იხატება და მხოლოდ შემდეგ იწყება მოკლე გადადნობა.
        new = None
        st = {"old": old, "prev": prev, "frame": frame, "under": None, "top": None}
        try:
            if new is not None:
                st["under"] = wincap.Overlay(self, new)
            st["top"] = wincap.Overlay(self, old)
        except Exception:
            self._trans_close(st)
            old.free()
            return None
        if new is not None:
            st["done"] = []
            wincap.fade_async(st["top"], self.XFADE_MS, st["done"])
        self._trans = st
        return st

    def _trans_end(self, st):
        if st is None:
            return
        st["free"] = st["old"]                      # კადრი ფენის დახურვისას თავისუფლდება
        if "done" not in st:
            import wincap
            st["done"] = []
            wincap.fade_async(st["top"], self.XFADE_MS, st["done"])
        self._trans_poll(st)

    def _trans_poll(self, st):
        if getattr(self, "_trans", None) is not st:
            return
        if st["done"]:
            self._trans_close(st)
            self._trans = None
            return
        self.after(15, lambda: self._trans_poll(st))

    def _trans_close(self, st):
        for k in ("top", "under"):
            ov = st.get(k)
            if ov is not None:
                ov.close()
                st[k] = None
        sn = st.pop("free", None)
        if sn is not None:
            try:
                sn.free()
            except Exception:
                pass

    def _trans_abort(self):
        st = getattr(self, "_trans", None)
        if st is not None:
            self._trans_close(st)
            self._trans = None

    def _snaps_clear(self):
        for sn in self.__dict__.get("_snaps", {}).values():
            try:
                sn.free()
            except Exception:
                pass
        self._snaps = {}

    def _cover_show(self):
        if not ud.IS_WIN or self.state() not in ("zoomed", "normal"):
            return None
        self._cover_kill()
        try:
            import wincap
            pic = wincap.capture(self)
        except Exception:
            log_error(traceback.format_exc())
            pic = None
        if pic is None:
            return None
        try:
            buf = io.BytesIO(); pic.save(buf, "PNG")
            img = tk.PhotoImage(master=self, data=base64.b64encode(buf.getvalue()).decode())
            # ახალი უჩარჩოო ფანჯარა (არა ძველის ხელახლა ჩვენება: Windows-ზე ხელახლა ჩვენებისას Tk ფოკუსს
            # გადაიტანდა და პროგრამის სათაურის ზოლი წამიერად „ჩაქრებოდა“). ჯერ სრულიად გამჭვირვალეა,
            # დაიხატება და მხოლოდ შემდეგ ხდება ხილული — თვითონ გამოჩენაც შეუმჩნეველია.
            cov = tk.Toplevel(self)
            cov.overrideredirect(True)
            cov.attributes("-alpha", 0.0)
            cov.transient(self)
            cov.geometry(f"{self.winfo_width()}x{self.winfo_height()}+{self.winfo_rootx()}+{self.winfo_rooty()}")
            lb = tk.Label(cov, image=img, bd=0, highlightthickness=0, padx=0, pady=0)
            lb._no_round = True
            lb.image = img
            lb.pack()
            cov.update_idletasks()
            cov.update()
            cov.attributes("-alpha", 1.0)
            cov.update_idletasks()
            self._cover = cov
            return cov
        except Exception:
            log_error(traceback.format_exc())
            self._cover_kill()
            return None

    def _cover_fade(self, cov, t0):
        try:
            if not cov.winfo_exists() or getattr(self, "_cover", None) is not cov:
                return
            t = min(1.0, (time.perf_counter() - t0) * 1000 / self.FADE_MS)
            e = t * t * (3 - 2 * t)                  # რბილი დასაწყისი და დასასრული
            if t >= 1:
                self._cover_kill()
                self._unmap_others()
                return
            cov.attributes("-alpha", 1.0 - e)
            self.after(15, lambda: self._cover_fade(cov, t0))
        except tk.TclError:
            self._cover_kill()
            self._unmap_others()

    def _unmap_others(self):
        for fr in self._screens():
            if fr is not self.current:
                try:
                    fr.place_forget()
                except tk.TclError:
                    pass

    def _cover_kill(self):
        cov = getattr(self, "_cover", None)
        self._cover = None
        if cov is not None:
            try:
                cov.destroy()
            except tk.TclError:
                pass

    def show_home(self):
        self._show(self.home)

    def show_order(self):
        self._show(self.order_root)

    def show_letter(self):
        self._show(self.letter)

    def show_send(self):
        self._show(self.send)

    def show_swap(self):
        self._show(self.swap)

    def show_swap_send(self):
        """მეორე ფილა (ბრძანების გაგზავნა — მხარის ჩანაცვლება) — ეკრანი შემდეგ ვერსიაში დაემატება."""
        messagebox.showinfo("კორესპონდენცია — ბრძანების გაგზავნა",
                            "ეს ეკრანი მომდევნო განახლებაში დაემატება.\n\n"
                            "ამჟამად მზადაა „ბრძანება — მხარის ჩანაცვლების თაობაზე“.")

    def template_menu(self, mb, keys):
        menu = PopMenu(mb)
        for k in keys:
            menu.add_command(label=f"რედაქტირება: {ud.TEMPLATES[k][1]}", command=lambda k=k: self.edit_template(k),
                             icon="edit", color=BLUE)
        menu.add_command(label="შაბლონების საქაღალდის გახსნა", command=lambda: ud.open_path(ud.DATA_DIR), icon="folder")
        menu.add_separator()
        for k in keys:
            menu.add_command(label=f"საწყისის აღდგენა: {ud.TEMPLATES[k][1]}…", command=lambda k=k: self.restore_template(k),
                             icon="undo", color=MUTED)
        menu.add_separator()
        menu.add_command(label="ბრუნვების ლექსიკონი…", command=self.open_lexicon, icon="lexicon")
        mb.configure(menu=menu)

    # ------------------------------------------------------------ ბრუნვების ლექსიკონი (v37)
    def open_lexicon(self, word=None, gen=None):
        w = getattr(self, "_lexicon_win", None)
        if w is not None and w.winfo_exists():
            w.deiconify(); w.lift(); w.focus_force()
            if word:
                w.edit(word, gen)
            return
        self._lexicon_win = LexiconDialog(self, word, gen)

    def _lexicon_changed(self):
        """ლექსიკონი შეიცვალა — პირების ცოცხალი გადახედვა მაშინვე ახლდება (მისამართი — შემდეგ დამუშავებაზე)."""
        for fn in (getattr(self, "_preview", None), getattr(self.send, "_preview", None) if hasattr(self, "send") else None,
                   getattr(self.swap, "_preview", None) if hasattr(self, "swap") else None):
            try:
                if fn:
                    fn()
            except Exception:
                pass

    # ------------------------------------------------------------ ხელით შესწორებული ბრუნვა → ლექსიკონი (v38)
    # ადრე (v37) ველიდან გასვლისას ეკრანის კუთხეში შეტყობინება ჩნდებოდა „დავამატო ლექსიკონში?“. ახლა ველსა და
    # სტატუსის ნიშანს შორის რბილად ჩნდება პატარა ხატულა (წიგნი); დაჭერით — ფანჯარა, სადაც ჩანს, რა ჩაიწერება
    # ლექსიკონში, საჭიროებისას სწორდება და „დამატება“ ღილაკით ინახება. ადგილი ხატულისთვის ყოველთვის
    # დაჯავშნულია — მისი გამოჩენა ველს არ ავიწროებს (განლაგება არ იძვრის).
    LEX_BG, LEX_FG = "#EAF1FD", BLUE

    def _lex_slot(self, row, owner):
        b = self._btn(row, "", lambda: self._lex_open(owner), bg=CARD, active="#DCE6F6", fg=CARD,
                      padx=6, pady=4, icon="book", state="disabled")
        b.pack(side="right", padx=(6, 0))
        b._lex_on = False
        owner.lex_btn = b
        owner.lex_tip = Tooltip(b)
        owner.lex_tip.text = ""
        owner.lex_pairs = []
        return b

    def _lex_soon(self, owner):
        """აკრეფისას — მცირე პაუზის შემდეგ (ყოველ ასოზე არა)."""
        a = getattr(owner, "_lex_after", None)
        if a:
            try:
                self.after_cancel(a)
            except Exception:
                pass
        owner._lex_after = self.after(700, lambda: self._lex_check(owner))

    def _lex_candidates(self, owner):
        """ავტომატურად ჩაწერილი და ხელით შესწორებული მისამართის შედარება სიტყვა-სიტყვით: სადაც ერთი სიტყვა
        მეორით შეიცვალა და ის პროგრამამ თავად გადაიყვანა ნათესაობითში (engine.RECENT_GEN) — [(სიტყვა,
        ახალი ნათესაობითი)]. თუ საწყისი ფორმა უცნობია, მაგრამ სიტყვა ნათესაობითშია („…ის“), საწყისი ფორმა
        მიახლოებით გამოიცნობა — ფანჯარაში მაინც შესწორდება."""
        import difflib
        import lexicon
        auto = (getattr(owner, "_auto_addr", "") or "").strip()
        try:
            cur = owner.vars["address"].get().strip()
        except Exception:
            return []
        if not auto or not cur or auto == cur:
            return []
        clean = lambda t: t.strip(",.;:„“\"()").rpartition(".")[2]
        a, c = auto.split(), cur.split()
        out = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, c, autojunk=False).get_opcodes():
            if op != "replace" or i2 - i1 != j2 - j1:
                continue
            for x, y in zip(a[i1:i2], c[j1:j2]):
                x, y = clean(x), clean(y)
                if not x or not y or x == y or not re.fullmatch(r"[ა-ჰ][ა-ჰ\-]*", y):
                    continue
                nom = engine.RECENT_GEN.get(x)
                if not nom and re.search(r"(ის|ს)$", x):
                    nom = re.sub(r"ის$", "ი", x) if x.endswith("ის") else x[:-1]
                if not nom or lexicon.lookup(nom) == y or (nom, y) in out:
                    continue
                out.append((nom, y))
        return out

    def _lex_check(self, owner):
        try:
            b = getattr(owner, "lex_btn", None)
            if b is None or not b.winfo_exists():
                return
            done = self.__dict__.setdefault("_lex_done", set())
            pairs = [p for p in self._lex_candidates(owner) if p not in done]
            owner.lex_pairs = pairs
            if pairs:
                owner.lex_tip.text = ("ბრუნვა ხელით შეასწორეთ — დავამატო ლექსიკონში?\n" +
                                      "\n".join(f"„{n}“ → „{g}“" for n, g in pairs))
                if not b._lex_on:
                    b._lex_on = True
                    b.configure(state="normal", icon="book")
                    animate(b, {"bg": self.LEX_BG, "fg": self.LEX_FG}, 420)
            else:
                self._lex_hide(owner)
        except Exception:
            log_error(traceback.format_exc())

    def _lex_hide(self, owner, ok=False):
        b = getattr(owner, "lex_btn", None)
        if b is None or not b._lex_on:
            return
        b._lex_on = False
        owner.lex_tip.text = ""
        b.configure(state="disabled") if not ok else None
        if ok:                                       # დაემატა — წამით მწვანე ნიშანი, შემდეგ რბილად ქრება
            b.configure(icon="check", bg="#E3F4EA", fg=GREEN)
            animate(b, {"bg": CARD, "fg": CARD}, 500, delay=900,
                    done=lambda: (b.configure(state="disabled", icon="book") if not b._lex_on else None))
        else:
            animate(b, {"bg": CARD, "fg": CARD}, 320)

    def _lex_open(self, owner):
        pairs = list(getattr(owner, "lex_pairs", []) or [])
        if not pairs:
            return
        w = getattr(self, "_lexadd_win", None)
        if w is not None and w.winfo_exists():
            w.close()
        self._lexadd_win = LexAddDialog(self, owner, pairs)

    # ------------------------------------------------------------ კოპირება / ჩასმა / Ctrl+Z / Ctrl+Y
    # Windows-ზე ქართული განლაგებისას Ctrl+C/V/Z არ მუშაობს (ასოები სხვაა) — ამიტომ ღილაკს
    # ვცნობთ ფიზიკური კოდით, განლაგების მიუხედავად.
    _VK_WIN = {67: "copy", 86: "paste", 88: "cut", 65: "all", 90: "undo", 89: "redo"}
    _VK_X11 = {54: "copy", 55: "paste", 53: "cut", 38: "all", 52: "undo", 29: "redo"}

    # ------------------------------------------------------------ მაუსის რგოლი / თაჩპადის ორი თითი
    def _wheel_setup(self):
        self._pending_px, self._pending_ev, self._flush_id, self._diag = 0, None, None, 0
        self.bind_all("<MouseWheel>", self._on_wheel, add="+")
        self.bind_all("<Shift-MouseWheel>", lambda e: "break", add="+")
        try:            # Tk 9 (Python 3.14+): ლეპტოპის თაჩპადის ორი თითი ცალკე მოვლენად მოდის
            self.bind_all("<TouchpadScroll>", self._on_touchpad, add="+")
            for cls in ("TCombobox", "Text", "Entry", "Canvas", "Frame", "Label", "TScrollbar", "Scrollbar", "Listbox"):
                self.bind_class(cls, "<TouchpadScroll>", lambda e: None)
        except tk.TclError:
            pass
        self.bind_all("<Button-4>", lambda e: self._scroll_px(e, -60), add="+")
        self.bind_all("<Button-5>", lambda e: self._scroll_px(e, 60), add="+")
        # ჩამოსაშლელ სიაზე რგოლი მნიშვნელობას არ უნდა ცვლიდეს — გვერდი გადაიხვიოს
        for cls in ("TCombobox", "Text", "Entry", "Radiobutton", "Checkbutton", "Button", "Menubutton", "TScrollbar"):
            self.bind_class(cls, "<MouseWheel>", lambda e: None)

    def _canvas_under(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except Exception:
            w = None
        while w is not None:
            if w in self.scrollables:
                return w
            if isinstance(w, tk.Text) and w is self.log:
                return w                         # ჟურნალი — თავისი გადახვევა
            w = w.master
        return None

    def _diag_log(self, e, kind):
        if self._diag < 15:          # პირველი რამდენიმე მოვლენა — დიაგნოსტიკისთვის (scroll.log)
            self._diag += 1
            try:
                with open(os.path.join(ud.DATA_DIR, "scroll.log"), "a", encoding="utf-8") as f:
                    f.write(f"{kind} delta={getattr(e, 'delta', None)} x={e.x_root} y={e.y_root} tk={tk.TkVersion}\n")
            except Exception:
                pass

    def _line_px(self):
        """ერთი „ხაზის“ გადახვევა პიქსელებში — Chrome-ის (და Claude-ის აპის) წესით: რგოლის ერთი ნაბიჯი (delta 120)
        = Windows-ის „ხაზების რაოდენობა“ (ჩვეულებრივ 3) × 100/3 px = 100 px. settings.json → "scroll_speed"
        (1.0 = Chrome-ის სიჩქარე) — სურვილისამებრ დასაზუსტებლად."""
        v = getattr(self, "_line_px_v", None)
        if v is None:
            lines = 3
            if ud.IS_WIN:
                try:
                    import ctypes
                    n = ctypes.c_uint(3)
                    if ctypes.windll.user32.SystemParametersInfoW(0x0068, 0, ctypes.byref(n), 0):   # SPI_GETWHEELSCROLLLINES
                        lines = int(n.value)
                except Exception:
                    pass
            if not 1 <= lines <= 20:             # „მთელი გვერდი“ (0xFFFFFFFF) ან 0 — ჩვეულებრივი მნიშვნელობა
                lines = 3
            k = self.settings.get("scroll_speed", 1.0)
            k = float(k) if isinstance(k, (int, float)) and 0.2 <= k <= 3 else 1.0
            v = self._line_px_v = lines * 100 / 3 * k
        return v

    def _on_wheel(self, e):
        # მაუსის რგოლი — delta=±120 (ერთი ნაბიჯი = 3 ხაზი = 100 px, როგორც Chrome-ში), რბილად.
        # v43: ადრე 70 px + სწრაფ ტრიალზე 2.4-ჯერადი აჩქარება — გადახვევა ზედმეტად სწრაფი იყო
        self._diag_log(e, "wheel")
        self._wacc += -e.delta / 120 * self._line_px()
        px = int(self._wacc)
        if px:
            self._wacc -= px
            self._scroll_px(e, px)
        return "break"

    def _on_touchpad(self, e):
        self._diag_log(e, "touchpad")
        try:
            dx, dy = (int(v) for v in self.tk.splitlist(self.tk.call("tk::PreciseScrollDeltas", e.delta)))
        except Exception:
            return "break"
        if dy:
            # თაჩპადი — თითს უშუალოდ მიჰყვება. v43: delta-ს ერთეული რგოლის 1/120 ნაბიჯია → Chrome-ის მსგავსად
            # 120 ერთეული = 100 px (ადრე ×2 = 240 px — თითქმის 2.5-ჯერ სწრაფი, ზედმეტად „მგრძნობიარე“)
            self._scroll_px(e, -dy * self._line_px() / 120, smooth=False)
        return "break"

    def _scroll_px(self, e, px, smooth=True):
        """გადახვევას ვაგროვებთ და ეკრანზე ~60-ჯერ წამში ვხატავთ — ჩვენება აღარ „იწელება“."""
        cv = self._canvas_under(e)
        if cv is None or not cv.winfo_ismapped():
            return
        if isinstance(cv, tk.Text):
            cv.yview_scroll(1 if px > 0 else -1, "units"); return
        if isinstance(cv, ScrollArea):
            cv.scroll_by(px, smooth); return
        if self._pending_ev is not None and self._pending_ev is not cv:
            self._pending_px = 0
        self._pending_ev = cv
        self._pending_px += px
        if self._flush_id is None:
            self._flush_id = self.after(16, self._flush_scroll)

    def _flush_scroll(self):
        self._flush_id = None
        cv, px = self._pending_ev, self._pending_px
        self._pending_px = 0
        if not cv or not px:
            return
        top, bottom = cv.yview()
        if (px < 0 and top <= 0) or (px > 0 and bottom >= 1):
            return
        cv.yview_scroll(px, "units")
        cv.update_idletasks()        # მაშინვე გადავხატოთ

    def _edit_bindings(self):
        self._wheel_setup()
        # Ctrl+F — ძებნა (ქართულ განლაგებაზეც: ფიზიკური კოდით), F3 — შემდეგი
        self.bind_all("<Control-KeyPress>", self._ctrl_find, add="+")
        self.bind_all("<F3>", lambda e: self.findbar.step(1) if self.findbar.is_open else self.findbar.open())
        for cls in ("Entry", "TCombobox", "Text"):
            self.bind_class(cls, "<Control-KeyPress>", self._ctrl_key)
            self.bind_class(cls, "<Button-3>", self._ctx_menu)
        # ქართული ასოები Windows 10-ზე (იხ. _fix_key_char): v39 — Tk-ის ჩასმამდე (ადრე შემდეგ ვასწორებდით)
        if ud.IS_WIN:
            for cls in ("Entry", "TEntry", "TCombobox", "Text", "Spinbox", "TSpinbox"):
                _prepend_class_binding(self, cls, "<KeyPress>", _fix_key_char)
        for v in list(self.vars.values()) + [self.rep_name, self.rep_pn, self.cond_code]:
            self.hist[str(v)] = History(v)

    def _ctrl_find(self, e):
        if (e.keysym or "").lower() == "f" or e.keycode == (70 if ud.IS_WIN else 41):
            self.findbar.open()
            return "break"
        return None

    def _action(self, e):
        ks = (e.keysym or "").lower()
        latin = {"c": "copy", "v": "paste", "x": "cut", "a": "all", "z": "undo", "y": "redo"}
        if ks in latin:
            return latin[ks]
        return (self._VK_WIN if ud.IS_WIN else self._VK_X11).get(e.keycode)

    def _ctrl_key(self, e):
        act = self._action(e)
        if not act:
            return None
        self._do(e.widget, act)
        return "break"

    def _do(self, w, act):
        if act in ("copy", "paste", "cut"):
            w.event_generate({"copy": "<<Copy>>", "paste": "<<Paste>>", "cut": "<<Cut>>"}[act])
        elif act == "all":
            if isinstance(w, tk.Text):
                w.tag_add("sel", "1.0", "end-1c")
            else:
                w.select_range(0, "end"); w.icursor("end")
        elif act in ("undo", "redo"):
            if isinstance(w, tk.Text):
                try:
                    w.edit_undo() if act == "undo" else w.edit_redo()
                except tk.TclError:
                    pass
            else:
                h = self.hist.get(str(w.cget("textvariable")))
                if h:
                    h.undo() if act == "undo" else h.redo()

    def _ctx_menu(self, e):
        w = e.widget
        try:
            w.focus_set()
        except Exception:
            pass
        m = PopMenu(self)
        for label, act, key in (("ამოჭრა", "cut", "Ctrl+X"), ("კოპირება", "copy", "Ctrl+C"),
                                ("ჩასმა", "paste", "Ctrl+V"), (None, None, None),
                                ("ყველას მონიშვნა", "all", "Ctrl+A"), (None, None, None),
                                ("დაბრუნება", "undo", "Ctrl+Z"), ("გამეორება", "redo", "Ctrl+Y")):
            if label is None:
                m.add_separator()
            else:
                m.add_command(label=label, accelerator=key, command=lambda a=act: self._do(w, a))
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def _reset_history(self):
        for h in self.hist.values():
            h.reset()
        try:
            self.persons.edit_reset()
        except Exception:
            pass

    # ------------------------------------------------------------ files
    def _on_drop(self, ev):
        self._add(self.tk.splitlist(ev.data))

    def add_files(self):
        init = self.settings.get("last_in") or os.path.expanduser("~")
        paths = filedialog.askopenfilenames(title="აირჩიეთ ქეისის დოკუმენტები", initialdir=init,
                                            filetypes=[("PDF / DjVu", "*.pdf *.PDF *.djvu *.DJVU *.djv"), ("ყველა ფაილი", "*.*")])
        if paths:
            self.settings["last_in"] = os.path.dirname(paths[0]); ud.save_settings(self.settings)
            self._add(paths)

    def _add(self, paths):
        have = {path_key(ud.original_of(f["path"])) for f in self.files}
        new = []
        for p in expand_paths(paths):
            if path_key(p) not in have:
                have.add(path_key(p)); new.append(p)
        if not new:
            return
        # ფაილი სიაში მაშინვე ჩნდება („⏳ ამოცნობა…“), ტიპი კი ფონურად დგინდება
        self._show_added([(p, "pending") for p in new])
        self.status.configure(text="ფაილების ტიპის დადგენა…")
        for p in new:
            def work(p=p):
                try:
                    k = engine.classify_path(p)
                except Exception as e:
                    k = "other"; self.q.put(("log", f"შეცდომა {os.path.basename(p)}: {e}"))
                self.q.put(("kind", (p, k)))
            self.worker.submit(work, priority=0)

    def _show_added(self, items):
        for p, k in items:
            row = tk.Frame(self.flist, bg=CARD); row.pack(fill="x", pady=2)
            rec = {"path": p, "kind": k, "row": row}
            self._reg_row(p, row)
            badge = self._menubtn(row, "", bg=KIND_COLOR[k], activebackground=KIND_COLOR[k], font=self.f["tiny"],
                                  width=13, padx=6, pady=3)
            m = PopMenu(badge)
            for kk, nm in engine.KINDS.items():
                m.add_command(label=nm, command=lambda r=rec, kk=kk: (self._set_kind(r, kk), self.schedule_process()),
                              icon="dot", color=KIND_COLOR.get(kk, MUTED))
            badge.configure(menu=m)
            badge.pack(side="left")
            rec["badge"] = badge
            self._pages_btn(row, lambda: self.schedule_process(300), rec, self)
            name = os.path.basename(p)
            lbl = tk.Label(row, text=" " + (name if len(name) <= 24 else name[:22] + "…"), bg=CARD, fg=TEXT,
                           font=self.f["small"], anchor="w")
            lbl.pack(side="left", fill="x", expand=True)
            self._name_tip(rec, lbl)
            for w_ in (row, lbl):
                w_.bind("<Double-Button-1>", lambda e, r=rec: open_file(r["path"]))
            x = tk.Label(row, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=self.f["base"])
            x.pack(side="right"); on_click(x, lambda e, r=rec: self._remove(r))
            self.files.append(rec)
            self._set_kind(rec, k)
        self._log(f"დაემატა {len(items)} ფაილი.")
        self.update_idletasks()

    def _name_tip(self, rec, lbl):
        """ფაილის სახელის მინიშნება; „მხოლოდ პროგრამაში“ შეცვლილი დოკუმენტი ლურჯი სახელით ჩანს."""
        tip = rec.get("tip")
        if tip is None:
            tip = rec["tip"] = Tooltip(lbl)
            rec["name_lbl"] = lbl
        path = rec["path"]
        src = ud.original_of(path)
        edited = src != path
        tip.text = src + ("\n✎ შეცვლილია მხოლოდ პროგრამაში (დახურვისას წაიშლება) — საქაღალდეში ძველი ვერსიაა" if edited else "") \
            + "\n(ორმაგი დაწკაპუნება — ფაილის გახსნა)"
        rec["name_lbl"].configure(fg=BLUE if edited else TEXT)

    def _pages_btn(self, row, reprocess, rec, owner):
        """ფაილის სტრიქონში — ტიპის ნიშნის მარჯვნივ: გვერდების რედაქტორი (PDF/DjVu)."""
        def done(new_path):
            self._after_pages(new_path, reprocess, rec, owner)
        b = light_btn(self, row, "", lambda: self._open_pages(rec["path"], done), fg=MUTED, icon="pages",
                      bg=CARD, active="#EEF3FB", padx=5, pady=3, font=self.f["tiny"])
        b.pack(side="left", padx=(6, 0))
        Tooltip(b).text = "გვერდების რედაქტირება (გადალაგება, წაშლა, მობრუნება)"
        return b

    def _after_pages(self, path, reprocess, rec, owner):
        """გვერდები შეიცვალა — დოკუმენტი თავიდან იკითხება და მუშავდება. path — სადაც შედეგი ჩაიწერა (საწყისი
        ფაილი ან პროგრამის ასლი): სია ამ ფაილზე გადადის. თუ ფაილის ტიპი ვერ დადგინდა („სხვა“ — ხშირად
        გვერდულად დასკანერებული გვერდის გამო), მობრუნების შემდეგ ტიპიც თავიდან დგინდება."""
        if path != rec["path"]:
            rec["path"] = path
            try:
                if rec["row"].winfo_exists():
                    self._reg_row(path, rec["row"])
                    self._name_tip(rec, rec["name_lbl"])
            except Exception:
                log_error(traceback.format_exc())
        if owner is None or rec.get("kind") != "other":
            reprocess()
            return
        res = {}

        def job():
            try:
                res["k"] = engine.classify_path(path)
            except Exception:
                res["k"] = "other"
        self.worker.submit(job, priority=-1)

        def wait():
            if "k" not in res:
                self.after(80, wait)
                return
            k = res["k"]
            try:
                if k != "other" and rec.get("kind") == "other" and rec["row"].winfo_exists():
                    owner._set_kind(rec, k)
            except Exception:
                log_error(traceback.format_exc())
            reprocess()
        self.after(80, wait)

    def _open_pages(self, path, reprocess):
        if not path.lower().endswith((".pdf", ".djvu", ".djv")):
            messagebox.showinfo("გვერდების რედაქტირება", "გვერდების რედაქტირება შესაძლებელია მხოლოდ PDF და DjVu ფაილებში.")
            return
        if not os.path.exists(path):
            messagebox.showerror("გვერდების რედაქტირება", "ფაილი ვეღარ მოიძებნა:\n" + path)
            return
        PageEditor(self, path, reprocess)

    def _set_kind(self, rec, k):
        rec["kind"] = k
        rec["badge"].configure(text=SHORT_KIND[k] + " ▾", bg=KIND_COLOR[k], activebackground=KIND_COLOR[k])

    def _remove(self, rec):
        rec["row"].destroy()
        self.files = [f for f in self.files if f is not rec]
        self.schedule_process()

    def new_case(self):
        snap = {"files": [(f["path"], f["kind"]) for f in self.files], "fee": self.fee.get(),
                "manual": {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"}}
        self._smooth_clear(self, lambda: (self._new_case(), self._offer_undo(self, snap)))

    def _restore_case(self, snap):
        self._new_case()
        self._restore_manual = dict(snap["manual"])
        self.fee.set(snap["fee"])
        self._show_added(snap["files"])
        self.schedule_process(150)

    def _new_case(self):
        self.gen += 1
        if self._proc_after:                     # ძველი ქეისის დაგეგმილი დამუშავება აღარ გაეშვას
            self.after_cancel(self._proc_after); self._proc_after = None
        for f in self.files:
            f["row"].destroy()
        self.files = []
        self.log.delete("1.0", "end")
        self.reset_form()
        self.status.configure(text="ახალი ქეისი — დაამატეთ დოკუმენტები.")

    # ------------------------------------------------------------ processing
    def process(self):
        if self._proc_after:
            self.after_cancel(self._proc_after); self._proc_after = None
        if not self.files:
            messagebox.showinfo("ბრძანება", "ჯერ დაამატეთ ქეისის დოკუმენტები.")
            return
        self.gen += 1
        gen = self.gen
        paths = [f["path"] for f in self.files]
        kinds = {f["path"]: f["kind"] for f in self.files}
        self.btn_proc.configure(state="disabled", text="მუშავდება…")
        self.status.configure(text="დოკუმენტები მუშავდება (სკანის წაკითხვას რამდენიმე წამი სჭირდება)…")
        self._log("დამუშავება დაიწყო…")

        self._jobs += 1

        def work():
            # ყოველთვის ვაბრუნებთ პასუხს (თუნდაც „skip“) — ადრე მოძველებული დამუშავება უხმოდ წყდებოდა
            # და ღილაკი „მუშავდება…“ სამუდამოდ გათიშული რჩებოდა (მაგ. ფაილის წაშლის შემდეგ)
            if gen != self.gen:          # ამასობაში ახალი ფაილები დაემატა — ეს დამუშავება აღარ გვჭირდება
                self.q.put(("skip", gen)); return
            try:
                fld, extra = engine.process(paths, kinds, log=lambda m: self.q.put(("log", m)))
                self.q.put(("done", (fld, extra, gen)))
            except Exception:
                tb = traceback.format_exc(); log_error(tb)
                self.q.put(("error", (tb, gen)))
        self.worker.submit(work)

    def _job_finished(self):
        self._jobs = max(0, self._jobs - 1)
        if self._jobs == 0:
            self.btn_proc.configure(state="normal", text="დამუშავება  ▶")

    def schedule_process(self, delay=900):
        """ავტომატური დამუშავება: ფაილების დამატებიდან ~1 წამში (რამდენიმე ჩაგდება → ერთი დამუშავება)."""
        if self._proc_after:
            self.after_cancel(self._proc_after); self._proc_after = None
        self.gen += 1
        if any(f["kind"] == "pending" for f in self.files):
            return                               # ჯერ ყველა ფაილის ტიპი უნდა დადგინდეს
        if self.files:
            self.status.configure(text="დამუშავება იწყება…")
            self._proc_after = self.after(delay, self.process)

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self._log(data)
                elif kind == "added":
                    self._show_added(data)
                elif kind == "kind":
                    p, k = data
                    for rec in self.files:
                        if rec["path"] == p and rec["kind"] == "pending":
                            self._set_kind(rec, k)
                    self.schedule_process()
                elif kind == "skip":
                    self._job_finished()
                elif kind == "done":
                    fld, extra, gen = data
                    self._job_finished()
                    if gen != self.gen:
                        continue
                    self._fill(fld, extra)
                    self._log("მზადაა.")
                    self.status.configure(text="მზადაა — გადახედეთ ფერად ველებს, აირჩიეთ საფასური და დააჭირეთ „ბრძანების შექმნა“.")
                elif kind == "error":
                    tb, gen = data
                    self._job_finished()
                    self._log("შეცდომა:\n" + tb)
                    if gen == self.gen:
                        messagebox.showerror("შეცდომა", tb[-800:])
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _log(self, m):
        self.log.insert("end", m + "\n"); self.log.see("end")

    # ------------------------------------------------------------ form
    def _set_status(self, k, st, tip=""):
        n = len(self._sources.get(k, [])) if hasattr(self, "_sources") else 0
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": "✎ ხელით", "empty": ""}[st]
        status_anim(self.entries[k], self.chips[k], st, txt)
        self.tips[k].text = tip

    def reset_form(self):
        self._filling = True
        self._sources = {}
        for k, v in self.vars.items():
            v.set("")
            self._set_status(k, "empty")
        self.entries["oblig_num"].configure(values=[])
        self.fee.set(""); self.fee_warn.configure(text="")
        self.persons.delete("1.0", "end")
        self.rep_var.set(False); self.rep_name.set(""); self.rep_pn.set("")
        self.rep_cands.configure(values=[])
        self.rep_info.configure(text=""); self._rep_img = None; self.rep_crop.configure(image="")
        for e in self.rep_entries:
            e.configure(bg="white")
        self.cond_var.set(False); self.cond_code.set(""); self.cond_info.configure(text="")
        self._cond_toggle()
        self.crop_side.hide()
        self.banner.hide(); self.extra = {}
        self._filling = False
        self._rep_toggle()
        self._reset_history()

    def _fill(self, fld, extra):
        fee = self.fee.get()
        manual = {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"}
        manual.update(self.__dict__.pop("_restore_manual", None) or {})   # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        self.reset_form()
        self.fee.set(fee)
        self._filling = True
        self.extra = extra
        for k, f in fld.items():
            if k not in self.vars:
                continue
            self.vars[k].set(fix_symbols(f.best() or ""))
            if k == "address":
                self._auto_addr = self.vars[k].get()           # (ლექსიკონი: ხელით შესწორების ამოცნობა)
            self._sources[k] = f.cands
            tip = "\n".join(f"{s}:  {v}" for v, s in f.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._set_status(k, f.status(), tip)
        cands = extra.get("oblig_cands") or []
        self.entries["oblig_num"].configure(values=cands)
        if self.vars["oblig_num"].get() and not extra.get("oblig_verified"):
            self._set_status("oblig_num", "conflict",
                             "ნომრით (ხელშეკრულება / საკუთრების მოწმობა) ვერ დადასტურდა.\n"
                             + "\n".join(f"{s}:  {v}" for v, s in fld["oblig_num"].cands))
            self.chips["oblig_num"].configure(text="⚠ დაადასტურეთ")
        crop = extra.get("date_crop")
        if crop is not None:
            self.crop_side.show(crop)
        self.cond_var.set(bool(extra.get("cond")))
        self.cond_code.set(fld["cond_code"].best() or "")
        self.cond_info.configure(text="✔ პირობა ნაპოვნია" if extra.get("cond")
                                 else "პირობა ვერ მოიძებნა — მე-2 პუნქტი ამოიშლება")
        self._cond_toggle()
        pc = extra.get("poa_cands") or []
        has_poa = bool(extra.get("has_poa"))
        self.rep_var.set(has_poa)
        if pc:
            self.rep_name.set(pc[0][0]); self.rep_pn.set(pc[0][1])
            self.rep_cands.configure(values=[f"{c[0]} ; {c[1]}" for c in pc])
        if has_poa:
            for e in self.rep_entries:
                e.configure(bg=ST["single" if pc else "missing"][0])
            self.rep_info.configure(text=("მინდობილობიდან — შეადარეთ სურათს" if pc
                                          else "მინდობილი პირი ვერ მოიძებნა — შეიყვანეთ ხელით"))
        crop = extra.get("poa_crop")
        if crop is not None:
            try:
                c = crop.copy(); c.thumbnail((900, 120))
                self._rep_img = rounded_crop(self.rep_crop, c)
                self.rep_crop.configure(image=self._rep_img)
            except Exception:
                self._rep_img = None
        self._filling = False
        self._rep_toggle()
        w = extra.get("warnings") or []
        if w:
            self.banner.show("⚠  " + "\n⚠  ".join(w))
        for k, val in manual.items():          # ხელით შეცვლილი ველები ხელახალი დამუშავებისას არ იკარგება
            self._filling = True; self.vars[k].set(val); self._filling = False
            self._set_status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        self.canvas.yview_moveto(0)
        self._reset_history()

    def _edited(self, key):
        if self._filling:
            return
        self._set_status(key, "manual", "შეცვლილია ხელით")

    # ------------------------------------------------------------ persons
    def _rep_toggle(self):
        self.rep_info.pack_forget(); self.rep_crop.pack_forget()
        if self.rep_var.get():
            self.rep_frame.pack(anchor="w", pady=(2, 0), before=self.preview)
            if self.rep_cands.cget("values"):
                self.rep_cands.pack(side="left", padx=6)
            if self.rep_info.cget("text"):
                self.rep_info.pack(anchor="w", pady=(4, 0), before=self.preview)
            if self._rep_img is not None:
                self.rep_crop.pack(anchor="w", pady=(4, 0), before=self.preview)
            default = self.extra.get("owners") or self.extra.get("applicants") or []
        else:
            self.rep_frame.pack_forget()
            default = self.extra.get("applicants") or self.extra.get("owners") or []
        self._set_persons(default)

    def _rep_pick(self, _e):
        n, p = [x.strip() for x in self.rep_cands.get().split(";")]
        self.rep_name.set(n); self.rep_pn.set(p)

    def _set_persons(self, lst):
        self.persons.delete("1.0", "end")
        self.persons.insert("1.0", "\n".join(f"{n} ; {p}" for n, p in lst))
        self._preview()

    def _persons_mod(self, _e):
        self.persons.edit_modified(False)
        self._preview()

    def _get_persons(self):
        out = []
        for line in self.persons.get("1.0", "end").splitlines():
            if not line.strip():
                continue
            parts = re.split(r"[;,\t]", line, maxsplit=1)
            name = parts[0].strip()
            pn = re.sub(r"\D", "", parts[1]) if len(parts) > 1 else ""
            m = re.search(r"(\d{9,11})\s*$", name)
            if not pn and m:
                pn = m.group(1); name = name[:m.start()].strip()
            out.append((name, pn))
        return out

    def _preview(self):
        rep = (self.rep_name.get().strip(), re.sub(r"\D", "", self.rep_pn.get())) if self.rep_var.get() else None
        s = render.persons_phrase(self._get_persons(), rep)
        self.preview.configure(text=("ბრძანებაში ჩაიწერება:  „…ასევე, " + s + " … განცხადებისა…“") if s else
                               "აქ გამოჩნდება, როგორ ჩაიწერება პირები ბრძანებაში (ბრუნვაში).")

    # ------------------------------------------------------------ template
    def edit_template(self, key="order"):
        if not self.settings.get("tpl_help_shown"):
            messagebox.showinfo("შაბლონის რედაქტირება",
                                "შაბლონი Word-ში გაიხსნება.\n\n"
                                "• ჩვეულებრივი ტექსტი შეცვალეთ თავისუფლად.\n"
                                "• {{ ორმაგ ფრჩხილებში }} ჩაწერილი სიტყვები ცვლადებია — ნუ შეცვლით.\n"
                                "  {%p … %} ხაზები (მაგ. მე-2 პუნქტი, წერილში — კონფიგურაციების ჩამონათვალი) ნუ წაშლით.\n"
                                "• შეინახეთ (Ctrl+S) და დახურეთ Word.\n\n"
                                "ამის შემდეგ ყველა ახალი დოკუმენტი შეცვლილი შაბლონით შეიქმნება.\n"
                                "თუ რამე აირია: შაბლონის მენიუ ▾ → „საწყისის აღდგენა“.")
            self.settings["tpl_help_shown"] = True; ud.save_settings(self.settings)
        ud.open_path(ud.user_tpl(key))

    def restore_template(self, key="order"):
        if messagebox.askyesno("საწყისი შაბლონი", f"დავაბრუნო საწყისი შაბლონი ({ud.TEMPLATES[key][1]})?\n\nთქვენი ამჟამინდელი შაბლონის ასლი შეინახება შაბლონის საქაღალდეში."):
            try:
                b = ud.restore_default(key)
                messagebox.showinfo("მზადაა", "საწყისი შაბლონი აღდგენილია.\nძველი ასლი: " + b)
            except OSError:
                messagebox.showerror("შეცდომა", "შაბლონი Word-შია ღია. დახურეთ და სცადეთ თავიდან.")

    def _startup_checks(self):
        # ახალ ვერსიას შაბლონში ახალი ცვლადი თუ დაემატა — შევთავაზოთ განახლება
        if self.settings.get("tpl_checked_v") != VERSION:
            for key in ud.TEMPLATES:
                new = render.template_variables(ud.default_tpl(key)) or set()
                mine = render.template_variables(ud.user_tpl(key))
                if mine is not None and new - mine:
                    miss = ", ".join(sorted(new - mine))
                    if messagebox.askyesno("შაბლონი", f"„{ud.TEMPLATES[key][1]}“ — პროგრამის ახალ ვერსიაში დაემატა ველ(ებ)ი:\n" + miss +
                                           "\n\nგამოვიყენო ახალი შაბლონი? (თქვენი შაბლონის ასლი შეინახება — "
                                           "საჭიროების შემთხვევაში თქვენი ცვლილებები მასში ხელახლა შეიტანეთ.)"):
                        try:
                            ud.restore_default(key)
                        except OSError:
                            messagebox.showerror("შაბლონი", "შაბლონი ვერ განახლდა — სავარაუდოდ Word-შია ღია.\n"
                                                 "დახურეთ Word და გამოიყენეთ „საწყისის აღდგენა“ შაბლონის მენიუდან.")
            self.settings["tpl_checked_v"] = VERSION; ud.save_settings(self.settings)
        exe = ud._pythonw() if ud.IS_WIN else None
        # ხატულა არ არის (მაგ. ადრე შეზღუდულმა PowerShell-მა ვერ შექმნა) → ახლა ვქმნით
        no_lnk = ud.IS_WIN and not os.path.exists(os.path.join(ud.desktop_dir(), ud.SHORTCUT_NAME))
        if ud.IS_WIN and (no_lnk or self.settings.get("shortcut_v") != VERSION or self.settings.get("shortcut_exe") != exe):
            threading.Thread(target=lambda: ud.create_shortcut(force=True), daemon=True).start()
            self.settings["shortcut_v"] = VERSION; self.settings["shortcut_exe"] = exe
            ud.save_settings(self.settings)

    # ------------------------------------------------------------ generate
    def values(self):
        v = {k: self.vars[k].get() for k in self.vars}
        v["persons"] = self._get_persons()
        v["rep"] = (self.rep_name.get().strip(), re.sub(r"\D", "", self.rep_pn.get())) if self.rep_var.get() else None
        v["cond"] = self.cond_var.get()
        v["cond_code"] = self.cond_code.get()
        v["fee"] = self.fee.get()
        return v

    def validate(self, v):
        probs = []
        for key, label in ALL_FIELDS:
            val = v[key].strip()
            if not val:
                probs.append(f"„{label}“ ცარიელია")
            elif key in DATE_KEYS and not parse_date(val):
                probs.append(f"„{label}“ — თარიღი ვერ ამოვიცანი (ფორმატი: 25.05.2026)")
        for name, pn in v["persons"]:
            if pn and len(pn) not in (9, 11):
                probs.append(f"{name}: პირადი ნომერი {len(pn)}-ნიშნაა")
        if not v["persons"]:
            probs.append("განმცხადებელი მითითებული არ არის")
        if (v["oblig_num"].strip() and self.extra and not self.extra.get("oblig_verified")
                and self.chips["oblig_num"].cget("text") != "✎ ხელით"):
            probs.append("სარეგისტრაციო ნომერი ხელშეკრულების/მოწმობის ნომრით ვერ დადასტურდა — გადაამოწმეთ ამონაწერში")
        if self.extra.get("has_poa") and not v["rep"]:
            probs.append("ჩაგდებულია მინდობილობა, მაგრამ „წარმომადგენელი“ მონიშნული არ არის")
        if v["rep"] and (not v["rep"][0] or len(v["rep"][1]) != 11):
            probs.append("წარმომადგენლის სახელი ან პირადი ნომერი (11 ციფრი) არასრულია")
        if v["cond"] and not engine.CAD_RE.fullmatch(render.num(v["cond_code"])):
            probs.append("მე-2 პუნქტის საკადასტრო კოდი არასწორია")
        for k in ("old_code", "new_code"):
            if v[k].strip() and not engine.CAD_RE.fullmatch(render.num(v[k])):
                probs.append(f"საკადასტრო კოდი „{v[k]}“ არასწორი ფორმატისაა")
        if v["oblig_num"].strip() and not re.fullmatch(r"8[89]\d{10}", v["oblig_num"].strip()):
            probs.append("სარეგისტრაციო ნომერი 88-ით ან 89-ით დაწყებული 12 ციფრი უნდა იყოს")
        return probs

    def _out_dir(self):
        """ხელშეკრულების საქაღალდიდან ერთი დონით ზემოთ → „4. სააგენტოს ბრძანება“."""
        contract = next((f["path"] for f in self.files if f["kind"] == "contract"), None)
        if contract:
            cdir = os.path.dirname(ud.original_of(contract))
            parent = os.path.dirname(cdir)
            for base in (parent, cdir):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if re.match(r"^\s*4\s*[.)\-_ ]", e):
                        return os.path.join(base, e)
                for e in subs:
                    if "ბრძანებ" in e:
                        return os.path.join(base, e)
            return parent or cdir
        return self.settings.get("out_dir") or os.path.join(os.path.expanduser("~"), "Documents")

    def generate(self):
        if self._jobs or self._proc_after or any(f["kind"] == "pending" for f in self.files):
            messagebox.showinfo("ბრძანება", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        v = self.values()
        if not v["fee"]:
            self.fee_warn.configure(text="◀ აირჩიეთ საფასური!")
            self.canvas.yview_moveto(0)
            messagebox.showwarning("საფასური", "აირჩიეთ საფასური (უფასო / 100 / 200 / 400 / 800 ₾).")
            return
        probs = self.validate(v)
        if probs and not messagebox.askyesno("გადაამოწმეთ", "ყურადღება:\n\n• " + "\n• ".join(probs) +
                                             "\n\nმაინც შევქმნა ბრძანება?"):
            return
        for k in DATE_KEYS:
            t = parse_date(v[k])
            if t:
                v[k] = date_dmy(t)
        outdir = self._out_dir()
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"ბრძანება - {v['old_code'] or 'ს.კ'}")
        path = filedialog.asksaveasfilename(title="ბრძანების შენახვა", initialdir=outdir, initialfile=safe + ".docx",
                                            defaultextension=".docx", filetypes=[("Word", "*.docx")])
        if not path:
            return
        self.settings["out_dir"] = os.path.dirname(path); ud.save_settings(self.settings)
        try:
            render.render(ud.USER_TEMPLATE, path, v)
        except render.TemplateError as e:
            messagebox.showerror("შაბლონის შეცდომა",
                                 "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია (სავარაუდოდ რედაქტირებისას).\n\n"
                                 f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი შაბლონი.")
            return
        except PermissionError:
            messagebox.showerror("შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            messagebox.showerror("შეცდომა", traceback.format_exc()[-800:])
            return
        self.status.configure(text="✔ შენახულია: " + path)
        ud.open_path(path)


# ======================================================================== წერილი ურბანულ სააგენტოში
SLOT_FIELDS = [
    ("contract_date", "ხელშეკრულების თარიღი", FIELD_W),
    ("contract_num", "ხელშეკრულების ნომერი  (ე-…)", FIELD_W),
    ("address", "მისამართი", FIELD_W),
    ("area", "ფართობი, კვ.მ.", FIELD_W),
    ("old_code", "თავდაპირველი საკადასტრო კოდი", FIELD_W),
]
LETTER_COLOR = "#7A4FD6"
SEND_COLOR = "#C2417A"

# ეტაპები: ერთი წყარო ფილისთვისაც და ეკრანის სათაურისთვისაც (ტექსტი ერთმანეთს არ უნდა დაშორდეს)
#   key: (ხატულა, სათაური, თემატიკა, (ადრესატის ხატულა, ადრესატი) ან None, ფერი)
STAGES = {
    "letter": ("✉", "კორესპონდენცია", "პოზიციის გამოთხოვა კონფიგურაციის მოხსნაზე",
               ("🏛", "სსიპ - ქალაქ თბილისის მუნიციპალიტეტის ტრანსპორტისა და ურბანული განვითარების სააგენტო"),
               LETTER_COLOR),
    "order": ("📄", "ბრძანება", "კონფიგურაციის მოხსნის თაობაზე", None, BLUE),
    "send": ("✉", "კორესპონდენცია", "ბრძანების გაგზავნა", ("👤", "განმცხადებელი"), SEND_COLOR),
    # მხარის ჩანაცვლება (სარგებლობა) — იგივე ხატულები და ფერები, რაც კონფიგურაციის მოხსნის შესაბამის ფილებს
    "swap": ("📄", "ბრძანება", "მხარის ჩანაცვლების თაობაზე", None, BLUE),
    "swap_send": ("✉", "კორესპონდენცია", "ბრძანების გაგზავნა", ("👤", "განმცხადებელი"), SEND_COLOR),
}


class Slot:
    """ერთი კონფიგურაცია = ერთი ხელშეკრულება (+ ძველი/ახალი ამონაწერი, განცხადება)."""

    def __init__(self, view, parent, idx):
        self.view, self.app, self.idx = view, view.app, idx
        A = self.app
        self.files, self.result = [], None
        self.gen, self._after = 0, None
        self.outer, body, hdr = A._card(parent, "", LETTER_COLOR)
        self.title = hdr.winfo_children()[0]
        self.rm = tk.Label(hdr, text="✕ წაშლა", bg=CARD, fg="#B0B8C4", cursor="hand2", font=A.f["small"])
        self.rm.pack(side="right")
        on_click(self.rm, lambda e: view.remove_slot(self))
        self.state = tk.Label(hdr, text="", bg=CARD, fg=MUTED, font=A.f["small"])   # (v36: არ ჩანს)
        row = tk.Frame(body, bg=CARD); row.pack(fill="both", expand=True)
        left = tk.Frame(row, bg=CARD, width=320); left.pack(side="left", fill="y", padx=(0, 16)); left.pack_propagate(False)
        self.drop = tk.Label(left, text=drop_text("ხელშეკრულება, ამონაწერები, თავფურცელი"),
                             bg="#F2ECFD", fg=LETTER_COLOR, font=A.f["base"], cursor="hand2", wraplength=290,
                             highlightthickness=2, highlightbackground="#C9B6F2", pady=16)
        self.drop.pack(fill="x", pady=(6, 6))
        self.drop.bind("<Button-1>", lambda e: self.pick())
        self.flist = tk.Frame(left, bg=CARD); self.flist.pack(fill="both", expand=True)
        self.docs_foot = DocsFooter(left, A, lambda: [f["path"] for f in self.files], LETTER_COLOR)
        self.docs_foot.pack(fill="x", side="bottom")
        if TkinterDnD:
            for w in (self.drop, self.flist, left):
                try:
                    w.drop_target_register(DND_FILES); w.dnd_bind("<<Drop>>", lambda ev: self.add(A.tk.splitlist(ev.data)))
                except Exception:
                    pass
        # გაფრთხილებები აქ აღარ ჩანს — ისინი ეკრანის ზედა ყვითელ ზოლში გადადის (refresh_shared), როგორც
        # ბრძანების და მესამე ეტაპის ეკრანზე (ადრე აქ, ფაილების ქვეშ, პატარა ნარინჯისფერი ტექსტით ჩანდა)
        self.warn_list = []
        right = tk.Frame(row, bg=CARD); right.pack(side="left", fill="both", expand=True)
        self.vars, self.entries, self.chips, self.tips = {}, {}, {}, {}
        for k, label, width in SLOT_FIELDS:
            tk.Label(right, text=label, bg=CARD, fg=MUTED, font=A.f["small"]).pack(anchor="w", pady=(6, 1))
            r = tk.Frame(right, bg=CARD); r.pack(fill="x")
            v = tk.StringVar()
            e = tk.Entry(r, textvariable=v, width=width, font=A.f["entry"], relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
            chip = tk.Label(r, text="", font=A.f["smallb"], padx=7, pady=2, bg=CARD)
            if k == "address":
                A._lex_slot(r, self); chip.pack(side="right")          # ველი | სტატუსი | ლექსიკონის ხატულა
                e.pack(side="left", ipady=4, padx=(0, 8), fill="x", expand=True)
            else:
                e.pack(side="left", ipady=4, padx=(0, 8)); chip.pack(side="left")
            self.tips[k] = Tooltip(chip)
            v.trace_add("write", lambda *a, kk=k: self._edited(kk))
            A.hist[str(v)] = History(v)
            self.vars[k], self.entries[k], self.chips[k] = v, e, chip
            if k == "address":
                v.trace_add("write", lambda *a: A._lex_soon(self))
                e.bind("<FocusOut>", lambda ev: A._lex_check(self), add="+")
            if k == "contract_date":
                self.crop = SideCrop(right, r)             # ხელნაწერი თარიღი — ველის გვერდით
        self._filling = False
        self.renumber(idx)
        self.clear_fields()

    def destroy(self):
        """კონფიგურაციის წაშლა: დაგეგმილი დამუშავება უქმდება, მიმდინარე შედეგი აღარ ჩაიწერება."""
        self.gen += 1
        if self._after:
            try:
                self.app.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        for v in self.vars.values():
            self.app.hist.pop(str(v), None)
        self.outer.destroy()

    def reset(self):
        """„ახალი ქეისი“ (v36): კონფიგურაცია ადგილზე სუფთავდება. ადრე ყველა კონფიგურაცია იშლებოდა და
        ახალი იქმნებოდა — ათობით ვიჯეტი თავიდან შენდებოდა და ეკრანი თითქოს „თავიდან იტვირთებოდა“."""
        self.gen += 1
        if self._after:
            try:
                self.app.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        for rec in self.files:
            rec["row"].destroy()
        self.files, self.result = [], None
        self.clear_fields()

    def renumber(self, idx):
        self.idx = idx
        self.title.configure(text=f"კონფიგურაცია №{idx}")

    def pick(self):
        A = self.app
        init = A.settings.get("last_in") or os.path.expanduser("~")
        paths = filedialog.askopenfilenames(title=f"კონფიგურაცია №{self.idx} — დოკუმენტები", initialdir=init,
                                            filetypes=[("PDF / DjVu", "*.pdf *.PDF *.djvu *.DJVU *.djv"), ("ყველა ფაილი", "*.*")])
        if paths:
            A.settings["last_in"] = os.path.dirname(paths[0]); ud.save_settings(A.settings)
            self.add(paths)

    def add(self, paths):
        have = {path_key(ud.original_of(f["path"])) for f in self.files}
        new = []
        for p in expand_paths(paths):
            if path_key(p) not in have:
                have.add(path_key(p)); new.append(p)
        if not new:
            return
        self.state.configure(text="ფაილების ამოცნობა…")
        self._show_added([(p, "pending") for p in new])
        for p in new:
            def job(put, p=p):
                try:
                    k = engine.classify_path(p)
                except Exception:
                    k = "other"
                put(lambda: self._kind_ready(p, k))
            self.view.run(job, priority=0)

    def _kind_ready(self, p, k):
        if not self.outer.winfo_exists():
            return
        for rec in self.files:
            if rec["path"] == p and rec["kind"] == "pending":
                self._set_kind(rec, k)
        self.schedule()

    def _show_added(self, items):
        A = self.app
        for p, k in items:
            row = tk.Frame(self.flist, bg=CARD); row.pack(fill="x", pady=2)
            rec = {"path": p, "kind": k, "row": row}
            A._reg_row(p, row)
            badge = A._menubtn(row, "", font=A.f["tiny"], width=13, padx=6, pady=3)
            m = PopMenu(badge)
            for kk, nm in engine.KINDS.items():
                m.add_command(label=nm, command=lambda r=rec, kk=kk: self._set_kind(r, kk, reprocess=True),
                              icon="dot", color=KIND_COLOR.get(kk, MUTED))
            badge.configure(menu=m); badge.pack(side="left"); rec["badge"] = badge
            A._pages_btn(row, lambda: self.schedule(300), rec, self)
            name = os.path.basename(p)
            lbl = tk.Label(row, text=" " + (name if len(name) <= 22 else name[:20] + "…"), bg=CARD, fg=TEXT, font=A.f["small"], anchor="w")
            lbl.pack(side="left", fill="x", expand=True); A._name_tip(rec, lbl)
            for w_ in (row, lbl):
                w_.bind("<Double-Button-1>", lambda e, r=rec: open_file(r["path"]))
            x = tk.Label(row, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=A.f["base"])
            x.pack(side="right"); on_click(x, lambda e, r=rec: self._remove(r))
            self.files.append(rec)
            self._set_kind(rec, k)
        self.app.update_idletasks()

    def _set_kind(self, rec, k, reprocess=False):
        rec["kind"] = k
        rec["badge"].configure(text=SHORT_KIND[k] + " ▾", bg=KIND_COLOR[k], activebackground=KIND_COLOR[k])
        if reprocess:
            self.schedule()

    def _remove(self, rec):
        rec["row"].destroy()
        self.files = [f for f in self.files if f is not rec]
        self.schedule()

    def schedule(self, delay=900):
        """რამდენიმე ჩაგდება ზედიზედ → ერთი დამუშავება (ბოლო ჩაგდებიდან ~1 წამში)."""
        if self._after:
            self.app.after_cancel(self._after)
        self.gen += 1
        self._after = None
        if any(f["kind"] == "pending" for f in self.files):
            return
        self.state.configure(text="⏳ დამუშავება იწყება…")
        self._after = self.app.after(delay, self.process)

    def process(self):
        self._after = None
        if not self.outer.winfo_exists():
            return
        if not self.files:
            self.result = None; self.clear_fields(); self.state.configure(text=""); self.view.refresh_shared(); return
        gen = self.gen
        paths = [f["path"] for f in self.files]
        kinds = {f["path"]: f["kind"] for f in self.files}
        self.state.configure(text="⏳ რიგშია…")

        def job(put):
            if gen != self.gen or not self.outer.winfo_exists():
                return
            put(lambda: self.state.configure(text="⏳ მუშავდება…"))
            try:
                fld, extra = engine.process(paths, kinds, log=lambda m: put(lambda m=m: self.state.configure(text="⏳ " + m[:50])))
                put(lambda: self.fill(fld, extra) if gen == self.gen and self.outer.winfo_exists() else None)
            except Exception:
                tb = traceback.format_exc()
                put(lambda: (self.state.configure(text="✖ შეცდომა"), messagebox.showerror("შეცდომა", tb[-800:])))
        self.view.run(job)

    def clear_fields(self):
        self._filling = True
        for k, v in self.vars.items():
            v.set(""); self._status(k, "empty", "")
        self.crop.hide()
        self.warn_list = []
        self._filling = False
        for v in self.vars.values():
            self.app.hist[str(v)].reset()

    def fill(self, fld, extra):
        self.result = (fld, extra)
        manual = {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"}
        manual.update(self.__dict__.pop("_restore_manual", None) or {})   # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        self.clear_fields()
        self._filling = True
        for k in self.vars:
            f = fld[k]
            self.vars[k].set(fix_symbols(f.best() or ""))
            if k == "address":
                self._auto_addr = self.vars[k].get()
            tip = "\n".join(f"{s}:  {v}" for v, s in f.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._status(k, f.status(), tip, len(f.cands))
        crop = extra.get("date_crop")
        if crop is not None:
            self.crop.show(crop)
        self._filling = False
        for k, val in manual.items():
            self._filling = True; self.vars[k].set(val); self._filling = False
            self._status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        for v in self.vars.values():
            self.app.hist[str(v)].reset()
        kinds = {f["kind"] for f in self.files}
        miss = [n for k, n in (("contract", "ხელშეკრულება"), ("extract", "ამონაწერი")) if k not in kinds]
        w = [x for x in extra.get("warnings", []) if "სარეგისტრაციო ნომერი" not in x and "ვალდებულ" not in x]
        if miss:
            w.insert(0, "აკლია: " + ", ".join(miss))
        self.warn_list = w
        self.state.configure(text="✔ დამუშავდა" if not miss else "⚠ არასრულია")
        self.view.refresh_shared()

    def _status(self, k, st, tip, n=0):
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": "✎ ხელით", "empty": ""}[st]
        status_anim(self.entries[k], self.chips[k], st, txt)
        self.tips[k].text = tip

    def _edited(self, k):
        if not self._filling:
            self._status(k, "manual", "შეცვლილია ხელით")

    def values(self):
        return {k: v.get() for k, v in self.vars.items()}

    def contract_path(self):
        return next((f["path"] for f in self.files if f["kind"] == "contract"), None)


class LetterView(tk.Frame):
    def __init__(self, app):
        super().__init__(app, bg=BG)
        self.app = A = app
        self.q = queue.Queue()
        self.slots = []
        self._busy = 0
        f = A.f
        # ---------- header
        head = tk.Frame(self, bg=NAVY); head.pack(fill="x")
        A._btn(head, "⌂  მთავარი", A.show_home, bg="#2C4D78", active="#36598A", padx=12, pady=6).pack(side="left", padx=(14, 0), pady=12)
        A._stage_head(head, "letter")
        self._nc_btn = A._btn(head, "ახალი ქეისი", self.new_case, bg="#2C4D78", active="#36598A", padx=12, pady=6, icon="reset")
        self._nc_btn.pack(side="right", padx=(6, 18), pady=12)
        mb = A._menubtn(head, "წერილის შაბლონები  ▾", padx=12, pady=6, icon="template")
        A.template_menu(mb, ["letter1", "letterN"]); mb.pack(side="right", pady=12)
        # ---------- bottom
        bot = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=BORDER); bot.pack(side="bottom", fill="x")
        self.status = A._status_label(bot, "ჩააგდეთ თითო კონფიგურაციის დოკუმენტები თავის ველში.")
        A._btn(bot, "წერილის შექმნა", self.generate, bg=GREEN, active=GREEN_D, font=f["btn"], padx=26, pady=10).pack(side="right", padx=16, pady=10)
        # ---------- scrollable body
        wrap = tk.Frame(self, bg=BG); wrap.pack(fill="both", expand=True, padx=14, pady=12)
        self.canvas = cv = ScrollArea(wrap, BG)
        cv.pack(fill="both", expand=True)
        self.body = cv.inner
        app.scrollables.append(cv)

        B = self.body
        self.banner = A._banner(wrap, cv)
        # --- shared: fee + deadline + application + new code
        c, b, _ = A._card(B, "საფასური, განცხადება და პასუხის ვადა", NAVY); c.pack(fill="x", pady=(0, 10))
        self.shared_card = c
        self.fee = tk.StringVar(value="")
        fr = tk.Frame(b, bg=CARD); fr.pack(fill="x", pady=(6, 4))
        for letter, label in render.FEES:
            n = workdays.FEE_DAYS[letter]
            A._fee_btn(fr, f"{label}\n{n} სამუშაო დღე", self.fee, letter, self.recalc, 6).pack(
                side="left", padx=(0, 10), expand=True, fill="x")
        # v39: ოთხი თანაბარი სვეტი — თარიღი | ნომერი | ს.კ. | პასუხის ვადა. ველები სვეტის მთელ სიგანეს იკავებს,
        # სტატუსის ნიშანს ფიქსირებული ადგილი აქვს — ამიტომ ველები სიმეტრიულია. ადრე სამი ველი მარცხნივ იყო
        # მიჯრილი (მარჯვნივ სიცარიელე), ვადას კი ცალკე, მთელ სიგანეზე გაწელილი ყუთი ეკავა.
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x", pady=(10, 0))
        for i in range(4):
            grid.columnconfigure(i, weight=1, uniform="shared")
        self.sv, self.sentries, self.schips, self.stips = {}, {}, {}, {}
        for col, (k, label) in enumerate((("cover_date", "განცხადების თარიღი"),
                                          ("qn", "განცხადების ნომერი  (QN… ან …-61)"),
                                          ("new_code", "ამჟამინდელი საკადასტრო კოდი"))):
            cell = tk.Frame(grid, bg=CARD); cell.grid(row=0, column=col, sticky="new", padx=(0, 18))
            tk.Label(cell, text=label, bg=CARD, fg=MUTED, font=f["small"], anchor="w").pack(fill="x")
            r = tk.Frame(cell, bg=CARD); r.pack(fill="x")
            hold = tk.Frame(r, bg=CARD, width=104, height=30); hold.pack(side="right"); hold.pack_propagate(False)
            v = tk.StringVar()
            e = tk.Entry(r, textvariable=v, width=8, font=f["entry"], relief="flat", highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
            e.pack(side="left", ipady=4, padx=(0, 6), fill="x", expand=True)
            chip = tk.Label(hold, text="", font=f["smallb"], padx=6, pady=2, bg=CARD); chip.pack(side="left", pady=(2, 0))
            self.stips[k] = Tooltip(chip)
            v.trace_add("write", lambda *a, kk=k: self._s_edited(kk))
            A.hist[str(v)] = History(v)
            self.sv[k], self.sentries[k], self.schips[k] = v, e, chip
        cell = tk.Frame(grid, bg=CARD); cell.grid(row=0, column=3, sticky="new", padx=(0, 18))
        tk.Label(cell, text="პასუხის ვადა", bg=CARD, fg=NAVY, font=f["smallb"], anchor="w").pack(fill="x")
        dl = tk.Frame(cell, bg=CARD); dl.pack(fill="x")
        hold = tk.Frame(dl, bg=CARD, width=104, height=30); hold.pack(side="right"); hold.pack_propagate(False)
        # v43: მხოლოდ-ხატულიანი, კვადრატული ღილაკი (padx = pady); ხატულა ზუსტად ცენტრშია (RButton._gap)
        hb = A._btn(hold, "", self.holidays_dialog, bg="#EEF3FB", active="#DCE6F6", fg=BLUE, padx=4, pady=4,
                    icon="calendar")
        hb.pack(side="left", pady=(1, 0))          # ველის სიგანე = დანარჩენი სამი ველისა (სიმეტრია)
        Tooltip(hb).text = "უქმე დღეები (ვადის დათვლისას არ ითვლება)"
        self.deadline = tk.StringVar()
        self.dl_entry = tk.Entry(dl, textvariable=self.deadline, width=8, font=f["entry"], relief="flat",
                                 highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
        self.dl_entry.pack(side="left", ipady=4, padx=(0, 8), fill="x", expand=True)
        A.hist[str(self.deadline)] = History(self.deadline)
        self.deadline.trace_add("write", lambda *a: self._dl_edited())
        self.dl_info = tk.Label(cell, text="", bg=CARD, fg=MUTED, font=f["tiny"], justify="left", anchor="w")
        self.dl_info.pack(fill="x", pady=(3, 0))
        cell.bind("<Configure>", lambda e: self.dl_info.configure(wraplength=max(120, e.width - 4)), add="+")
        self._dl_manual = False
        self._sfilling = False
        # --- template mode line
        self.mode = tk.Label(B, text="", bg=BG, fg=LETTER_COLOR, font=f["smallb"], anchor="w")
        self.mode.pack(fill="x", pady=(0, 6))
        self.slot_box = tk.Frame(B, bg=BG); self.slot_box.pack(fill="x")
        addb = A._btn(B, "＋  კონფიგურაციის დამატება", self.add_slot, bg="#EDE6FB", active="#E1D6F8", fg=LETTER_COLOR,
                      font=f["btn"], pady=8)
        addb.pack(fill="x", pady=(0, 20))
        self.add_slot()
        self.after(150, self._poll)

    # ---------------------------------------------------------------- infra
    def run(self, job, priority=1):
        """ფონური სამუშაო; job(put) — put(callable) ასრულებს callable-ს მთავარ ნაკადში."""
        self._busy += 1
        def wrap():
            try:
                job(self.q.put)
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self.q.put(lambda: setattr(self, "_busy", self._busy - 1))
        self.app.worker.submit(wrap, priority)

    def _poll(self):
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ---------------------------------------------------------------- slots
    def add_slot(self):
        s = Slot(self, self.slot_box, len(self.slots) + 1)
        s.outer.pack(fill="x", pady=(0, 10))
        self.slots.append(s)
        self._update_mode()

    def remove_slot(self, s):
        if len(self.slots) == 1:
            for f in list(s.files):
                f["row"].destroy()
            s.files = []
            s.gen += 1                    # მიმდინარე დამუშავების შედეგი გასუფთავებულ ველებს აღარ შეავსებს
            if s._after:
                self.app.after_cancel(s._after); s._after = None
            s.process(); return
        s.destroy()
        self.slots.remove(s)
        for i, x in enumerate(self.slots, 1):
            x.renumber(i)
        self._update_mode(); self.refresh_shared()

    def active_slots(self):
        return [s for s in self.slots if s.files or any(v.get().strip() for v in s.vars.values())]

    def _update_mode(self):
        n = max(1, len(self.active_slots()))
        self.mode.configure(text=("შაბლონი: ერთი კონფიგურაცია" if n == 1 else f"შაბლონი: რამდენიმე კონფიგურაცია ({n})"))
        st = "normal" if len(self.slots) > 1 else "disabled"
        for s in self.slots:
            s.rm.configure(text="✕ წაშლა" if len(self.slots) > 1 else "✕ გასუფთავება")

    def new_case(self):
        snap = {"slots": [{"files": [(f["path"], f["kind"]) for f in s.files],
                           "manual": {k: v.get() for k, v in s.vars.items() if s.chips[k].cget("text") == "✎ ხელით"}} for s in self.slots],
                "fee": self.fee.get(),
                "shared": {k: v.get() for k, v in self.sv.items() if self.schips[k].cget("text") == "✎ ხელით"},
                "deadline": self.deadline.get() if self._dl_manual else None}
        self.app._smooth_clear(self, lambda: (self._new_case(), self.app._offer_undo(self, snap)))

    def _restore_case(self, snap):
        self._new_case()
        for i, ss in enumerate(snap["slots"]):
            if i:
                self.add_slot()
            sl = self.slots[i]
            sl._restore_manual = dict(ss["manual"])
            if ss["files"]:
                sl._show_added(ss["files"])
                sl.schedule(150)
        self.fee.set(snap["fee"])
        for k, val in snap["shared"].items():            # ხელით შეცვლილი საერთო ველები („✎ ხელით“)
            self.sv[k].set(val)
        if snap["deadline"] is not None:
            self.deadline.set(snap["deadline"]); self._dl_manual = True
        self.recalc()

    def _new_case(self):
        for s in list(self.slots[1:]):
            s.destroy()
        self.slots = self.slots[:1]
        if self.slots:
            self.slots[0].reset()
            self.slots[0].renumber(1)
            self._update_mode()
        else:
            self.add_slot()
        self.fee.set(""); self._sfilling = True
        for k, v in self.sv.items():
            v.set(""); self._s_status(k, "empty", "")
        self.deadline.set(""); self._sfilling = False; self._dl_manual = False
        self.dl_info.configure(text=""); self.banner.hide()
        for v in list(self.sv.values()) + [self.deadline]:
            self.app.hist[str(v)].reset()
        self.status.configure(text="ახალი ქეისი — ჩააგდეთ დოკუმენტები.")

    # ---------------------------------------------------------------- shared fields
    def refresh_shared(self):
        """განცხადება და ახალი ს.კ. — ყველა კონფიგურაციის შედეგებიდან."""
        self._update_mode()
        covers, qns, codes, warns = [], [], [], []
        for s in self.slots:
            if not s.result:
                continue
            fld, extra = s.result
            for v, src in fld["cover_date"].cands:
                covers.append((v, f"კონფ. №{s.idx} — {src}"))
            for v, src in fld["qn"].cands:
                qns.append((v, f"კონფ. №{s.idx} — {src}"))
            for v, src in fld["new_code"].cands:
                if src == "ახალი ამონაწერი":
                    codes.append((v, f"კონფ. №{s.idx}"))
        self._sfilling = True
        # განცხადების თარიღი: რამდენიმე განცხადებისას ვადა უადრესიდან აითვლება
        if covers and self.schips["cover_date"].cget("text") != "✎ ხელით":
            earliest = min(covers, key=lambda c: (parse_date(c[0]) or (9999, 1, 1)))
            self.sv["cover_date"].set(earliest[0])
            st = "single" if len({c[0] for c in covers}) == 1 else "ok"
            self._s_status("cover_date", st, "\n".join(f"{s}: {v}" for v, s in covers) +
                           ("\n(ვადა აითვლება უადრესი განცხადებიდან)" if len({c[0] for c in covers}) > 1 else ""))
        if qns and self.schips["qn"].cget("text") != "✎ ხელით":
            self.sv["qn"].set(qns[0][0])
            self._s_status("qn", "single" if len({q[0] for q in qns}) == 1 else "conflict", "\n".join(f"{s}: {v}" for v, s in qns))
        if codes and self.schips["new_code"].cget("text") != "✎ ხელით":
            vals = {c[0] for c in codes}
            self.sv["new_code"].set(fix_symbols(codes[0][0]))
            self._s_status("new_code", "conflict" if len(vals) > 1 else ("ok" if len(codes) > 1 else "single"),
                           "\n".join(f"{s}: {v}" for v, s in codes))
            if len(vals) > 1:
                warns.append("კონფიგურაციების ახალ ამონაწერებში სხვადასხვა საკადასტრო კოდია: " + ", ".join(sorted(vals)))
        self._sfilling = False
        for s in self.slots:
            if s.result:
                oc, nc = s.vars["old_code"].get().strip(), self.sv["new_code"].get().strip()
                if oc and nc and oc == nc:
                    warns.append(f"კონფ. №{s.idx}: ძველი და ახალი საკადასტრო კოდი ერთნაირია — წერილში წერია „გაერთიანების შედეგად მოექცა …“; გადაამოწმეთ.")
        many = len(self.slots) > 1
        slot_w = [(f"კონფ. №{s.idx}: " if many else "") + x for s in self.slots for x in getattr(s, "warn_list", [])]
        warns = slot_w + warns
        if warns:
            self.banner.show("⚠  " + "\n⚠  ".join(warns))
        else:
            self.banner.hide()
        self.recalc()
        done = sum(1 for s in self.slots if s.result)
        self.status.configure(text=f"დამუშავებულია {done} კონფიგურაცია. აირჩიეთ საფასური, გადახედეთ ველებს და დააჭირეთ „წერილის შექმნა“.")

    def _s_status(self, k, st, tip):
        txt = {"ok": "✔ დადასტურდა", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება", "missing": "✖ შეავსეთ",
               "manual": "✎ ხელით", "empty": ""}[st]
        status_anim(self.sentries[k], self.schips[k], st, txt)
        self.stips[k].text = tip

    def _s_edited(self, k):
        if not self._sfilling:
            self._s_status(k, "manual", "შეცვლილია ხელით")
            if k == "cover_date":
                self.recalc()

    # ---------------------------------------------------------------- deadline
    def _dl_edited(self):
        if not getattr(self, "_dl_setting", False):
            self._dl_manual = True
            self.dl_entry.configure(bg=ST["manual"][0])

    def recalc(self):
        t = parse_date(self.sv["cover_date"].get())
        fee = self.fee.get()
        if not t or not fee:
            self.dl_info.configure(text="")
            return
        import datetime as _dt
        extra = self.extra_holidays()
        last, letter_day = workdays.letter_deadline(_dt.date(*t), fee, extra)
        n = workdays.FEE_DAYS[fee]
        self.dl_info.configure(text=f"{georgian.ordinal(n)} სამუშაო დღე: {last:%d.%m.%Y}  →  წერილში: {letter_day:%d.%m.%Y}"
                                    + (f"   (✎ ხელით; ავტომატური: {letter_day:%d.%m.%Y})" if self._dl_manual else ""))
        if not self._dl_manual:
            self._dl_setting = True
            self.deadline.set(f"{letter_day:%d.%m.%Y}")
            self._dl_setting = False
            self.dl_entry.configure(bg=ST["ok"][0])
            self.app.hist[str(self.deadline)].reset()

    def extra_holidays(self):
        import datetime as _dt
        out = []
        for x in self.app.settings.get("extra_holidays", []):
            t = parse_date(x)
            if t:
                out.append(_dt.date(*t))
        return out

    def holidays_dialog(self):
        """v46: უქმე დღეების ფანჯარა — პროგრამის სტილში (HolidaysDialog); იგივე იხსნება მართვის პანელიდანაც."""
        self.app.holidays_dialog()

    # ---------------------------------------------------------------- generate
    def generate(self):
        if self._busy or any(s._after or any(f["kind"] == "pending" for f in s.files) for s in self.slots):
            messagebox.showinfo("წერილი", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        slots = self.active_slots()
        if not slots:
            messagebox.showinfo("წერილი", "ჯერ ჩააგდეთ კონფიგურაციის დოკუმენტები.")
            return
        multi = len(slots) > 1
        probs = []
        for s in slots:
            for k, label, _ in SLOT_FIELDS:
                val = s.vars[k].get().strip()
                if not val:
                    probs.append(f"კონფ. №{s.idx}: „{label}“ ცარიელია")
                elif k == "contract_date" and not parse_date(val):
                    probs.append(f"კონფ. №{s.idx}: ხელშეკრულების თარიღი ვერ ამოვიცანი")
                elif k == "old_code" and not engine.CAD_RE.fullmatch(render.num(val)):
                    probs.append(f"კონფ. №{s.idx}: საკადასტრო კოდი არასწორი ფორმატისაა")
        if not self.sv["new_code"].get().strip():
            probs.append("ამჟამინდელი (გაერთიანებული) საკადასტრო კოდი ცარიელია")
        if not multi:
            if not parse_date(self.sv["cover_date"].get()):
                probs.append("განცხადების თარიღი ცარიელია ან არასწორია")
            if not self.sv["qn"].get().strip():
                probs.append("განცხადების ნომერი ცარიელია")
        if not parse_date(self.deadline.get()):
            if not self.fee.get():
                messagebox.showwarning("საფასური", "აირჩიეთ საფასური — მისით დაითვლება პასუხის ვადა.")
                return
            probs.append("წერილში მისათითებელი თარიღი ცარიელია")
        if probs and not messagebox.askyesno("გადაამოწმეთ", "ყურადღება:\n\n• " + "\n• ".join(probs) + "\n\nმაინც შევქმნა წერილი?"):
            return
        import datetime as _dt
        v = {"slots": [s.values() for s in slots], "new_code": self.sv["new_code"].get(), "cover_date": self.sv["cover_date"].get(),
             "qn": self.sv["qn"].get(), "deadline": self.deadline.get(), "year": _dt.date.today().year}
        outdir = self._out_dir(slots)
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"წერილი ურბანულს - {fix_symbols(v['new_code']).lstrip('№') or 'ს.კ'}")
        path = filedialog.asksaveasfilename(title="წერილის შენახვა", initialdir=outdir, initialfile=safe + ".docx",
                                            defaultextension=".docx", filetypes=[("Word", "*.docx")])
        if not path:
            return
        A = self.app
        A.settings["letter_out_dir"] = os.path.dirname(path); ud.save_settings(A.settings)
        try:
            render.render_letter(ud.user_tpl("letterN" if multi else "letter1"), path, v)
        except render.TemplateError as e:
            messagebox.showerror("შაბლონის შეცდომა", "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია.\n\n"
                                 f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი.")
            return
        except PermissionError:
            messagebox.showerror("შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            messagebox.showerror("შეცდომა", traceback.format_exc()[-800:])
            return
        self.status.configure(text="✔ შენახულია: " + path)
        # v46: შეხსენება — ურბანულის პასუხის ვადის კონტროლი (ზარი მთავარ ეკრანზე)
        try:
            import reminders
            reminders.add_or_update(self._case_name(slots), v["qn"].strip(), v["deadline"].strip(), path,
                                    answer_by=self._answer_by())
            A.reminders_changed()
        except Exception:
            log_error(traceback.format_exc())
        ud.open_path(path)

    def _answer_by(self):
        """განცხადებაზე პასუხის ბოლო დღე (საფასურის N-ე სამუშაო დღე უადრესი განცხადებიდან) — „dd.mm.yyyy“ ან ""."""
        import datetime as _dt
        t, fee = parse_date(self.sv["cover_date"].get()), self.fee.get()
        if not t or not fee:
            return ""
        try:
            last, _letter = workdays.letter_deadline(_dt.date(*t), fee, self.extra_holidays())
            return f"{last:%d.%m.%Y}"
        except Exception:
            return ""

    def _case_name(self, slots):
        """ქეისის სახელი შეხსენებისთვის: ერთ-ერთი მესაკუთრე (თუ არ არის — განმცხადებელი, ბოლოს — მისამართი)."""
        for key in ("owners", "applicants"):
            for s in slots:
                ex = s.result[1] if s.result else {}
                for p in ex.get(key) or []:
                    nm = (p[0] if isinstance(p, (list, tuple)) else str(p)).strip()
                    if nm:
                        return nm
        for s in slots:
            a = s.vars["address"].get().strip()
            if a:
                return a
        return ""

    def _out_dir(self, slots):
        contract = next((s.contract_path() for s in slots if s.contract_path()), None)
        if contract:
            cdir = os.path.dirname(ud.original_of(contract)); parent = os.path.dirname(cdir)
            for base in (parent, cdir):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if "ურბანულ" in e or "წერილ" in e:
                        return os.path.join(base, e)
            return parent or cdir
        return self.app.settings.get("letter_out_dir") or os.path.join(os.path.expanduser("~"), "Documents")


# ====================================================================== მესამე ეტაპი
SEND_FIELDS = {
    "order": ("ხელმოწერილი ბრძანება", SEND_COLOR, [
        ("order_date", "ბრძანების თარიღი", FIELD_W),
        ("order_num", "ბრძანების ნომერი  (ბ61.…)", FIELD_W)]),
    "app": ("განცხადება", LETTER_COLOR, [
        ("cover_date", "განცხადების თარიღი", FIELD_W),
        ("qn", "განცხადების ნომერი  (QN… ან …-61)", FIELD_W)]),
}


class DocflowProgress(tk.Toplevel):
    """docflow-ის მომზადების მიმდინარეობა — პროგრამის შიგნით (Chrome ამ დროს ფონურად მუშაობს).
    დასრულებისას: ხმა, ფანჯრის გამოჩენა/ციმციმი და რამდენიმე წამში Chrome-ის გახსნა."""
    REVEAL_SEC = 2                     # ადრე 5 — ზედმეტი ლოდინი; „არა, მოგვიანებით“ ისევ შეიძლება

    def __init__(self, app, number, steps):
        super().__init__(app, bg=CARD)
        self.app, self.f = app, app.f
        self.title(f"docflow — {number}")
        self.number = number
        self.transient(app)                      # პროგრამის ჩაკეცვისას ესეც იკეცება
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)   # დახურვა = ფონურად გაგრძელება
        self.on_stop = None
        self.on_restart = None
        self._after = None
        f = self.f
        # v46: პროგრამის სტილის ფანჯარა (იხ. chrome); ✕ — ფანჯარა იმალება, მომზადება ფონურად გრძელდება
        self._keep_open = True                   # მიმდინარეობის ფანჯარა გარეთ დაწკაპუნებით არ იხურება
        card = chrome(self, app, f"docflow-ში მზადდება: {number}", "upload", BLUE, self.withdraw)
        self.head, self.title_lbl = self._hdr, self._title_lbl
        body = tk.Frame(card, bg=CARD); body.pack(fill="both", padx=18, pady=(0, 8))
        self.rows = []
        for i, t in enumerate(steps):
            r = tk.Frame(body, bg=CARD); r.pack(fill="x", pady=2)
            ic = tk.Label(r, text="○", bg=CARD, fg=MUTED, font=f["base"], width=2); ic.pack(side="left")
            lb = tk.Label(r, text=t, bg=CARD, fg=MUTED, font=f["base"], anchor="w"); lb.pack(side="left")
            self.rows.append((ic, lb))
        self.bar = RProgress(body, bg=CARD, color=BLUE); self.bar.pack(fill="x", pady=(12, 6))
        self.bar.start(12)
        self.msg = tk.Label(body, text="იწყება…", bg=CARD, fg=MUTED, font=f["small"], anchor="w", justify="left", wraplength=420)
        self.msg.pack(fill="x")
        self.note = tk.Label(body, text="შეგიძლიათ პროგრამა ჩაკეცოთ და სხვა საქმე გააკეთოთ — დასრულებისას შეგატყობინებთ.",
                             bg=CARD, fg=MUTED, font=f["tiny"], anchor="w", justify="left", wraplength=420)
        self.note.pack(fill="x", pady=(6, 0))
        self.btns = tk.Frame(card, bg=CARD); self.btns.pack(fill="x", padx=18, pady=(0, 14))
        self._set_buttons([("⏬  ჩაკეცვა", self._minimize, "#2C4D78"), ("↻  თავიდან", self._restart, "#2C4D78"),
                           ("■  შეჩერება", self._stop, "#9AA9BC")])
        self.cur = -1
        self.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.winfo_rooty() + (app.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.after(10, lambda: round_tree(self))

    def refocus(self):
        """უხილავმა Chrome-მა ფოკუსი წაიღო → ვაბრუნებთ (თორემ აკრეფილი ტექსტი უხილავ ფანჯარაში წავა).
        თუ მომხმარებელმა პროგრამა ჩაკეცა — არ ვაამოწმებთ, სხვა საქმეს არ ვუშლით ხელს."""
        try:
            if not self.winfo_exists() or self.app.state() == "iconic" or self.state() == "withdrawn":
                return
            self.lift(); self.focus_force()
            if ud.IS_WIN:
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(int(self.wm_frame(), 16))
        except Exception:
            pass

    def _set_buttons(self, items):
        for w in self.btns.winfo_children():
            w.destroy()
        icon_of = {"⏬": "download", "↻": "reset", "■": "x", "🌐": "open"}       # v46: ემოჯის ნაცვლად ხატულა
        for text, cmd, bg in items:
            ic = icon_of.get(text[:1])
            if ic:
                text = text[1:].strip()
            self.app._btn(self.btns, text, cmd, bg=bg, active=bg, padx=14, pady=6, icon=ic).pack(side="right", padx=(8, 0))
        round_tree(self.btns)

    def _minimize(self):
        self.app.iconify()

    def _stop(self):
        if self.on_stop:
            self.on_stop()
        self.msg.configure(text="ვაჩერებ…")

    def _restart(self):
        if self.on_restart:
            self.on_restart()

    def step(self, i):
        if not self.winfo_exists():
            return
        for j, (ic, lb) in enumerate(self.rows):
            if j < i:
                ic.configure(text="✔", fg=GREEN); lb.configure(fg=TEXT, font=self.f["base"])
            elif j == i:
                ic.configure(text="⏳", fg=BLUE); lb.configure(fg=NAVY, font=(self.f["base"][0], self.f["base"][1], "bold"))
        self.cur = i

    def message(self, m):
        if not self.winfo_exists():
            return
        if m.startswith("LOGIN:"):               # საჭიროა მომხმარებელი — ყურადღება
            self.msg.configure(text="👉 " + m[6:], fg="#B4232A")
            self._attention(sound=True)
        else:
            self.msg.configure(text=m, fg=MUTED)

    def _attention(self, sound=True):
        """ყურადღების მიპყრობა: პროგრამა ჩაკეცილია → ამოდის, ამ ფანჯარას წინ სწევს, Windows-ზე taskbar ციმციმებს."""
        A = self.app
        try:
            if A.state() == "iconic":
                A.deiconify()
            if self.state() == "withdrawn":
                self.deiconify()
            self.lift(); self.attributes("-topmost", True)
            self.after(2500, lambda: self.winfo_exists() and self.attributes("-topmost", False))
        except Exception:
            pass
        if sound:
            try:
                import winsound
                winsound.MessageBeep(0x40)
            except Exception:
                A.bell()
        if ud.IS_WIN:
            try:
                import ctypes
                from ctypes import wintypes

                class FLASHWINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                                ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
                hwnd = int(A.wm_frame(), 16)
                fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)   # FLASHW_ALL | FLASHW_TIMERNOFG
                ctypes.windll.user32.FlashWindowEx(ctypes.byref(fi))
            except Exception:
                pass

    def _finish(self, color, title):
        self.bar.stop(); self.bar.pack_forget()
        self.title_lbl.configure(text=title, fg=color)
        if self._icon_lbl is not None:
            self._icon_lbl.configure(image=icons.icon(self.app, "check" if color == GREEN else "x_circle", 18, color),
                                     bg=_mix(color, CARD, 0.88))

    def _user_here(self):
        """მომხმარებელი ახლა პროგრამას უყურებს? (პროგრამის ან ამ ფანჯრის ფოკუსი; ჩაკეცილი — არა)."""
        try:
            if self.app.state() == "iconic":
                return False
            if ud.IS_WIN:
                import ctypes
                fg = ctypes.windll.user32.GetForegroundWindow()
                return fg in (int(self.app.wm_frame(), 16), int(self.wm_frame(), 16))
            return self.app.focus_displayof() is not None
        except Exception:
            return True

    def _sound_flash(self):
        try:
            import winsound
            winsound.MessageBeep(0x40)
        except Exception:
            self.app.bell()
        if ud.IS_WIN:
            try:
                import ctypes
                from ctypes import wintypes

                class FLASHWINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                                ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
                fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), int(self.app.wm_frame(), 16), 0x3 | 0xC, 0, 0)
                ctypes.windll.user32.FlashWindowEx(ctypes.byref(fi))
            except Exception:
                pass

    def done(self, report, reveal):
        """დასრულება. მომხმარებელი პროგრამაშია → მოკლე ათვლა და Chrome თავად იხსნება (ათვლის გაუქმება
        შეიძლება). სხვა საქმითაა დაკავებული (პროგრამა ჩაკეცილია/სხვა ფანჯარაშია) → ეკრანის კუთხეში
        შეტყობინება „გახსნა“ ღილაკით: Chrome მხოლოდ მისი სურვილით იხსნება და მუშაობას არ აწყვეტინებს."""
        if not self.winfo_exists():
            return
        self.step(len(self.rows))
        self._finish(GREEN, "✔  docflow მზადაა")
        self.msg.pack_forget()                      # ანგარიშის ტექსტი ფანჯარაში აღარ ჩანს (სტატუსის ზოლშია)
        self._reveal_fn = reveal
        self._count = self.REVEAL_SEC
        self._sound_flash()
        if self._user_here():
            self._set_buttons([("არა, მოგვიანებით", self._cancel_count, "#9AA9BC"), ("🌐  Chrome ახლავე", self._reveal, BLUE)])
            self._tick()
        else:
            self.note.configure(text="Chrome გაიხსნება, როცა „გახსნას“ დააჭერთ.", fg=MUTED)
            self._set_buttons([("დახურვა", self.destroy, "#9AA9BC"), ("🌐  Chrome-ში გახსნა", self._reveal, BLUE)])
            Toast(self.app, "✔  docflow მზადაა", f"{self.number} — შეამოწმეთ და „დაფიქსირება“ თავად დააჭირეთ.",
                  GREEN, "🌐  გახსნა", self._reveal)

    def _cancel_count(self):
        if self._after:
            self.after_cancel(self._after); self._after = None
        self.note.configure(text="Chrome-ს მაშინ გავხსნი, როცა „Chrome ახლავე“-ს დააჭერთ.", fg=MUTED)
        self._set_buttons([("დახურვა", self.destroy, "#9AA9BC"), ("🌐  Chrome ახლავე", self._reveal, BLUE)])

    def _tick(self):
        if not self.winfo_exists():
            return
        if self._count <= 0:
            self._reveal(); return
        self.note.configure(text=f"Chrome გაიხსნება {self._count} წამში…", fg=BLUE)
        self._count -= 1
        self._after = self.after(1000, self._tick)

    def _reveal(self):
        if self._after:
            self.after_cancel(self._after); self._after = None
        if not self.winfo_exists():
            return
        self.note.configure(text="Chrome-ის ფანჯარა გაიხსნა.", fg=MUTED)
        self._set_buttons([("დახურვა", self.destroy, "#9AA9BC"), ("🌐  Chrome ახლავე", self._reveal, BLUE)])
        fn = self._reveal_fn
        if ud.IS_WIN:
            # Windows აქტიურ ფანჯარას სხვა პროგრამას ფოკუსის წართმევის უფლებას არ აძლევს — ჩვენ ვრთავთ,
            # თორემ Chrome „იხსნება“, მაგრამ პროგრამის უკან რჩება
            try:
                import ctypes
                ctypes.windll.user32.AllowSetForegroundWindow(-1)    # ASFW_ANY
            except Exception:
                pass

        def run():
            try:
                fn()
            except Exception as e:                  # e=e: ადრე lambda-ში e უკვე წაშლილი იყო (NameError, errors.log)
                self.app.after(0, lambda e=e: self.winfo_exists() and self.note.configure(text=f"Chrome ვერ გამოვაჩინე: {e}", fg="#B4232A"))
        threading.Thread(target=run, daemon=True).start()

    def _show_me(self):
        try:
            if self.app.state() == "iconic":
                self.app.deiconify()
            if self.state() == "withdrawn":
                self.deiconify()
            self.lift(); self.focus_force()
        except Exception:
            pass

    def failed(self, err, reveal):
        if not self.winfo_exists():
            return
        if self.cur >= 0:
            self.rows[self.cur][0].configure(text="✖", fg="#B4232A")
        self._finish("#B4232A", "✖  docflow — ვერ დასრულდა")
        self.msg.configure(text=err, fg="#B4232A")
        self.note.configure(text="Chrome-ის ფანჯარაში შეგიძლიათ ნახოთ, სად გაჩერდა.", fg=MUTED)
        self._reveal_fn = reveal
        self.note.configure(text="„თავიდან“ — Chrome ითიშება და მომზადება სუფთად იწყება (პროგრამის დახურვა საჭირო არ არის).",
                            fg=MUTED)
        self._set_buttons([("დახურვა", self.destroy, "#9AA9BC"), ("🌐  Chrome-ის ჩვენება", self._reveal, "#2C4D78"),
                           ("↻  თავიდან", self._restart, BLUE)])
        self._sound_flash()
        if self._user_here():
            self._show_me()
        else:
            Toast(self.app, "✖  docflow — ვერ დასრულდა", f"{self.number} — დეტალები პროგრამაშია.",
                  "#B4232A", "ნახვა", self._show_me)


class LexAddDialog(tk.Toplevel):
    """ხელით შესწორებული ბრუნვის ლექსიკონში დამატება (v38). ჩანს, რა ჩაიწერება: სიტყვა (სახელობითი) →
    ნათესაობითი და როგორ გამოჩნდება დოკუმენტში. თუ პროგრამამ საწყისი ფორმა არასწორად ამოიცნო — იქვე სწორდება.
    „დამატება“ ინახავს; ლექსიკონის ფანჯარა (თუ ღიაა) მაშინვე ახლდება."""
    W = 560

    def __init__(self, app, owner, pairs):
        super().__init__(app, bg=BG)
        hidden_toplevel(self)
        self.app, self.owner, self.pairs = app, owner, pairs
        A, f = app, app.f
        self.title("ლექსიკონში დამატება")
        self.transient(app)
        # v46: პროგრამის სტილის ფანჯარა (უჩარჩოო, მომრგვალებული — იხ. chrome); ადრე Windows-ის ჩარჩო ჰქონდა
        card = chrome(self, A, "ლექსიკონში დამატება", "lexicon", BLUE, self.close, subtitle="რა ჩაიწერება ლექსიკონში")
        bot = chrome_footer(self)
        A._btn(bot, "დამატება", self.submit, bg=GREEN, active=GREEN_D, font=f["btn"], padx=22, pady=7,
               icon="plus").pack(side="right")
        light_btn(A, bot, "გაუქმება", self.close, padx=14, pady=7).pack(side="right", padx=(0, 8))
        b = tk.Frame(card, bg=CARD); b.pack(fill="both", expand=True, padx=16, pady=(0, 4))
        tk.Label(b, text="შემდეგში პროგრამა ამ სიტყვას თავად დაწერს ასე. თუ საწყისი ფორმა არასწორადაა ამოცნობილი, "
                         "შეასწორეთ.", bg=CARD, fg=MUTED, font=f["small"], wraplength=self.W - 70, justify="left",
                 anchor="w").pack(fill="x", pady=(6, 4))
        self.rows = []
        for i, (nom, gen) in enumerate(pairs):
            if i:
                tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(8, 2))
            row = tk.Frame(b, bg=CARD); row.pack(fill="x", pady=(4, 0))
            use = tk.BooleanVar(value=True)
            if len(pairs) > 1:
                tk.Checkbutton(row, variable=use, bg=CARD, activebackground=CARD, highlightthickness=0,
                               command=lambda: self._refresh()).pack(side="left", anchor="s", pady=(0, 4))
            wv, gv = tk.StringVar(value=nom), tk.StringVar(value=gen)
            ents = []
            for j, (var, lbl) in enumerate(((wv, "სიტყვა (ვინ? რა?)"), (gv, "ნათესაობითი (ვისი? რისი?)"))):
                if j:
                    tk.Label(row, text="→", bg=CARD, fg=MUTED, font=f["h2"]).pack(side="left", anchor="s", padx=8, pady=(0, 4))
                col = tk.Frame(row, bg=CARD); col.pack(side="left")
                tk.Label(col, text=lbl, bg=CARD, fg=MUTED, font=f["small"]).pack(anchor="w", pady=(0, 1))
                e = tk.Entry(col, textvariable=var, width=20, font=f["entry"], relief="flat", bd=0, highlightthickness=1,
                             highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
                e.pack(ipady=4)
                e.bind("<Return>", lambda ev: self.submit())
                A.hist[str(var)] = History(var)
                ents.append(e)
                var.trace_add("write", lambda *a: self._refresh())
            note = tk.Label(b, text=" ", bg=CARD, fg="#B54708", font=f["small"], anchor="w")
            note.pack(fill="x", pady=(4, 0))
            prev = tk.Label(b, text=" ", bg="#F2F6FD", fg=NAVY, font=f["base"], anchor="w", justify="left",
                            padx=10, pady=6, wraplength=self.W - 70)
            prev.pack(fill="x", pady=(4, 0))
            self.rows.append({"use": use, "w": wv, "g": gv, "ents": ents, "note": note, "prev": prev})
        self._refresh()
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.update_idletasks()
        h = self.winfo_reqheight()
        x = app.winfo_rootx() + (app.winfo_width() - self.W) // 2
        y = app.winfo_rooty() + (app.winfo_height() - h) // 2
        self.geometry(f"{self.W}x{h}+{max(0, x)}+{max(0, y)}")
        show_built(self, 180)
        self.grab_set()
        self.after(60, lambda: self.rows[0]["ents"][1].focus_set() if self.rows else None)

    def _refresh(self):
        import lexicon
        for r in self.rows:
            w, g = r["w"].get().strip(), r["g"].get().strip()
            old = lexicon.lookup(w) if w else None
            r["note"].configure(text=f"ლექსიკონში ახლა წერია „{old}“ — შეიცვლება." if old and old != g else " ")
            on = r["use"].get()
            r["prev"].configure(text=(f"დოკუმენტში:  „{g} ქუჩის №5-ში“  ·  „{g} ქუჩაზე“" if g and on else " "),
                                fg=NAVY if on else MUTED)

    def submit(self):
        import lexicon
        todo = []
        for r in self.rows:
            if not r["use"].get():
                continue
            w, g = r["w"].get().strip(), r["g"].get().strip()
            if not re.fullmatch(r"[ა-ჰ][ა-ჰ\-]*", w) or not re.fullmatch(r"[ა-ჰ][ა-ჰ\-]*", g):
                e = r["ents"][0 if not re.fullmatch(r"[ა-ჰ][ა-ჰ\-]*", w) else 1]
                e.focus_set()
                e.configure(highlightbackground="#D92D20")
                animate(e, {"highlightbackground": BORDER}, 900, 700)
                return
            todo.append((w, g))
        for w, g in todo:
            lexicon.put(w, g)
        done = self.app.__dict__.setdefault("_lex_done", set())
        done.update(self.pairs)                  # იგივე შეთავაზება ამ სესიაში აღარ გამოჩნდება
        done.update(todo)
        if todo:
            self.app._lexicon_changed()
            lw = getattr(self.app, "_lexicon_win", None)
            if lw is not None and lw.winfo_exists():
                lw.rebuild(flash=todo[-1][0])
        self.app._lex_hide(self.owner, ok=bool(todo))
        self.close()

    def close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "_lexadd_win", None) is self:
            self.app._lexadd_win = None
        fade_window(self, 1.0, 0.0, 140, self.destroy)


class LexiconDialog(tk.Toplevel):
    """ბრუნვების ლექსიკონი (v37) — სიტყვა → ნათესაობითი. ლექსიკონის ფორმა წესზე მაღლა დგას (lexicon.py).
    ზედა ბარათში — დამატება/შესწორება (ახალ სიტყვაზე პროგრამა წესით სთავაზობს ფორმას, საჭიროა მხოლოდ
    შესწორება), ქვემოთ — ჩანაწერები ძებნით; თითო სტრიქონზე ✎ (შესწორება) და ნაგვის ყუთი (წაშლა; 10 წამი
    „დაბრუნება“). ცვლილება მაშინვე ინახება. სტილი — პროგრამის ბარათები, ღილაკები და ხატულები."""
    W, H = 820, 720

    def __init__(self, app, word=None, gen=None):
        super().__init__(app, bg=BG)
        hidden_toplevel(self)                    # (იხ. hidden_toplevel — ადრე ფანჯარა წამიერად ქრებოდა და ჩნდებოდა)
        self.app, A, f = app, app, app.f
        self.title("ბრუნვების ლექსიკონი")
        self.transient(app)
        try:
            self.iconbitmap(ud.ICON)
        except Exception:
            pass
        # პროგრამის ცენტრში, მაგრამ ყოველთვის ეკრანის ფარგლებში (ფანჯარა ეკრანის კიდესთან რომ იყოს)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        H = min(self.H, sh - 90)
        x = app.winfo_rootx() + (app.winfo_width() - self.W) // 2
        y = app.winfo_rooty() + (app.winfo_height() - H) // 2
        x = max(0, min(x, sw - self.W))
        y = max(0, min(y, sh - H - 60))
        self.geometry(f"{self.W}x{H}+{x}+{y}")
        # v46: პროგრამის სტილის ფანჯარა (უჩარჩოო, მომრგვალებული, სათაურით გადასაწევი — იხ. chrome)
        card = chrome(self, A, "ბრუნვების ლექსიკონი", "lexicon", BLUE, self.close)
        # ქვედა ზოლი
        bot = chrome_footer(self)
        self.bot = bot
        A._btn(bot, "დახურვა", self.close, font=f["btn"], padx=22, pady=7).pack(side="right")
        light_btn(A, bot, "საწყისის აღდგენა", self.restore_seed, icon="undo").pack(side="right", padx=(0, 8))
        # v39: ლექსიკონის გაზიარება — ექსპორტი ფაილში / იმპორტი (კოლეგის ლექსიკონი ემატება, არ ცვლის მთლიანად)
        light_btn(A, bot, "ექსპორტი…", self.export, icon="upload").pack(side="left", padx=(0, 6))
        light_btn(A, bot, "იმპორტი…", self.import_, icon="download").pack(side="left")

        body = tk.Frame(card, bg=CARD); body.pack(fill="both", expand=True, padx=16, pady=(0, 4))
        # დამატება / შესწორება
        c, b, _ = A._flat(body, "დამატება", BLUE); c.pack(fill="x")
        row = tk.Frame(b, bg=CARD); row.pack(fill="x", pady=(6, 2))
        self.word, self.gen, self.loc = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._gen_auto = True
        self._editing = None
        # v39: სიტყვა შეიძლება რამდენიმესიტყვიანი იყოს („დავით აღმაშენებელი“); ადგილობითი — არასავალდებულო
        for i, (var, lbl) in enumerate(((self.word, "სიტყვა ან სახელი (ვინ? რა?)"), (self.gen, "ნათესაობითი (ვისი?)"),
                                        (self.loc, "ადგილობითი (სად?) — თუ საჭიროა"))):
            col = tk.Frame(row, bg=CARD); col.pack(side="left", padx=(0, 10))
            tk.Label(col, text=lbl, bg=CARD, fg=MUTED, font=f["small"]).pack(anchor="w", pady=(0, 1))
            e = tk.Entry(col, textvariable=var, width=19, font=f["entry"], relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
            e.pack(ipady=4)
            e.bind("<Return>", lambda ev: self.submit())
            A.hist[str(var)] = History(var)
            (self.__setattr__("e_word", e) if i == 0 else self.__setattr__("e_gen", e) if i == 1
             else self.__setattr__("e_loc", e))
        self.btn_add = A._btn(row, "დამატება", self.submit, padx=14, pady=6, icon="plus")
        self.btn_add.pack(side="left", anchor="s", pady=(0, 1))
        self.btn_cancel = A._btn(row, "", self.cancel_edit, bg="#E6EBF2", active="#D5DCE6", fg=TEXT, padx=8, pady=6, icon="x")
        self.preview = tk.Label(b, text=" ", bg=CARD, fg=MUTED, font=f["small"], anchor="w")
        self.preview.pack(fill="x", pady=(6, 0))
        self.word.trace_add("write", lambda *a: self._word_changed())
        self.gen.trace_add("write", lambda *a: self._gen_changed())
        # ჩანაწერები
        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(12, 0))
        c2, b2, hdr2 = A._flat(body, "ჩანაწერები", NAVY); c2.pack(fill="both", expand=True, pady=(8, 0))
        # რაოდენობა — სათაურის გვერდით (ადრე ქვედა ზოლში იყო და ექსპორტი/იმპორტის ღილაკებთან არ ეტეოდა)
        self.count = tk.Label(hdr2, text="", bg=CARD, fg=MUTED, font=f["small"])
        self.count.pack(side="left", padx=(10, 0))
        sf = tk.Frame(hdr2, bg=CARD); sf.pack(side="right")
        tk.Label(sf, image=icons.icon(A, "search", 14, MUTED), bg=CARD).pack(side="left", padx=(0, 4))
        self.q = tk.StringVar()
        qe = tk.Entry(sf, textvariable=self.q, width=18, font=f["base"], relief="flat", bd=0, highlightthickness=1,
                      highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
        qe.pack(side="left", ipady=3)
        self.q.trace_add("write", lambda *a: self._filter())
        self.sa = ScrollArea(b2, CARD); self.sa.pack(fill="both", expand=True, pady=(6, 0))
        A.scrollables.append(self.sa)
        self.rows = {}
        self._undo = None
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.rebuild()
        if word:
            self.edit(word, gen)
        show_built(self, 200)
        self.after(60, self.e_word.focus_set)

    # ---------------------------------------------------------- სია
    def rebuild(self, flash=None):
        import lexicon
        keep = self.sa.off                               # წაშლისას სია ადგილზე რჩება (თავში აღარ ხტება)
        for r in self.rows.values():
            r.destroy()
        self.rows = {}
        F = self.sa.inner
        for w, g, lc in lexicon.items3():
            r = tk.Frame(F, bg=CARD)
            tk.Label(r, text=w, bg=CARD, fg=TEXT, font=self.app.f["entry"], width=22, anchor="w").pack(side="left", padx=(4, 0))
            tk.Label(r, text="→", bg=CARD, fg=MUTED, font=self.app.f["base"]).pack(side="left", padx=8)
            tk.Label(r, text=g, bg=CARD, fg=NAVY, font=self.app.f["entry"], width=22, anchor="w").pack(side="left")
            tk.Label(r, text=lc, bg=CARD, fg=MUTED, font=self.app.f["base"], anchor="w").pack(side="left", padx=(6, 0))
            self.app._btn(r, "", lambda w=w: self.delete(w), bg="#F3F5F9", active="#FBE4E4", fg="#B42318",
                          padx=7, pady=4, icon="trash").pack(side="right", padx=(4, 6), pady=2)
            self.app._btn(r, "", lambda w=w, g=g, lc=lc: self.edit(w, g, lc), bg="#F3F5F9", active="#E4ECFB", fg=BLUE,
                          padx=7, pady=4, icon="edit").pack(side="right", pady=2)
            r._key = w
            self.rows[w] = r
        self._filter(reset=False)
        self.update_idletasks()
        self.sa.scroll_to(keep, smooth=False)
        try:
            import quchebi
            extra = f"  ·  + ქუჩების ცნობარი: {quchebi.count()}"
        except Exception:
            extra = ""
        self.count.configure(text=f"{len(self.rows)} ჩანაწერი" + extra)
        if flash and flash in self.rows:
            r = self.rows[flash]
            self.after(30, lambda: (self.sa.scroll_into_view(r), self._flash(r)) if r.winfo_exists() else None)

    def _flash(self, r):
        """ახალი/შესწორებული სტრიქონი წამიერად ფერდება და რბილად ქრება."""
        for w in [r] + [c for c in r.winfo_children() if isinstance(c, tk.Label)]:
            try:
                w.configure(bg="#DCE8FD")
                animate(w, {"bg": CARD}, 1200, 300)
            except tk.TclError:
                pass

    def _filter(self, reset=True):
        q = self.q.get().strip()
        for r in self.rows.values():
            r.pack_forget()
        for w, r in self.rows.items():                  # ანბანის რიგით
            if not q or q in w or q in r.winfo_children()[2].cget("text") or q in r.winfo_children()[3].cget("text"):
                r.pack(fill="x", pady=1)
        if reset:
            self.sa.yview_moveto(0)

    # ---------------------------------------------------------- დამატება / შესწორება
    def _word_changed(self):
        import lexicon
        import quchebi
        w = self.word.get().strip()
        if self._gen_auto:
            # რამდენიმე სიტყვა — ბრუნდება ბოლო; ჯერ ქუჩების ცნობარი, მერე წესი
            parts = w.split()
            lw = parts[-1] if parts else ""
            gl = (quchebi.genitive(lw) or engine.street_gen_rule(lw)) if lw else ""
            g = lexicon.lookup(w) or (" ".join(parts[:-1] + [gl]) if lw else "")
            self._setting_gen = True
            self.gen.set(g)
            self._setting_gen = False
        exists = bool(w) and lexicon.lookup(w) is not None
        self.btn_add.configure(text="შენახვა" if (exists or self._editing) else "დამატება",
                               icon="check" if (exists or self._editing) else "plus")
        self._preview()

    def _gen_changed(self):
        if not getattr(self, "_setting_gen", False):
            self._gen_auto = not self.gen.get().strip()
        self._preview()

    def _preview(self):
        g = self.gen.get().strip()
        lc = self.loc.get().strip()
        # სტრიქონი ყოველთვის დგას (ცარიელიც) — ტექსტის გაჩენა ქვემოთ სიას აღარ წევს
        t = f"დოკუმენტში:  „{g} ქუჩის №5-ში“  ·  „გიორგი {g} (პ.ნ.: …)“" if g else " "
        if g and lc:
            t += f"  ·  „ქ. თბილისში, {lc}, …“"
        self.preview.configure(text=t)

    def edit(self, w, g=None, lc=None):
        import lexicon
        self._editing = w
        self._gen_auto = False
        self.word.set(w)
        self._setting_gen = True
        self.gen.set(g or lexicon.lookup(w) or "")
        self._setting_gen = False
        self.loc.set(lc if lc is not None else (lexicon.lookup_loc(w) or ""))
        self.btn_add.configure(text="შენახვა", icon="check")
        if not self.btn_cancel.winfo_manager():
            self.btn_cancel.pack(side="left", anchor="s", pady=(0, 1), padx=(6, 0))
        for k, r in self.rows.items():
            r.configure(bg="#EEF4FF" if k == w else CARD)
            for c in r.winfo_children():
                if isinstance(c, tk.Label):
                    c.configure(bg="#EEF4FF" if k == w else CARD)
        self.e_gen.focus_set(); self.e_gen.icursor("end")

    def cancel_edit(self):
        self._editing = None
        self._gen_auto = True
        self.word.set(""); self.gen.set(""); self.loc.set("")
        self.btn_cancel.pack_forget()
        for r in self.rows.values():
            r.configure(bg=CARD)
            for c in r.winfo_children():
                if isinstance(c, tk.Label):
                    c.configure(bg=CARD)
        self._word_changed()
        self.e_word.focus_set()

    def submit(self):
        import lexicon
        w, g, lc = (re.sub(r"\s+", " ", x.get().strip()) for x in (self.word, self.gen, self.loc))
        if not w or not g:
            (self.e_word if not w else self.e_gen).focus_set()
            return
        ok = lambda x: re.fullmatch(r"[ა-ჰ][ა-ჰ\-. ]*", x)
        if not ok(w) or not ok(g) or (lc and not ok(lc)):
            messagebox.showinfo("ლექსიკონი", "ჩაწერეთ ქართული ასოებით.", parent=self)
            return
        if self._editing and self._editing != w:
            lexicon.remove(self._editing)
        lexicon.put(w, g, lc)
        self.cancel_edit()
        self.rebuild(flash=w)
        self.app._lexicon_changed()

    def export(self):
        import lexicon
        p = filedialog.asksaveasfilename(parent=self, title="ლექსიკონის ექსპორტი", defaultextension=".json",
                                         initialfile="ბრუნვების ლექსიკონი.json",
                                         initialdir=os.path.join(os.path.expanduser("~"), "Documents"),
                                         filetypes=[("ლექსიკონი", "*.json")])
        if not p:
            return
        try:
            n = lexicon.export_to(p)
        except OSError as e:
            messagebox.showerror("ექსპორტი", f"ფაილი ვერ შეინახა:\n{e}", parent=self)
            return
        Toast(self.app, "ლექსიკონი შენახულია", f"{n} ჩანაწერი → {os.path.basename(p)}\n"
              "ფაილი კოლეგას გაუგზავნეთ — მან „იმპორტი…“-ით დაამატოს.", GREEN, auto_close=8)

    def import_(self):
        import lexicon
        p = filedialog.askopenfilename(parent=self, title="ლექსიკონის იმპორტი", filetypes=[("ლექსიკონი", "*.json")])
        if not p:
            return
        try:
            rows = lexicon.read_import(p)
        except (OSError, ValueError) as e:
            messagebox.showerror("იმპორტი", f"ფაილი ვერ წავიკითხე — ბრუნვების ლექსიკონი არ არის.\n\n{e}", parent=self)
            return
        cur = {a: b for a, b, _c in lexicon.items3()}
        new = sum(1 for a, _b, _c in rows if a not in cur)
        chg = sum(1 for a, b, _c in rows if a in cur and cur[a] != b)
        if not new and not chg:
            messagebox.showinfo("იმპორტი", "ახალი ან განსხვავებული ჩანაწერი ფაილში არ არის.", parent=self)
            return
        if not messagebox.askyesno("იმპორტი", f"დაემატება: {new}\nშეიცვლება: {chg} (ფაილის ფორმით)\n\nგავაგრძელო?",
                                   parent=self):
            return
        added, changed = lexicon.merge(rows)
        self.rebuild()
        self.app._lexicon_changed()
        Toast(self.app, "ლექსიკონი განახლდა", f"დაემატა {added}, შეიცვალა {changed}.", GREEN, auto_close=6)

    def delete(self, w):
        import lexicon
        g = lexicon.lookup(w)
        lc = lexicon.lookup_loc(w)
        lexicon.remove(w)
        if self._editing == w:
            self.cancel_edit()
        self.rebuild()
        self.app._lexicon_changed()
        self._offer_undo(w, g, lc)

    def _offer_undo(self, w, g, lc=None):
        """წაშლის შემდეგ 10 წამი — „დაბრუნება“ (როგორც „ახალი ქეისის“ შემდეგ)."""
        if self._undo is not None:
            try:
                self._undo.destroy()
            except tk.TclError:
                pass
        left = [10]

        def restore():
            import lexicon
            lexicon.put(w, g, lc or "")
            kill()
            self.rebuild(flash=w)
            self.app._lexicon_changed()

        # v46: ერთიანი სტანდარტი — ხატულა + რგოლი-უკუთვლა (UndoRing)
        btn = UndoRing(self.bot, 10, restore, lambda: kill(), size=34, tip="წაშლილი ჩანაწერის დაბრუნება")
        btn.pack(side="right", padx=(0, 8))
        self._undo = btn

        def kill():
            if self._undo is btn:
                self._undo = None
            try:
                btn.tip.hide()
                btn.destroy()
            except tk.TclError:
                pass

    def restore_seed(self):
        import lexicon
        if not messagebox.askyesno("ლექსიკონი", "ლექსიკონი დაუბრუნდეს საწყის ჩანაწერებს?\n"
                                   "თქვენ მიერ დამატებული და შესწორებული ჩანაწერები წაიშლება.", parent=self):
            return
        lexicon.reset_to_seed()
        self.cancel_edit()
        self.rebuild()
        self.app._lexicon_changed()

    def close(self):
        try:
            self.app.scrollables.remove(self.sa)
        except ValueError:
            pass
        self.app._lexicon_win = None
        fade_window(self, 1.0, 0.0, 150, self.destroy)


# ====================================================================== v46: თანამედროვე ფანჯრები
# ადრე დამატებითი ფანჯრები Windows-ის ჩარჩოთი იხსნებოდა (შაბლონების მენიუ — სისტემური მენიუ, უქმე დღეები —
# ნაცრისფერი სისტემური ფანჯარა, შეტყობინებები — messagebox) და პროგრამის სტილს არ ემთხვეოდა. ახლა ყველა
# ერთნაირია — „ხელმოწერის მოლოდინის“ ფანჯრის (R2Popup) ნიმუშით: უჩარჩოო, მომრგვალებული, თეთრი ბარათი,
# სათაურში ფერადი ხატულა + სათაური + ✕; რბილად ჩნდება (fade + მცირე ცურვა) და რბილად ქრება.
POP_BORDER = "#C9D6EA"
HOVER_BG = "#EEF3FB"
LIGHT_BTN = ("#EEF2F7", "#E1E8F1")       # ღია ღილაკის ფონი / დაჭერისას
_APP = [None]                             # მთავარი ფანჯარა (messagebox-ის ჩანაცვლებისთვის)


def _walk_tree(w):
    yield w
    for ch in w.winfo_children():
        yield from _walk_tree(ch)


def round_tree(top):
    """ახალი ფანჯრის მომრგვალებული ელემენტები — ახლავე. Rounder ახალ ვიჯეტებს ~0.9 წმ-ში პოულობს და ფანჯარა
    მანამდე ოთხკუთხა კუთხეებით ჩანდა."""
    r = _ROUNDER
    if r is None:
        return
    try:
        for w in _walk_tree(top):
            r.touch(w)
    except Exception:
        pass


def _dwm_now():
    if ud.IS_WIN:
        try:
            import ctypes
            ctypes.windll.dwmapi.DwmFlush()
        except Exception:
            pass


def close_on_outside(top, app, close):
    """პროგრამაში ფანჯრის გარეთ დაწკაპუნება = დახურვა. მოდალური ფანჯრის დროს Tk დაწკაპუნებას თავად მას გადასცემს
    (grab), ამიტომ მდებარეობას მაჩვენებლით ვამოწმებთ. ამ ფანჯრიდან გახსნილ სხვა ფანჯარაში (დასტური, ჩამოსაშლელი
    სია) დაწკაპუნება მას არ ხურავს."""
    def on_click(e):
        try:
            if not top.winfo_exists() or not top.winfo_viewable() or getattr(top, "_closing", False):
                return
            if ModernWindow._modal and ModernWindow._modal[-1] is not top:
                return                                   # ზემოთ სხვა მოდალური ფანჯარაა — ის იხურება
            px, py = top.winfo_pointerxy()
            x, y = top.winfo_rootx(), top.winfo_rooty()
            if x <= px < x + top.winfo_width() and y <= py < y + top.winfo_height():
                return
            w = e.widget
            if isinstance(w, str):
                return
            wt = w.winfo_toplevel()
            if wt is not top and wt is not app:
                return                                   # სხვა ჩვენი ფანჯარა (მაგ. ამ ფანჯრიდან გახსნილი)
        except (tk.TclError, KeyError, AttributeError):
            return
        top.after_idle(close)
    fid = app.bind_all("<Button-1>", on_click, add="+")
    top.bind("<Destroy>", lambda e: _unbind(app, "all", "<Button-1>", fid) if e.widget is top else None, add="+")


def chrome(top, app, title, icon=None, color=BLUE, close=None, drag=True, subtitle=None, radius=12, header=True):
    """ფანჯრის „ჩარჩო“ პროგრამის სტილში: უჩარჩოო ფანჯარა, მომრგვალებული თეთრი ბარათი, სათაური.
    აბრუნებს ბარათს (შიგთავსი მასში იდება). სათაური: ხატულა ფერად რბილ კვადრატში, სათაური, ქვესათაური, ✕.
    drag=True — ფანჯარა სათაურით გადაიწევა (ჩარჩო აღარ აქვს, ამიტომ სხვაგვარად ვერ გადაიწევდა)."""
    top.configure(bg=POP_BORDER)
    top.overrideredirect(True)
    # v52: ცენტრში გახსნილი ფანჯარა (შეტყობინება, ლექსიკონი, უქმე დღეები…) პროგრამის სხვა ადგილას დაწკაპუნებით
    # იხურება — ✕-ის მსგავსად. ჩამოსაშლელებს (anchor) ეს ქცევა უკვე ჰქონდათ; docflow-ის მიმდინარეობა — გამონაკლისი
    if close is not None and getattr(top, "anchor", None) is None and not getattr(top, "_keep_open", False):
        close_on_outside(top, app, close)
    holder = top
    if ui.rounded_popup(top, ud.IS_WIN):
        holder = tk.Frame(top, bg=POP_BORDER)
        holder.pack(fill="both", expand=True)
    card = tk.Frame(holder, bg=CARD)
    card.pack(fill="both", expand=True, padx=1, pady=1)
    if holder is not top:
        holder._round_r, holder._rc_inner = radius, card
    top._chrome = card
    top._hdr = top._title_lbl = top._icon_lbl = top._sub_lbl = None
    if not header:
        return card
    f = app.f
    hd = tk.Frame(card, bg=CARD)
    hd.pack(fill="x", padx=16, pady=(14, 8))
    ic = None
    if icon:
        ic = tk.Label(hd, image=icons.icon(app, icon, 18, color), bg=_mix(color, CARD, 0.88), padx=6, pady=6)
        ic._round_r = 8
        ic._no_hover = True
        ic.pack(side="left", padx=(0, 10))
    tl = tk.Label(hd, text=title, bg=CARD, fg=NAVY, font=f["h2"])
    tl.pack(side="left")
    sub = None
    if subtitle:
        sub = tk.Label(hd, text=subtitle, bg=CARD, fg=MUTED, font=f["small"])
        sub.pack(side="left", padx=(10, 0), pady=(3, 0))
    if close:
        x = tk.Label(hd, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=f["base"])
        x.pack(side="right")
        on_click(x, lambda e: close())
        Tooltip(x).text = "დახურვა (Esc)"
    if drag:
        st = {}

        def press(e):
            st["d"] = (e.x_root - top.winfo_x(), e.y_root - top.winfo_y())

        def move(e):
            if "d" in st:
                top.geometry(f"+{e.x_root - st['d'][0]}+{e.y_root - st['d'][1]}")
        for w in (hd, tl, ic, sub):
            if w is not None:
                w.bind("<ButtonPress-1>", press, add="+")
                w.bind("<B1-Motion>", move, add="+")
    top._hdr, top._title_lbl, top._icon_lbl, top._sub_lbl = hd, tl, ic, sub
    return card


def chrome_footer(top):
    """ქვედა ზოლი (ღილაკებისთვის) გამყოფი ხაზით. იქმნება შიგთავსამდე (pack-ის რიგი)."""
    card = top._chrome
    foot = tk.Frame(card, bg=CARD)
    foot.pack(side="bottom", fill="x", padx=16, pady=(10, 14))
    tk.Frame(card, bg=BORDER, height=1).pack(side="bottom", fill="x", padx=16)
    return foot


def light_btn(app, parent, text, cmd, fg=TEXT, icon=None, **kw):
    kw.setdefault("padx", 12)
    kw.setdefault("pady", 6)
    return app._btn(parent, text, cmd, bg=kw.pop("bg", LIGHT_BTN[0]), active=kw.pop("active", LIGHT_BTN[1]),
                    fg=fg, icon=icon, **kw)


def section_label(app, parent, text, bg=CARD):
    """პატარა სექციის სათაური ფანჯრის შიგნით (მართვის პანელი, უქმე დღეები)."""
    lb = tk.Label(parent, text=text, bg=bg, fg=MUTED, font=app.f["smallb"], anchor="w")
    return lb


class ModernWindow(tk.Toplevel):
    """ყველა დამატებითი ფანჯრის საფუძველი (იხ. chrome). ორი სახე:
      • anchor (ღილაკი ან წერტილი) — ჩამოსაშლელი: ღილაკის ქვეშ იშლება, გარეთ დაწკაპუნებით/Esc-ით/ეკრანის
        შეცვლით იხურება (როგორც R2Popup); ერთდროულად მხოლოდ ერთი;
      • anchor=None — ცენტრში, სათაურით გადასაწევი; modal=True — სანამ არ დაიხურება, პროგრამა სხვა მოქმედებას
        არ იღებს (messagebox-ის მსგავსად)."""
    _modal = []
    _drop = None

    def __init__(self, app, title="", icon=None, color=BLUE, width=440, height=None, anchor=None, align="left",
                 modal=False, header=True, subtitle=None, on_close=None, parent=None, radius=12, closable=True,
                 drag=None):
        super().__init__(parent or app)
        self.withdraw()
        try:
            self.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self.app, self.W, self.H = app, width, height
        self.anchor, self.align, self.modal, self.on_close = anchor, align, modal, on_close
        self.result = None
        self._closing = False
        self._shown = False
        self._click_id = self._conf_id = None
        self._screen = getattr(app, "current", None)
        self.card = chrome(self, app, title, icon, color, self.close if closable else None,
                           anchor is None if drag is None else drag, subtitle, radius, header)
        self.body = tk.Frame(self.card, bg=CARD)
        self._pad = (16, 0 if header else 8)
        self.foot = None
        self.bind("<Escape>", lambda e: self.close())

    def footer(self):
        if self.foot is None:
            self.foot = chrome_footer(self)
        return self.foot

    # ------------------------------------------------ მდებარეობა
    def _geom(self):
        self.update_idletasks()
        w = self.W or max(getattr(self, "min_w", 0), self.card.winfo_reqwidth() + 2)
        h = self.H or self.card.winfo_reqheight() + 2
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        h = min(h, sh - 60)
        a = self.anchor
        if a is None:
            p = self.master.winfo_toplevel()
            if self._shown:
                x, y = self.winfo_x(), self.winfo_y()
            else:
                x = p.winfo_rootx() + (p.winfo_width() - w) // 2
                y = p.winfo_rooty() + max(0, (p.winfo_height() - h) // 2 - 20)
        elif isinstance(a, tuple):
            x, y = a
            if x + w > sw - 4:
                x = x - w
            if y + h > sh - 40:
                y = max(4, y - h)
        else:
            ax, ay, aw, ah = a.winfo_rootx(), a.winfo_rooty(), a.winfo_width(), a.winfo_height()
            x = ax + aw - w if self.align == "right" else ax
            try:                                 # პროგრამის ფანჯრის მარჯვენა კიდეს არ უნდა სცდებოდეს
                tp = a.winfo_toplevel()
                if x + w > tp.winfo_rootx() + tp.winfo_width() - 4:
                    x = ax + aw - w
            except tk.TclError:
                pass
            y = ay + ah + 8
            if y + h > sh - 40 and ay - h - 8 > 0:
                y = ay - h - 8
        x = max(4, min(x, sw - w - 4))
        y = max(4, min(y, sh - h - 4))
        return x, y, w, h

    def _swap_in(self, old):
        if old is None:
            self.show()
            return
        # ჯერ ახალი ფანჯარა ჩნდება (ძველის თავზე), შემდეგ ძველი ქრება — შუალედში ცარიელი ადგილი არ ჩანს
        if ModernWindow._drop is old:
            ModernWindow._drop = None
        self.show(instant=True)
        old.close(refocus=False, instant=True)

    def show(self, instant=False):
        """instant=True — ერთი ფანჯრის მეორით შეცვლა (მართვის პანელი ↔ შაბლონები): ცურვისა და გამოჩენის ანიმაციის
        გარეშე, იმავე ადგილას — ერთი ფანჯარა მაშინვე მეორედ „იქცევა“."""
        if not self.body.winfo_manager():
            self.body.pack(fill="both", expand=True, padx=self._pad[0], pady=(self._pad[1], 12 if self.foot is None else 6))
        d = ModernWindow._drop
        if self.anchor is not None and d is not None and d is not self:
            try:
                d.close()
            except Exception:
                pass
        x, y, w, h = self._geom()
        dy = 0 if instant else (-8 if self.anchor is not None else 10)
        self._x, self._yf = x, y
        self.geometry(f"{w}x{h}+{x}+{y + dy}")
        try:
            self.deiconify()
            round_tree(self)
            self.update()
            round_tree(self)
            self.update_idletasks()
            _dwm_now()
        except tk.TclError:
            return self
        self._shown = True
        if instant:
            try:
                self.attributes("-alpha", 1.0)
            except tk.TclError:
                pass
        else:
            self._slide(y + dy, y, time.perf_counter())
            fade_window(self, 0.0, 1.0, 170)
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass
        if self.anchor is not None:
            ModernWindow._drop = self
            self._click_id = self.app.bind_all("<Button-1>", self._outside, add="+")
            self.bind("<FocusOut>", lambda e: self.after(80, self._focus_lost), add="+")
            self._conf_id = self.app.bind("<Configure>", lambda e: self.relayout() if e.widget is self.app else None,
                                          add="+")
            self.after(400, self._watch)
        if self.modal:
            ModernWindow._modal.append(self)
            try:
                self.grab_set()
            except tk.TclError:
                pass
        return self

    def _slide(self, y0, y1, t0):
        if self._closing:
            return
        try:
            t = min(1.0, (time.perf_counter() - t0) * 1000 / 170)
            e = 1 - (1 - t) ** 3
            self.geometry(f"+{self._x}+{int(round(y0 + (y1 - y0) * e))}")
            if t < 1:
                self.after(12, self._slide, y0, y1, t0)
        except tk.TclError:
            pass

    def relayout(self):
        """შიგთავსი შეიცვალა — ზომა (და ჩამოსაშლელის მდებარეობა) ახლდება."""
        if not self._shown or self._closing:
            return
        try:
            x, y, w, h = self._geom()
            if self.anchor is None:
                x, y = self.winfo_x(), self.winfo_y()
            self._x, self._yf = x, y
            self.geometry(f"{w}x{h}+{x}+{y}")
            round_tree(self)
        except tk.TclError:
            pass

    # ------------------------------------------------ დახურვა (ჩამოსაშლელი)
    def _inside_me(self, w):
        while w is not None:
            if w is self or w is self.anchor:
                return True
            w = getattr(w, "master", None)
        return False

    def _outside(self, e):
        if self._closing or ModernWindow._modal:
            return
        try:
            w = e.widget
            if isinstance(w, str) or not self.winfo_exists():
                return
            if self._inside_me(w):
                return
            if isinstance(w.winfo_toplevel(), ModernWindow) and w.winfo_toplevel() is not self:
                return                               # სხვა ჩვენს ფანჯარაში (მაგ. ამ ფანჯრიდან გახსნილ დიალოგში)
        except (tk.TclError, AttributeError, KeyError):
            return
        self.close()

    def _focus_lost(self):
        if self._closing or ModernWindow._modal:
            return
        try:
            if not self.winfo_exists():
                return
            f = self.focus_get()
            if f is not None and (f.winfo_toplevel() is self or isinstance(f.winfo_toplevel(), ModernWindow)):
                return
            a = self.anchor
            if a is not None and not isinstance(a, tuple):
                px, py = self.winfo_pointerxy()
                if a.winfo_rootx() <= px < a.winfo_rootx() + a.winfo_width() and \
                        a.winfo_rooty() <= py < a.winfo_rooty() + a.winfo_height():
                    return
        except (tk.TclError, KeyError, AttributeError):
            pass
        self.close()

    def _watch(self):
        if self._closing:
            return
        try:
            if not self.winfo_exists():
                return
            if getattr(self.app, "current", None) is not self._screen or self.app.state() == "iconic":
                self.close()
                return
        except tk.TclError:
            return
        self.after(400, self._watch)

    def close(self, result=None, refocus=True, instant=False):
        if self._closing:
            return
        self._closing = True
        if result is not None:
            self.result = result
        try:
            had_focus = refocus and self.focus_get() is not None
        except (tk.TclError, KeyError):
            had_focus = False
        try:
            if self._click_id:
                _unbind(self.app, "all", "<Button-1>", self._click_id)
            if self._conf_id:
                _unbind(self.app, str(self.app), "<Configure>", self._conf_id)
        except Exception:
            pass
        if ModernWindow._drop is self:
            ModernWindow._drop = None
        if self in ModernWindow._modal:
            ModernWindow._modal.remove(self)
            try:
                self.grab_release()
            except tk.TclError:
                pass
            if ModernWindow._modal:
                try:
                    ModernWindow._modal[-1].grab_set()
                except tk.TclError:
                    pass
        cb, self.on_close = self.on_close, None
        parent = self.master.winfo_toplevel() if self.master is not None else None

        def kill():
            try:
                self.withdraw()
                self.destroy()
            except Exception:
                pass
            # ფოკუსი მშობელს უბრუნდება მხოლოდ მაშინ, თუ ის პროგრამაში იყო (სხვა პროგრამიდან ფოკუსს არ ვიპარავთ —
            # Windows ამაზე დავალებების ზოლის ხატულას აციმციმებს)
            if had_focus and parent is not None:
                try:
                    parent.focus_force()
                except Exception:
                    pass
        if instant:
            kill()
        else:
            try:
                fade_window(self, float(self.attributes("-alpha")), 0.0, 130, kill)
            except Exception:
                kill()
        if cb:
            try:
                cb()
            except Exception:
                log_error(traceback.format_exc())

    def wait(self):
        try:
            self.wait_window()
        except tk.TclError:
            pass
        return self.result


# ---------------------------------------------------------------- მენიუ (tk.Menu-ის ნაცვლად)
class PopMenu:
    """ჩამოსაშლელი მენიუ პროგრამის სტილში. ინტერფეისი tk.Menu-ს ემთხვევა (add_command, add_separator,
    tk_popup) — ამიტომ არსებული კოდი იგივე დარჩა. ფანჯარა იქმნება მხოლოდ გახსნისას (ფაილის ყოველ სტრიქონს
    თავისი მენიუ აქვს — წინასწარ ფანჯრების შექმნა ზედმეტი იქნებოდა)."""

    def __init__(self, master=None, tearoff=0, font=None, **_kw):
        self.master = master
        self.items = []
        self.win = None

    def add_command(self, label="", command=None, accelerator=None, icon=None, color=None, **_kw):
        self.items.append(("cmd", label, command, accelerator, icon, color))

    def add_separator(self):
        self.items.append(("sep",))

    def add_header(self, text):
        self.items.append(("hdr", text))

    def delete(self, *_a):
        self.items = []

    def grab_release(self):
        pass

    def unpost(self):
        if self.win is not None:
            self.win.close()

    def tk_popup(self, x, y, *_a):
        self._open((int(x), int(y)))

    post = tk_popup

    def popup_under(self, w):
        """RButton(menu=…) — ღილაკის ქვეშ. მეორე დაჭერა ხურავს."""
        if self.win is not None and not self.win._closing:
            try:
                if self.win.winfo_exists():
                    self.win.close()
                    return
            except tk.TclError:
                pass
        self._open(w)

    def _open(self, anchor):
        app = _APP[0]
        if app is None:
            return
        f = app.f
        win = ModernWindow(app, header=False, anchor=anchor, width=None, radius=10, closable=False)
        win._pad = (6, 6)
        self.win = win
        has_icon = any(it[0] == "cmd" and it[4] for it in self.items)
        for it in self.items:
            if it[0] == "sep":
                tk.Frame(win.body, bg=BORDER, height=1).pack(fill="x", padx=10, pady=4)
                continue
            if it[0] == "hdr":
                section_label(app, win.body, it[1]).pack(fill="x", padx=12, pady=(6, 2))
                continue
            _, label, cmd, acc, icon, color = it
            row = tk.Frame(win.body, bg=CARD, cursor="hand2")
            row._round_r = 7
            row.pack(fill="x", pady=1)
            parts = [row]
            if has_icon:
                il = tk.Label(row, image=icons.icon(app, icon, 16, color or NAVY) if icon else "", bg=CARD,
                              width=16, cursor="hand2")
                il.pack(side="left", padx=(10, 0), pady=7)
                parts.append(il)
            tl = tk.Label(row, text=label, bg=CARD, fg=TEXT, font=f["base"], anchor="w", cursor="hand2")
            tl.pack(side="left", fill="x", expand=True, padx=(10, 12), pady=6)
            parts.append(tl)
            if acc:
                al = tk.Label(row, text=acc, bg=CARD, fg=MUTED, font=f["small"], cursor="hand2")
                al.pack(side="right", padx=(16, 12))
                parts.append(al)

            def hover(on, parts=parts):
                for p in parts:
                    try:
                        p.configure(bg=HOVER_BG if on else CARD)
                    except tk.TclError:
                        pass

            def fire(_e=None, cmd=cmd):
                win.close()
                if cmd:
                    app.after(20, cmd)
            for p in parts:
                p._no_hover = True
                p.bind("<Enter>", lambda e, h=hover: h(True), add="+")
                p.bind("<Leave>", lambda e, h=hover, r=row: h(False) if not _pointer_in(r) else None, add="+")
                p.bind("<ButtonRelease-1>", fire, add="+")
        if not self.items:
            tk.Label(win.body, text="—", bg=CARD, fg=MUTED).pack(padx=20, pady=6)
        win.min_w = 210
        win.show()


def pill_label(parent, text, bg, fg, font, minw=0, padx=9):
    """ფერადი „აბი“ — მომრგვალებული ფონი სურათად (Label-ის image + ტექსტი ზემოდან). ადრე ფერადი Label-ის კუთხეებს
    Rounder ცოტა გვიან ადებდა და აბი ჯერ წვეტიანი კუთხეებით ჩანდა."""
    lb = tk.Label(parent, text=text, bg=parent.cget("bg"), fg=fg, font=font, bd=0, highlightthickness=0, padx=0,
                  pady=0, compound="center")
    lb._no_round = lb._no_hover = True
    lb._pill = (minw, padx)
    set_pill(lb, text, bg, fg)
    return lb


def set_pill(lb, text, bg, fg, outside=None):
    minw, padx = getattr(lb, "_pill", (0, 9))
    fo = ui.font_obj(lb, lb.cget("font"))
    w = max(minw, fo.measure(text) + 2 * padx)
    h = fo.metrics("linespace") + 6
    out = outside or lb.master.cget("bg")
    lb._img = ui.rrect(lb, w, h, 8, bg, ui.to_hex(lb, out))
    tk.Label.configure(lb, image=lb._img, text=text, fg=fg, bg=out)


def _elide(w, text, font, px):
    """ტექსტი px სიგანეში — ბოლოში „…“ (სიმბოლოების რაოდენობით ჭრა შრიფტზეა დამოკიდებული და კიდეს სცდებოდა)."""
    fo = ui.font_obj(w, font)
    if fo.measure(text) <= px:
        return text
    while text and fo.measure(text + "…") > px:
        text = text[:-1]
    return text.rstrip() + "…"


def _pointer_in(w):
    try:
        px, py = w.winfo_pointerxy()
        return w.winfo_rootx() <= px < w.winfo_rootx() + w.winfo_width() and \
            w.winfo_rooty() <= py < w.winfo_rooty() + w.winfo_height()
    except (tk.TclError, KeyError):
        return False


# ---------------------------------------------------------------- შეტყობინებები (messagebox-ის ნაცვლად)
class MsgDialog(ModernWindow):
    KINDS = {"info": ("info", BLUE), "warning": ("warn", "#D9822B"), "error": ("x_circle", "#D92D20"),
             "question": ("help", BLUE)}

    def __init__(self, app, kind, title, message, yesno=False, parent=None):
        icon, color = self.KINDS.get(kind, self.KINDS["info"])
        super().__init__(app, title or "გენერაცია", icon, color, width=500, modal=True, parent=parent)
        f = app.f
        foot = self.footer()
        if yesno:
            b = app._btn(foot, "კი", lambda: self.close(True), font=f["btn"], padx=26, pady=7)
            b.pack(side="right")
            light_btn(app, foot, "არა", lambda: self.close(False), padx=20, pady=7).pack(side="right", padx=(0, 8))
            self.result = False
        else:
            b = app._btn(foot, "კარგი", lambda: self.close(True), font=f["btn"], padx=26, pady=7)
            b.pack(side="right")
        msg = str(message or "")
        lbl = tk.Label(self.body, text=msg, bg=CARD, fg=TEXT, font=f["base"], justify="left", anchor="w",
                       wraplength=450)
        lbl.pack(fill="x", pady=(2, 6))
        self.bind("<Return>", lambda e: self.close(True))
        self.bind("<KP_Enter>", lambda e: self.close(True))
        self.show()


_MB_ORIG = {n: getattr(messagebox, n) for n in ("showinfo", "showwarning", "showerror", "askyesno")}


def _mb_patch(name, kind, yesno):
    def fn(title=None, message=None, **kw):
        app = _APP[0]
        try:
            ok = app is not None and app.winfo_exists() and app.state() not in ("withdrawn", "iconic") \
                and app.winfo_viewable()
        except tk.TclError:
            ok = False
        if not ok:
            return _MB_ORIG[name](title, message, **kw)
        try:
            parent = kw.get("parent")
            d = MsgDialog(app, kind, title, message, yesno, parent if parent is not app else None)
        except Exception:
            log_error(traceback.format_exc())
            return _MB_ORIG[name](title, message, **kw)
        r = d.wait()
        return bool(r) if yesno else "ok"
    return fn


messagebox.showinfo = _mb_patch("showinfo", "info", False)
messagebox.showwarning = _mb_patch("showwarning", "warning", False)
messagebox.showerror = _mb_patch("showerror", "error", False)
messagebox.askyesno = _mb_patch("askyesno", "question", True)


# ---------------------------------------------------------------- უქმე დღეები
class HolidaysDialog(ModernWindow):
    NAMES = {(1, 1): "ახალი წელი", (1, 2): "ახალი წელი", (1, 7): "შობა", (1, 19): "ნათლისღება", (3, 3): "დედის დღე",
             (3, 8): "ქალთა დღე", (4, 9): "ეროვნული ერთიანობის დღე", (5, 9): "ფაშიზმზე გამარჯვების დღე",
             (5, 12): "ანდრია პირველწოდებულის დღე", (5, 17): "ოჯახის სიწმინდის დღე", (5, 26): "დამოუკიდებლობის დღე",
             (8, 28): "მარიამობა", (10, 14): "მცხეთობა", (11, 23): "გიორგობა"}

    def __init__(self, app):
        import datetime as _dt
        super().__init__(app, "უქმე და არასამუშაო დღეები", "calendar", BLUE, width=640,
                         subtitle="ვადის დათვლისას არ ითვლება")
        f = app.f
        foot = self.footer()
        app._btn(foot, "შენახვა", self.save, font=f["btn"], padx=24, pady=7, icon="check").pack(side="right")
        light_btn(app, foot, "გაუქმება", self.close, padx=16, pady=7).pack(side="right", padx=(0, 8))
        tk.Label(foot, text="შაბათ-კვირაც არასამუშაოა", bg=CARD, fg=MUTED, font=f["small"]).pack(side="left")
        B = self.body
        today = _dt.date.today()
        y = today.year
        section_label(app, B, "კანონით დადგენილი უქმე დღეები — ავტომატურად ითვლება").pack(fill="x", pady=(2, 6))
        cols = tk.Frame(B, bg=CARD)
        cols.pack(fill="x")
        cols.columnconfigure(0, weight=1, uniform="h")
        cols.columnconfigure(1, weight=1, uniform="h")
        for ci, yy in enumerate((y, y + 1)):
            col = tk.Frame(cols, bg=CARD)
            col.grid(row=0, column=ci, sticky="new", padx=(0, 10) if ci == 0 else (10, 0))
            tk.Label(col, text=str(yy), bg=CARD, fg=NAVY, font=f["h2"], anchor="w").pack(fill="x", pady=(0, 4))
            e = workdays.orthodox_easter(yy)
            ev = {e - _dt.timedelta(days=2): "დიდი პარასკევი", e - _dt.timedelta(days=1): "დიდი შაბათი",
                  e: "აღდგომა", e + _dt.timedelta(days=1): "მიცვალებულთა მოხსენიება"}
            for day in sorted(workdays.holidays(yy)):
                past = day < today
                r = tk.Frame(col, bg=CARD)
                r.pack(fill="x", pady=(0, 1))
                tk.Label(r, text=f"{day:%d.%m}", bg=FEE_BG if not past else "#F3F5F8", fg=NAVY if not past else MUTED,
                         font=f["smallb"], width=6, pady=0).pack(side="left")
                tk.Label(r, text=self.NAMES.get((day.month, day.day)) or ev.get(day, ""), bg=CARD,
                         fg=TEXT if not past else MUTED, font=f["small"], anchor="w").pack(side="left", padx=(8, 0))
        tk.Frame(B, bg=BORDER, height=1).pack(fill="x", pady=(14, 10))
        section_label(app, B, "დამატებითი დასვენების დღეები (მაგ. მთავრობის დადგენილებით)").pack(fill="x")
        tk.Label(B, text="თითო თარიღი ცალკე ხაზზე, მაგალითად: 25.12.2026", bg=CARD, fg=MUTED, font=f["small"],
                 anchor="w").pack(fill="x", pady=(0, 6))
        self.t2 = tk.Text(B, height=4, font=f["entry"], relief="flat", highlightthickness=1, highlightbackground=BORDER,
                          highlightcolor=BLUE, padx=8, pady=6, undo=True, fg=TEXT, bd=0)
        self.t2.pack(fill="x", pady=(0, 4))
        self.t2.insert("1.0", "\n".join(app.settings.get("extra_holidays", [])))
        self.show()
        self.after(80, self.t2.focus_set)

    def save(self):
        A = self.app
        vals = []
        for line in self.t2.get("1.0", "end").splitlines():
            tt = parse_date(line.strip())
            if tt:
                vals.append(date_dmy(tt))
        A.settings["extra_holidays"] = vals
        ud.save_settings(A.settings)
        self.close()
        try:
            A.letter.recalc()
        except Exception:
            pass


# ---------------------------------------------------------------- მართვის პანელი (მთავარი ეკრანი)
class ControlPanel(ModernWindow):
    """ყველაფერი, რაც ფილების შიგნით კეთდება (შაბლონები, ლექსიკონი, უქმე დღეები, ხელმოწერის მოლოდინი) —
    ერთ ადგილას, მთავარი ეკრანიდან."""
    TPL_COLOR = {"order": BLUE, "letter1": "#7A4FD6", "letterN": "#7A4FD6", "send": "#C2417A", "swap": BLUE}
    TPL_ORDER = ("letter1", "letterN", "order", "send", "swap")

    def __init__(self, app, anchor, replace=None):
        super().__init__(app, "მართვის პანელი", "sliders", BLUE, width=560, anchor=anchor, align="right",
                         subtitle="ყველა ფილის პარამეტრები")
        f = app.f
        foot = self.footer()
        tk.Label(foot, text=f"ვერსია {VERSION}  ·  განახლება ავტომატურია", bg=CARD, fg=MUTED,
                 font=f["small"]).pack(side="left")
        light_btn(app, foot, "შაბლონების საქაღალდე", lambda: self._do(lambda: ud.open_path(ud.DATA_DIR)),
                  icon="folder").pack(side="right")
        B = self.body
        # v55: შაბლონები პანელში პირდაპირ აღარ ჩანს (დროთა განმავლობაში ბევრი იქნება) — ერთი ჩამოსაშლელი სტრიქონი,
        # რომელიც ცალკე ფანჯარას („დოკუმენტების შაბლონები“) ხსნის
        section_label(app, B, "შაბლონები").pack(fill="x", pady=(0, 4))
        n_tpl = len(TemplatesWindow.keys())
        r = tk.Frame(B, bg=CARD)
        r.pack(fill="x", pady=(0, 2))
        ic = tk.Label(r, image=icons.icon(app, "template", 16, BLUE), bg=_mix(BLUE, CARD, 0.88), padx=6, pady=6)
        ic._round_r = 8
        ic.pack(side="left")
        tk.Label(r, text="დოკუმენტების შაბლონები", bg=CARD, fg=TEXT, font=f["base"]).pack(side="left", padx=(10, 8))
        tk.Label(r, text=f"{n_tpl}", bg=FEE_BG, fg=NAVY, font=f["smallb"], padx=8).pack(side="left")
        tpl_hold = tk.Frame(r, bg=CARD)
        tpl_hold.pack(side="right", fill="y")
        tb = light_btn(app, tpl_hold, "ჩამოშლა", self._templates, fg=NAVY, icon="chevron", padx=10, pady=6)
        Tooltip(tb).text = "შაბლონების სია — რედაქტირება და აღდგენა"
        grp_w = max(tb.winfo_reqwidth(), 150)
        tpl_hold.configure(width=grp_w, height=tb.winfo_reqheight())
        tpl_hold.pack_propagate(False)
        tb.pack(fill="both", expand=True)
        tk.Frame(B, bg=BORDER, height=1).pack(fill="x", pady=(12, 10))
        section_label(app, B, "ცნობარები").pack(fill="x", pady=(0, 6))
        g = tk.Frame(B, bg=CARD)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1, uniform="c")
        g.columnconfigure(1, weight=1, uniform="c")
        light_btn(app, g, "ბრუნვების ლექსიკონი", lambda: self._do(app.open_lexicon), fg=NAVY, icon="lexicon",
                  font=f["base"], pady=10).grid(row=0, column=0, sticky="we", padx=(0, 5))
        light_btn(app, g, "უქმე დღეები", lambda: self._do(app.holidays_dialog), fg=NAVY, icon="calendar",
                  font=f["base"], pady=10).grid(row=0, column=1, sticky="we", padx=(5, 0))
        tk.Frame(B, bg=BORDER, height=1).pack(fill="x", pady=(12, 10))
        section_label(app, B, "docflow").pack(fill="x", pady=(0, 4))
        r = tk.Frame(B, bg=CARD)
        r.pack(fill="x", pady=(0, 2))
        ic = tk.Label(r, image=icons.icon(app, "clock", 16, "#C2417A"), bg=_mix("#C2417A", CARD, 0.88), padx=6, pady=6)
        ic._round_r = 8
        ic.pack(side="left")
        n = len(app.round2.items()) if hasattr(app, "round2") else 0
        tk.Label(r, text="ხელმოწერის მოლოდინი", bg=CARD, fg=TEXT, font=f["base"]).pack(side="left", padx=(10, 8))
        tk.Label(r, text=f"{n}", bg=FEE_BG if n else "#F3F5F8", fg=NAVY if n else MUTED, font=f["smallb"],
                 padx=8).pack(side="left")
        # v52: „გახსნა“ — ზუსტად შაბლონების ღილაკების სვეტის სიგანით (ადრე უფრო ვიწრო იყო და ასიმეტრიულად იდგა)
        hold = tk.Frame(r, bg=CARD, width=grp_w)
        hold.pack(side="right", fill="y")
        b = light_btn(app, hold, "გახსნა", self._r2, fg=NAVY, icon="chevron", padx=10, pady=6)
        hold.configure(height=b.winfo_reqheight())
        hold.pack_propagate(False)
        b.pack(fill="both", expand=True)
        if not n:
            b.configure(state="disabled")
        self._swap_in(replace)

    def _do(self, fn):
        # v46: ფოკუსი მთავარ ფანჯარას აღარ უბრუნდება — ადრე პანელის დახურვის ბოლოს (≈130 მწმ) ფოკუსი ბრუნდებოდა
        # და ამ დროს უკვე გახსნილი ფანჯარა (ხელმოწერის მოლოდინი) ფოკუსის დაკარგვისას თავისით იხურებოდა
        self.close(refocus=False)
        self.app.after(180, fn)

    def _templates(self):
        """შაბლონების ფანჯარა პანელის ადგილას — მაშინვე (ადრე პანელი ჯერ ქრებოდა, შემდეგ 0.2 წამში ჩნდებოდა ახალი)."""
        TemplatesWindow(self.app, self.anchor, replace=self)

    def _r2(self):
        anchor = self.anchor
        self.close(refocus=False)
        S = self.app.send

        def go():
            S._r2_pop = R2Popup(self.app, anchor, below=True)
        self.app.after(180, go)


class PageEditor(ModernWindow):
    """დოკუმენტის გვერდების რედაქტორი (PDF და DjVu) — iLovePDF-ის მსგავსად: ყველა გვერდი პატარა სურათად.
    დაწკაპუნებით გვერდი მოინიშნება (ლურჯი ჩარჩო, ✓ ნიშანი); ზედა ზოლის მოქმედებები **მხოლოდ მონიშნულ გვერდებს**
    ეხება: „მარცხნივ“/„მარჯვნივ“ — მობრუნება 90°-ით (გვერდულად/თავდაყირა დასკანერებული გვერდის გასასწორებლად),
    „წაშლა“ — გვერდი წასაშლელად აღინიშნება (წითელი, მკრთალი, ✕; ხელახლა დაწკაპუნებით ბრუნდება). „შენახვა“ —
    ყველა ცვლილება ერთად; გადათრევით გვერდების რიგი იცვლება (მონიშნულის გადათრევა ყველა მონიშნულს გადაიტანს).
    მოსანიშნი „საქაღალდეშიც შევინახო“: მონიშნული — ახალი ფაილი ძველის ადგილას, იმავე სახელით; მოუნიშნავი —
    საქაღალდის ფაილი არ იცვლება, შეცვლილი ფაილი ერთჯერადია და პროგრამის დახურვისას იშლება (ud.new_edited_path).
    ყველაფერი ადგილობრივად, ინტერნეტის გარეშე (PDF — PyMuPDF, DjVu — djvuedit.py; მობრუნებისას სურათი არ
    იცვლება — მხოლოდ გვერდის მობრუნების ნიშანი, ამიტომ ხარისხი არ იკარგება). ძველი ფაილის ასლი ინახება
    %APPDATA% → Brdzaneba → backup_pages-ში (არაუმეტეს 30 ფაილი და 30 დღე — ud.prune_backups)."""
    CW, CH = 150, 206              # უჯრა (სურათი + ნომერი)
    TW, TH = 128, 170              # სურათის მაქსიმალური ზომა
    GAP = 14
    SEL = "#E5484D"                # წასაშლელი — წითელი

    def __init__(self, app, path, on_done):
        self._keep_open = True                   # გარეთ დაწკაპუნებით არ იხურება (მონიშვნა არ დაიკარგოს)
        sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
        cols = max(4, min(6, (min(sw - 160, 1040) - 60) // (self.CW + self.GAP)))
        width = cols * (self.CW + self.GAP) + 60
        super().__init__(app, "გვერდების რედაქტირება", "pages", BLUE, width=width, anchor=None, modal=True,
                         subtitle=os.path.basename(path))
        self.path, self.on_done, self.cols = path, on_done, cols
        self.pick = set()                        # მონიშნული გვერდები (მოქმედებისთვის)
        self.sel = set()                         # წასაშლელი გვერდები
        self.cells, self.thumbs = [], {}
        self.rot = {}                            # გვერდი → მობრუნება (გრადუსი, საათის ისრით; 90/180/270)
        self.src = {}                            # გვერდი → PIL სურათი (მობრუნებული მინიატიურისთვის)
        self.order = []                          # გვერდების რიგი (საწყისი ნომრები)
        self._drag = None                        # დაჭერა/გადათრევა
        self.to_folder = False                   # საქაღალდის ფაილიც შეიცვალოს?
        self.n = 0
        self._busy = False
        self._q = queue.Queue()
        self._stop = False
        f = app.f
        # ზედა ზოლი: მონიშვნა + მოქმედებები მონიშნულ გვერდებზე
        bar = tk.Frame(self.body, bg=CARD)
        bar.pack(fill="x", pady=(2, 8))
        self.all_btn = light_btn(app, bar, "ყველას მონიშვნა", self._pick_all, fg=NAVY, padx=12, pady=6)
        self.all_btn.pack(side="left")
        self.act = []
        for txt, ic, cmd, tip in (("მარცხნივ", "rot_ccw", lambda: self._rotate_picked(270),
                                   "მონიშნული გვერდების მობრუნება მარცხნივ (90°)"),
                                  ("მარჯვნივ", "rot_cw", lambda: self._rotate_picked(90),
                                   "მონიშნული გვერდების მობრუნება მარჯვნივ (90°)")):
            b = light_btn(app, bar, txt, cmd, fg=NAVY, icon=ic, padx=12, pady=6)
            b.pack(side="left", padx=(8, 0))
            Tooltip(b).text = tip
            self.act.append(b)
        b = light_btn(app, bar, "წაშლა", self._delete_picked, fg="#B42318", icon="trash", padx=12, pady=6)
        b.pack(side="left", padx=(8, 0))
        Tooltip(b).text = "მონიშნული გვერდების წაშლა (შენახვამდე — ხელახლა დაწკაპუნებით ბრუნდება)"
        self.act.append(b)
        self.info = tk.Label(bar, text="იკითხება…", bg=CARD, fg=MUTED, font=f["small"], anchor="e")
        self.info.pack(side="right")
        foot = self.footer()
        self.save_btn = app._btn(foot, "შენახვა", self._save, bg=BLUE, active=BLUE_D, icon="check",
                                 padx=14, pady=7, font=f["base"])
        self.save_btn.pack(side="right")
        light_btn(app, foot, "გაუქმება", self.close, fg=NAVY, padx=14, pady=7).pack(side="right", padx=(0, 8))
        self.clear_btn = light_btn(app, foot, "ცვლილებების მოხსნა", self._clear, fg=NAVY, padx=12, pady=7)
        self.clear_btn.pack(side="right", padx=(0, 8))
        self.changes = tk.Label(foot, text="", bg=CARD, fg=TEXT, font=f["small"], anchor="w")
        self.changes.pack(side="left")
        opt = tk.Frame(self.body, bg=CARD)
        opt.pack(side="bottom", fill="x", pady=(6, 2))
        self.folder_chk = RCheck(opt, False, self._set_folder)
        self.folder_chk.pack(side="left")
        lb = tk.Label(opt, text="  ცვლილებები საქაღალდეშიც შევინახო (ძველი ფაილის ნაცვლად)", bg=CARD, fg=TEXT,
                      font=f["small"], cursor="hand2")
        lb.pack(side="left")
        on_click(lb, lambda e: self._flip_folder())
        self.sa = ScrollArea(self.body, CARD)
        self.sa.pack(fill="both", expand=True)
        app.scrollables.append(self.sa)
        self.grid_fr = tk.Frame(self.sa.inner, bg=CARD)
        self.grid_fr.pack(anchor="n", pady=(4, 8))
        try:
            self.n = self._count()
        except Exception as e:
            self.n = 0
            self.info.configure(text="ფაილი ვერ გაიხსნა: " + str(e)[:80], fg="#B42318")
        # სიმაღლე — გვერდების რაოდენობის მიხედვით (ცოტა გვერდზე ცარიელი არე აღარ რჩება), მაქსიმუმ ეკრანის სიმაღლემდე
        rows = max(1, -(-self.n // cols))
        self.H = min(sh - 120, 800, rows * (self.CH + self.GAP) + 272)
        self.order = list(range(self.n))
        for i in range(self.n):
            self._cell(i)
        self._set_info()
        self.bind("<Control-a>", lambda e: (self._pick_all(), "break")[1])
        self.show()
        if self.n:
            threading.Thread(target=self._render_all, daemon=True).start()
            self.after(40, self._poll)

    # ------------------------------------------------ ფაილი
    def _is_djvu(self):
        return self.path.lower().endswith((".djvu", ".djv"))

    def _count(self):
        with open(self.path, "rb") as fh:
            self._data = fh.read()                # ფაილი მეხსიერებაში — დისკზე „გახსნილი“ არ რჩება
        if self._is_djvu():
            import djvu_rs
            return djvu_rs.Document.from_bytes(self._data).page_count()
        import pymupdf as fitz
        d = fitz.open(stream=self._data, filetype="pdf")
        if d.needs_pass:
            raise ValueError("PDF პაროლით არის დაცული")
        n = d.page_count
        d.close()
        return n

    def _render_all(self):
        """ფონური ნაკადი: გვერდების პატარა სურათები (PIL) → რიგი; Tk-ის სურათს მთავარი ნაკადი ქმნის.
        სურათი TH×TH კვადრატში ეტევა (და არა TW×TH-ში) — მობრუნებისას გვერდულ გვერდსაც სრული ზომა რჩება."""
        from PIL import Image
        box = max(self.TW, self.TH)
        try:
            if self._is_djvu():
                import djvu_rs
                doc = djvu_rs.Document.from_bytes(self._data)

                def get(i):
                    pg = doc.page(i)
                    dpi = max(4, int(pg.dpi * box / max(1, pg.width, pg.height) * 1.5))
                    return pg.render(dpi=dpi).to_pil()
            else:
                import pymupdf as fitz
                doc = fitz.open(stream=self._data, filetype="pdf")

                def get(i):
                    pg = doc[i]
                    r = pg.rect
                    z = box / max(1, r.width, r.height) * 1.5
                    pix = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
                    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            for i in range(self.n):
                if self._stop:
                    return
                try:
                    im = get(i).convert("RGB")
                    im.thumbnail((box, box), Image.LANCZOS)
                    self._q.put((i, im))
                except Exception:
                    self._q.put((i, None))
        except Exception:
            log_error(traceback.format_exc())

    def _poll(self):
        if self._closing:
            return
        try:
            for _ in range(12):
                i, im = self._q.get_nowait()
                if im is not None:
                    self.src[i] = im
                self._paint(i)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.after(40, self._poll)

    def _thumb(self, i):
        """(სურათი, მკრთალი სურათი) — გვერდის ამჟამინდელი მობრუნებით; ქეში (გვერდი, კუთხე)."""
        deg = self.rot.get(i, 0)
        th = self.thumbs.get((i, deg))
        if th is None and i in self.src:
            from PIL import Image
            im = self.src[i].rotate(-deg, expand=True) if deg else self.src[i].copy()
            im.thumbnail((self.TW, self.TH), Image.LANCZOS)
            faded = Image.blend(im, Image.new("RGB", im.size, (255, 255, 255)), 0.55)
            th = self.thumbs[(i, deg)] = (self._photo(im), self._photo(faded))
        return th

    def _photo(self, pic):
        buf = io.BytesIO(); pic.save(buf, "PNG")
        return tk.PhotoImage(master=self, data=base64.b64encode(buf.getvalue()).decode())

    # ------------------------------------------------ უჯრები
    def _cell(self, i):
        cv = tk.Canvas(self.grid_fr, width=self.CW, height=self.CH, bg=CARD, highlightthickness=0, bd=0, cursor="hand2")
        cv._no_round = True
        cv.grid(row=i // self.cols, column=i % self.cols, padx=self.GAP // 2, pady=self.GAP // 2)
        cv._bg = cv.create_image(0, 0, anchor="nw")
        cv._pg = cv.create_image(self.CW // 2, 8 + self.TH // 2 + 4, anchor="center")
        cv._ph = cv.create_text(self.CW // 2, 8 + self.TH // 2 + 4, text="…", fill="#A3ADBA", font=self.app.f["small"])
        cv._bd = cv.create_image(self.CW - 16, 16, anchor="center")
        cv._num = cv.create_text(self.CW // 2, self.CH - 12, text=str(i + 1), fill=MUTED, font=self.app.f["smallb"])
        cv._hover = False
        # დაწკაპუნება — მონიშვნა, გადათრევა — რიგის შეცვლა (ამიტომ on_click აქ არ გამოდგება)
        cv.bind("<ButtonPress-1>", lambda e, i=i: self._press(i, e))
        cv.bind("<B1-Motion>", self._motion)
        cv.bind("<ButtonRelease-1>", self._release)
        cv.bind("<Enter>", lambda e, i=i: self._hov(i, True))
        cv.bind("<Leave>", lambda e, i=i: self._hov(i, False))
        self.cells.append(cv)
        self._paint(i)

    def _hov(self, i, on):
        if ui.scrolling():
            on = False
        self.cells[i]._hover = on
        self._paint(i)

    def _paint(self, i):
        cv = self.cells[i]
        dead = i in self.sel
        pk = i in self.pick and not dead
        hv = cv._hover
        deg = 0 if dead else self.rot.get(i, 0)
        drag = self._drag
        if drag and drag["on"] and i in drag["group"]:
            border, fill, bw = BLUE, "#D6E4FB", 3
        elif dead:
            border, fill, bw = self.SEL, "#FDECEC", 3
        elif pk:
            border, fill, bw = BLUE, "#E8F0FD", 3
        else:
            border, fill, bw = (BLUE if hv else BORDER), ("#F2F6FD" if hv else "#F7F9FC"), (2 if hv else 1)
        ui.show_img(cv, cv._bg, ui.rrect(cv, self.CW, self.CH - 26, 12, fill, CARD, border, bw))
        th = self._thumb(i)
        if th:
            ui.show_img(cv, cv._pg, th[1] if dead else th[0])
            cv.itemconfigure(cv._ph, text="")
        ui.show_img(cv, cv._bd, self._badge("x", self.SEL) if dead else (self._badge("check", BLUE) if pk else None))
        pos = self.order.index(i)
        txt = str(pos + 1)
        if pos != i:
            txt += f" (იყო {i + 1})"
        if dead:
            txt += " · წაიშლება"
        elif deg:
            txt += " · " + {90: "90° მარჯვნივ", 180: "180°", 270: "90° მარცხნივ"}[deg]
        cv.itemconfigure(cv._num, text=txt, fill=self.SEL if dead else (BLUE if deg or pk or pos != i else MUTED))

    def _badge(self, name, color):
        """მრგვალი ნიშანი ზედა მარჯვენა კუთხეში: ✓ — მონიშნული (ლურჯი), ✕ — წასაშლელი (წითელი)."""
        key = "_badge_" + name
        im = getattr(PageEditor, key, None)
        if im is None:
            def render():
                from PIL import Image, ImageDraw
                S, n = 4, 24
                pic = Image.new("RGBA", (n * S, n * S), (0, 0, 0, 0))
                d = ImageDraw.Draw(pic)
                d.ellipse([0, 0, n * S - 1, n * S - 1], fill=theme.bg(color))
                pic = pic.resize((n, n), Image.LANCZOS)
                ic = icons._render(name, 14, "#FFFFFF", 2.6)
                pic.alpha_composite(ic, (5, 5))
                return pic
            im = theme.photo(self.app, render)
            setattr(PageEditor, key, im)
        return im

    # ------------------------------------------------ გადათრევა (რიგის შეცვლა)
    DRAG_MIN = 8                   # ამაზე ნაკლები გადაადგილება — ჩვეულებრივი დაწკაპუნებაა

    def _press(self, i, e):
        if not self._busy:
            self._drag = {"i": i, "x": e.x_root, "y": e.y_root, "on": False, "group": [], "px": e.x_root,
                          "py": e.y_root}

    def _motion(self, e):
        d = self._drag
        if not d:
            return
        d["px"], d["py"] = e.x_root, e.y_root
        if not d["on"]:
            if abs(e.x_root - d["x"]) + abs(e.y_root - d["y"]) < self.DRAG_MIN:
                return
            d["on"] = True
            i = d["i"]
            d["group"] = [p for p in self.order if p in self.pick] if i in self.pick else [i]
            for p in d["group"]:
                self.cells[p].configure(cursor="fleur")
                self._paint(p)
            self._edge_scroll()
        self._drag_to(d["px"], d["py"])

    def _slot_at(self, x, y):
        """ეკრანის წერტილი → ბადის ადგილი (0 … n-1)."""
        cw, ch = self.CW + self.GAP, self.CH + self.GAP
        col = min(self.cols - 1, max(0, (x - self.grid_fr.winfo_rootx()) // cw))
        row = max(0, (y - self.grid_fr.winfo_rooty()) // ch)
        return min(self.n - 1, row * self.cols + col)

    def _drag_to(self, x, y):
        d = self._drag
        target = self.order[self._slot_at(x, y)]
        group = d["group"]
        if target in group:
            return
        # წინ გადათრევისას სამიზნის შემდეგ დგება, უკან — სამიზნის წინ
        forward = self.order.index(target) > self.order.index(d["i"])
        rest = [p for p in self.order if p not in group]
        k = rest.index(target) + (1 if forward else 0)
        self._set_order(rest[:k] + group + rest[k:])

    def _set_order(self, order):
        if order == self.order:
            return
        self.order = order
        for pos, p in enumerate(order):
            self.cells[p].grid(row=pos // self.cols, column=pos % self.cols)
        for p in order:
            self._paint(p)
        self._set_info()

    def _edge_scroll(self):
        """გადათრევისას ზედა/ქვედა კიდესთან სია თავად გადაიხვევა — შორს გადასატანად."""
        d = self._drag
        if not d or not d["on"] or self._closing:
            return
        try:
            top, h = self.sa.winfo_rooty(), self.sa.winfo_height()
            step = -18 if d["py"] < top + 40 else (18 if d["py"] > top + h - 40 else 0)
            if step:
                self.sa.scroll_by(step, smooth=False)
                self._drag_to(d["px"], d["py"])
            self.after(40, self._edge_scroll)
        except tk.TclError:
            pass

    def _release(self, e):
        d, self._drag = self._drag, None
        if not d or self._busy:
            return
        if d["on"]:
            for p in d["group"]:
                self.cells[p].configure(cursor="hand2")
                self._paint(p)
        elif 0 <= e.x < self.CW and 0 <= e.y < self.CH:
            self._toggle(d["i"])

    def _reordered(self):
        """დარჩენილი გვერდების რიგი შეიცვალა?"""
        left = [p for p in self.order if p not in self.sel]
        return left != sorted(left)

    def _flip_folder(self):
        if not self._busy:
            self.folder_chk.value = not self.folder_chk.value
            self.folder_chk.draw()
            self._set_folder(self.folder_chk.value)

    def _set_folder(self, value):
        self.to_folder = bool(value)
        self._set_info()

    def _pending_copy(self):
        """პროგრამაში უკვე შეცვლილი ასლი + მონიშნული „საქაღალდეშიც“ — ახალი ცვლილების გარეშეც შეინახება."""
        return self.to_folder and ud.original_of(self.path) != self.path

    # ------------------------------------------------ მონიშვნა და მოქმედებები
    def _toggle(self, i):
        if self._busy:
            return
        if i in self.sel:                        # წასაშლელი — დაწკაპუნებით ბრუნდება
            self.sel.discard(i)
        elif i in self.pick:
            self.pick.discard(i)
        else:
            self.pick.add(i)
        self._paint(i)
        self._set_info()

    def _pick_all(self):
        if self._busy or not self.n:
            return
        live = [i for i in range(self.n) if i not in self.sel]
        old = set(self.pick)
        self.pick = set() if live and all(i in self.pick for i in live) else set(live)
        for i in old ^ self.pick:
            self._paint(i)
        self._set_info()

    def _rotate_picked(self, deg):
        """მობრუნება — მხოლოდ მონიშნულ გვერდებზე (მონიშვნა რჩება: შეიძლება კიდევ მობრუნდეს)."""
        if self._busy:
            return
        for i in sorted(self.pick):
            if i in self.sel:
                continue
            d = (self.rot.get(i, 0) + deg) % 360
            if d:
                self.rot[i] = d
            else:
                self.rot.pop(i, None)
            self._paint(i)
        self._set_info()

    def _delete_picked(self):
        if self._busy or not self.pick:
            return
        if len(self.sel | self.pick) >= self.n:
            self.info.configure(text="ყველა გვერდს ვერ წაშლით — ერთი მაინც უნდა დარჩეს", fg="#B42318")
            return
        moved, self.pick = self.pick, set()
        self.sel |= moved
        for i in moved:
            self._paint(i)
        self._set_info()

    def _clear(self):
        old = self.sel | set(self.rot) | self.pick
        self.sel, self.rot, self.pick = set(), {}, set()
        self._set_order(sorted(self.order))
        for i in old:
            self._paint(i)
        self._set_info()

    def _rotations(self):
        """შესანახი მობრუნებები — წასაშლელი გვერდების გარეშე."""
        return {i: d for i, d in self.rot.items() if i not in self.sel}

    def _set_info(self):
        if not self.n:
            return
        k, r, m = len(self.sel), len(self._rotations()), len(self.pick)
        if m:
            self.info.configure(text=f"მონიშნულია {m} გვერდი {self.n}-დან", fg=BLUE)
        else:
            self.info.configure(text=f"{self.n} გვერდი · დაწკაპუნება — მონიშვნა, გადათრევა — რიგი", fg=MUTED)
        parts = []
        if k:
            parts.append(f"წაიშლება {k}")
        if r:
            parts.append(f"მობრუნდება {r}")
        moved = self._reordered()
        if moved:
            parts.append("რიგი შეცვლილია")
        self.changes.configure(text=("ცვლილებები: " + " · ".join(parts)) if parts else "", fg=TEXT)
        busy = self._busy
        for b in self.act:
            b.configure(state="normal" if m and not busy else "disabled")
        live = [i for i in range(self.n) if i not in self.sel]
        self.all_btn.configure(text="მონიშვნის მოხსნა" if live and all(i in self.pick for i in live)
                               else "ყველას მონიშვნა", state="disabled" if busy else "normal")
        self.save_btn.configure(state="normal" if (k or r or moved or self._pending_copy()) and k < self.n and not busy else "disabled")
        self.clear_btn.configure(state="normal" if (k or r or m or moved) and not busy else "disabled")

    # ------------------------------------------------ შენახვა (წაშლა + მობრუნება)
    def _save(self):
        rot = self._rotations()
        moved = self._reordered()
        if self._busy or not (self.sel or rot or moved or self._pending_copy()) or len(self.sel) >= self.n:
            return
        self._busy = True
        self.save_btn.configure(state="disabled", text="ინახება…")
        self.clear_btn.configure(state="disabled")
        for b in self.act + [self.all_btn]:
            b.configure(state="disabled")
        pages = sorted(self.sel)
        order = list(self.order) if moved else None
        to_folder = self.to_folder
        res = {}

        def job():
            try:
                out = ud.original_of(self.path) if to_folder else ud.new_edited_path(self.path)
                res["n"] = PageEditor.edit_file(self.path, pages, rot, order, out)
                res["out"], res["moved"], res["folder"] = out, moved, to_folder
            except Exception as e:
                res["err"] = e
                log_error(traceback.format_exc())
        # დამუშავების ფონური ნაკადის რიგში (პირველად): ამ დროს დოკუმენტს სხვა არავინ კითხულობს
        self.app.worker.submit(job, priority=-1)
        self._wait(res)

    def _wait(self, res):
        if not ("err" in res or "folder" in res):
            self.after(60, lambda: self._wait(res))
            return
        if "err" in res:
            self._busy = False
            self._set_info()
            e = res["err"]
            if isinstance(e, PermissionError):
                msg = ("ფაილი ვერ შეინახა — ის სხვა პროგრამაშია გახსნილი (მაგ. PDF-ის ან DjVu-ს წამკითხველში).\n"
                       "დახურეთ და თავიდან სცადეთ.")
            else:
                msg = "ცვლილება ვერ შეინახა:\n" + str(e)
            messagebox.showerror("გვერდების რედაქტირება", msg, parent=self)
            return
        k, r = res["n"]
        self._busy = False
        self.close()
        parts = []
        if k:
            parts.append(f"წაიშალა {k} გვერდი")
        if r:
            parts.append(f"მობრუნდა {r} გვერდი")
        if res["moved"]:
            parts.append("გადალაგდა")
        where = "შენახულია საქაღალდეში" if res["folder"] else "შენახულია მხოლოდ პროგრამაში"
        Toast(self.app, "✔  " + where,
              f"{os.path.basename(self.path)}" + (f" — {', '.join(parts)}" if parts else "")
              + ". დოკუმენტი თავიდან იკითხება.", GREEN, auto_close=6)
        try:
            self.on_done(res["out"])
        except Exception:
            log_error(traceback.format_exc())

    def close(self, result=None, refocus=True):
        if self._busy:
            return
        self._stop = True
        super().close(result, refocus)

    @staticmethod
    def edit_file(path, pages, rotate=None, order=None, out_path=None):
        """გვერდების წაშლა, მობრუნება და გადალაგება. rotate — {გვერდი: გრადუსი საათის ისრით}, order — ახალი რიგი;
        ნომრები ყველგან ძველი ფაილისაა. out_path — სად ჩაიწეროს (ნაგულისხმევად path-ის ადგილას). ბრუნავს (წაშლილი, მობრუნებული) გვერდების რაოდენობას."""
        pages = sorted(set(pages))
        rotate = {i: d % 360 for i, d in (rotate or {}).items() if d % 360 and i not in pages}
        out_path = out_path or path
        with open(path, "rb") as fh:
            data = fh.read()
        old = None                                # გადასაწერი ფაილის ძველი შიგთავსი — სარეზერვო ასლისთვის
        if os.path.exists(out_path):
            with open(out_path, "rb") as fh:
                old = fh.read()
        # ასლი — შემთხვევით წაშლილი/მობრუნებული გვერდი რომ დაბრუნდეს
        try:
            # ახალი ან ერთჯერადი (მხოლოდ პროგრამის) ფაილის სარეზერვო ასლი არ კეთდება
            if old is None or ud.original_of(out_path) != out_path:
                raise FileNotFoundError
            bdir = ud.BACKUP_DIR
            os.makedirs(bdir, exist_ok=True)
            with open(os.path.join(bdir, time.strftime("%Y%m%d-%H%M%S_") + os.path.basename(path)), "wb") as fh:
                fh.write(old)
            ud.prune_backups()
        except OSError:
            pass
        if path.lower().endswith((".djvu", ".djv")):
            import djvuedit
            if pages or rotate or order:
                out = djvuedit.edit_pages(data, pages, rotate, order)
            else:
                out = data                        # მხოლოდ პროგრამის ასლის საქაღალდეში გადატანა
        else:
            import pymupdf as fitz
            d = fitz.open(stream=data, filetype="pdf")
            for i, deg in rotate.items():        # ჯერ მობრუნება — ნომრები წაშლამდე ძველია
                pg = d[i]
                pg.set_rotation((pg.rotation + deg) % 360)
            if order:                             # რიგიც და წაშლაც ერთად
                d.select([i for i in order if i not in pages])
            elif pages:
                d.delete_pages(list(pages))
            out = d.tobytes(garbage=3, deflate=True) if (pages or rotate or order) else data
            d.close()
        engine.forget(path)                       # ძველი ასლი ქეშიდან (Windows-ზე ფაილს აღარ „ეჭიდება“)
        engine.forget(out_path)
        tmp = out_path + ".tmp_generacia"
        with open(tmp, "wb") as fh:
            fh.write(out)
        try:
            os.replace(tmp, out_path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        engine.forget(out_path)                   # შუალედში (წაკითხვისას) ქეშში მოხვედრილი ძველი ასლიც
        return len(pages), len(rotate)


class TemplatesWindow(ModernWindow):
    """დოკუმენტების შაბლონები — ცალკე ფანჯარა (მართვის პანელიდან): თითო სტრიქონში შაბლონი, „რედაქტირება“ და
    „აღდგენა“. შაბლონი ბევრია → ძებნის ველი და გადახვევა (ScrollArea)."""
    MAX_ROWS = 7

    @staticmethod
    def keys():
        order = list(ControlPanel.TPL_ORDER) + [k for k in ud.TEMPLATES if k not in ControlPanel.TPL_ORDER]
        return [k for k in order if k in ud.TEMPLATES]

    def __init__(self, app, anchor, replace=None):
        super().__init__(app, "დოკუმენტების შაბლონები", "template", BLUE, width=560, anchor=anchor, align="right",
                         subtitle="რედაქტირება და აღდგენა")
        f = app.f
        foot = self.footer()
        light_btn(app, foot, "შაბლონების საქაღალდე", lambda: self._do(lambda: ud.open_path(ud.DATA_DIR)),
                  icon="folder").pack(side="right")
        light_btn(app, foot, "მართვის პანელი", self._back, fg=NAVY, icon="sliders").pack(side="left")
        B = self.body
        keys = self.keys()
        self.rows = []
        if len(keys) > self.MAX_ROWS:            # ბევრი შაბლონი — ძებნა
            self.q = tk.StringVar()
            sf = tk.Frame(B, bg=CARD)
            sf.pack(fill="x", pady=(0, 8))
            tk.Label(sf, image=icons.icon(app, "search", 16, MUTED), bg=CARD).pack(side="left", padx=(2, 8))
            e = tk.Entry(sf, textvariable=self.q, bg=FEE_BG, fg=TEXT, relief="flat", font=f["entry"],
                         highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE)
            e.pack(side="left", fill="x", expand=True, ipady=4)
            self.q.trace_add("write", lambda *a: self._filter())
            self.after(250, e.focus_set)
            sa = ScrollArea(B, CARD)
            sa.pack(fill="both", expand=True)
            app.scrollables.append(sa)
            self._sa = sa
            host = sa.inner
        else:
            self._sa = None
            host = B
        for k in keys:
            color = ControlPanel.TPL_COLOR.get(k, BLUE)
            r = tk.Frame(host, bg=CARD)
            r.pack(fill="x", pady=3)
            ic = tk.Label(r, image=icons.icon(app, "template", 16, color), bg=_mix(color, CARD, 0.88), padx=6, pady=6)
            ic._round_r = 8
            ic.pack(side="left")
            tk.Label(r, text=ud.TEMPLATES[k][1], bg=CARD, fg=TEXT, font=f["base"], anchor="w").pack(
                side="left", fill="x", expand=True, padx=(10, 8))
            rb = light_btn(app, r, "", lambda k=k: self._do(lambda: app.restore_template(k)), fg=MUTED, icon="undo",
                           padx=7, pady=6)
            rb.pack(side="right")
            Tooltip(rb).text = "საწყისი შაბლონის აღდგენა (თქვენი ასლი შეინახება)"
            eb = light_btn(app, r, "რედაქტირება", lambda k=k: self._do(lambda: app.edit_template(k)), fg=NAVY,
                           icon="edit", padx=10, pady=6)
            eb.pack(side="right", padx=(0, 6))
            self.rows.append((ud.TEMPLATES[k][1].lower(), r))
        if self._sa is not None:
            self.H = None
            self.after(10, self._fit)
        self._swap_in(replace)


    def _fit(self):
        """გადახვევის არე — MAX_ROWS სტრიქონის სიმაღლით."""
        try:
            self.update_idletasks()
            rh = self.rows[0][1].winfo_reqheight() + 6 if self.rows else 40
            self._sa.configure(height=rh * self.MAX_ROWS)
            self._sa.pack_propagate(False)
            self.relayout()
        except tk.TclError:
            pass

    def _filter(self):
        q = self.q.get().strip().lower()
        for name, r in self.rows:
            r.pack_forget()
        for name, r in self.rows:
            if not q or q in name:
                r.pack(fill="x", pady=3)

    def _do(self, fn):
        self.close(refocus=False)
        self.app.after(180, fn)

    def _back(self):
        self.app._panel_win = ControlPanel(self.app, self.anchor, replace=self)


# ---------------------------------------------------------------- შეხსენებები
class BellButton(RButton):
    """„შეხსენების“ ღილაკი წითელი რიცხვით ზედა მარჯვენა კუთხეში (ფეისბუქის შეტყობინებების მსგავსად).
    რიცხვისთვის ადგილი (M) ყოველთვის დაჯავშნულია — მისი გამოჩენა განლაგებას არ აძრავებს. ღილაკი და რიცხვი
    ერთ სურათად იხატება: რიცხვს ზოლის ფერის რგოლი აქვს და ღილაკის კიდეზე სუფთად „ზის“."""
    M = 7
    _cache = collections.OrderedDict()

    def __init__(self, parent, **kw):
        self._count = 0
        super().__init__(parent, **kw)
        self._bd_item = tk.Canvas.create_text(self, 0, 0, anchor="center", text="", fill="white")

    def set_count(self, n):
        n = max(0, int(n))
        if n != self._count:
            self._count = n
            self._last = None
            self._draw()

    def _resize(self):
        RButton._resize(self)
        w, h = int(tk.Canvas.cget(self, "width")), int(tk.Canvas.cget(self, "height"))
        tk.Canvas.configure(self, width=w + self.M, height=h + self.M)

    def _img(self, w, h, r, fill, outside, count):
        key = (w, h, r, fill, outside, count)
        im = self._cache.get(key)
        if im is not None:
            return im
        S, M = 4, self.M

        def render():
            from PIL import Image, ImageDraw
            out_ = theme.bg(outside)
            pic = Image.new("RGB", (w * S, h * S), out_)
            d = ImageDraw.Draw(pic)
            d.rounded_rectangle([0, M * S, (w - M) * S - 1, h * S - 1], radius=r * S, fill=theme.bg(fill))
            if count:
                bw = 18 if count < 10 else 24
                cx, cy = w - M - 3, M + 2
                x0, x1 = cx - bw / 2, cx + bw / 2
                y0, y1 = cy - 9, cy + 9
                d.rounded_rectangle([(x0 - 2) * S, (y0 - 2) * S, (x1 + 2) * S, (y1 + 2) * S], radius=11 * S, fill=out_)
                d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=9 * S, fill="#E5484D")
            return pic.resize((w, h), Image.LANCZOS)
        im = theme.photo(self, render)
        self._cache[key] = im
        while len(self._cache) > 60:
            self._cache.popitem(last=False)
        return im

    def _draw(self):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
            if w <= 1 or h <= 1:
                w, h = self.winfo_reqwidth(), self.winfo_reqheight()
            o, M = self._o, self.M
            fill, fg, outside = self._colors()
            bh = h - M
            r = o["radius"] if o["radius"] is not None else max(4, min(12, bh // 3))
            key = (w, h, r, fill, fg, outside, o["text"], str(o["font"]), o["icon"], self._count)
            if key == self._last:
                return
            self._last = key
            if tk.Canvas.cget(self, "bg").upper() != outside:
                tk.Canvas.configure(self, bg=outside)
            ui.show_img(self, self._bg_item, self._img(w, h, r, fill, outside, self._count))
            bw = w - M
            fnt = ui.font_obj(self, o["font"])
            isz = self._icon_size()
            tw = fnt.measure(str(o["text"]))
            x0 = (bw - (isz + self._gap() + tw)) / 2
            cy = M + bh / 2
            tk.Canvas.coords(self, self._ic_item, int(round(x0)), int(cy))
            ui.show_img(self, self._ic_item, icons.icon(self, o["icon"] or "bell", isz, fg, ctx=fill))
            tk.Canvas.coords(self, self._tx_item, x0 + isz + self._gap() + tw / 2, cy)
            self.__dict__["_th_ctx"] = fill          # theme: წარწერა ღილაკის ფერზე
            tk.Canvas.itemconfigure(self, self._tx_item, text=o["text"], fill=fg, font=o["font"])
            if hasattr(self, "_bd_item"):
                self.__dict__["_th_ctx"] = "#E5484D"     # რიცხვი — წითელ წრეზე (თეთრი რჩება)
                tk.Canvas.itemconfigure(self, self._bd_item, fill="white")
                self.__dict__["_th_ctx"] = fill
                c = self._count
                tk.Canvas.coords(self, self._bd_item, w - M - 3, M + 2)
                tk.Canvas.itemconfigure(self, self._bd_item, text=(str(c) if c < 100 else "99+") if c else "",
                                        font=(o["font"][0], 8, "bold") if isinstance(o["font"], tuple) else "TkSmallCaptionFont")
                tk.Canvas.tag_raise(self, self._bd_item)
        except tk.TclError:
            pass


class RCheck(tk.Canvas):
    """მოსანიშნი კვადრატი (მომრგვალებული კუთხეებით): მონიშნული — მწვანე, თეთრი ✓-ით."""
    SIZE = 22
    _imgs = {}

    def __init__(self, parent, value, command, color=GREEN):
        super().__init__(parent, width=self.SIZE, height=self.SIZE, highlightthickness=0, bd=0,
                         bg=parent.cget("bg"), cursor="hand2", takefocus=0)
        self._no_round = self._no_hover = True
        self.value, self.command, self.color = bool(value), command, color
        self._hover = False
        self._item = self.create_image(0, 0, anchor="nw")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        on_click(self, self._click)
        self.draw()

    def _set_hover(self, on):
        self._hover = on
        self.draw()

    def _click(self, e):
        if 0 <= e.x < self.SIZE and 0 <= e.y < self.SIZE:
            self.value = not self.value
            self.draw()
            if self.command:
                self.command(self.value)

    def set_bg(self, bg):
        tk.Canvas.configure(self, bg=bg)

    def draw(self):
        key = (self.value, self._hover, self.color)
        im = self._imgs.get(key)
        if im is None:
            value, hover, color = self.value, self._hover, self.color

            def render():
                from PIL import Image, ImageDraw
                B = theme.bg
                S, n = 4, self.SIZE
                pic = Image.new("RGBA", (n * S, n * S), (0, 0, 0, 0))
                d = ImageDraw.Draw(pic)
                if value:
                    d.rounded_rectangle([S, S, (n - 1) * S, (n - 1) * S], radius=6 * S,
                                        fill=B(_mix(color, "#000000", 0.1) if hover else color))
                    d.line([(6.2 * S, 11.4 * S), (9.6 * S, 14.8 * S), (15.8 * S, 7.6 * S)], fill="#FFFFFF",
                           width=int(2.3 * S), joint="curve")
                    for px, py in ((6.2, 11.4), (9.6, 14.8), (15.8, 7.6)):
                        rr = 1.15 * S
                        d.ellipse([px * S - rr, py * S - rr, px * S + rr, py * S + rr], fill="#FFFFFF")
                else:
                    d.rounded_rectangle([S, S, (n - 1) * S, (n - 1) * S], radius=6 * S, fill=B("#FFFFFF"),
                                        outline=B(color if hover else "#9AA9BC"), width=int(1.7 * S))
                return pic.resize((n, n), Image.LANCZOS)
            im = theme.photo(self, render)
            self._imgs[key] = im
        self._im = im
        self.itemconfigure(self._item, image=im)


class UndoRing(tk.Canvas):
    """„დაბრუნება“ — პატარა ხატულა წარწერის გარეშე; გარშემო რგოლი, რომელიც უკუთვლით (10 წმ) ილევა."""
    SIZE = 28

    def __init__(self, parent, secs, on_undo, on_expire, size=None, tip="დაბრუნება", alpha=1.0, dark=False):
        self._a = alpha
        # მუქ ზოლზე (ზედა ლურჯი ზოლი) — ღია ფერები, თორემ ლურჯი რგოლი ფონში იკარგებოდა
        self._pal = (None, "#4A6488", "#E3EDFF", "#FFFFFF") if dark else ("#EAF1FD", "#D6E2F5", BLUE, BLUE)                  # გამჭვირვალობა (რბილი გამოჩენა/გაქრობა — fade)
        if size:
            self.SIZE = size
        super().__init__(parent, width=self.SIZE, height=self.SIZE, highlightthickness=0, bd=0,
                         bg=parent.cget("bg"), cursor="hand2", takefocus=0)
        self._no_round = self._no_hover = True
        self.secs, self.on_undo, self.on_expire = secs, on_undo, on_expire
        self.t0 = time.perf_counter()
        self._done = False
        self._ring = self.create_image(0, 0, anchor="nw")
        self._ic = self.create_image(self.SIZE // 2, self.SIZE // 2, anchor="center")
        self._ims = {}
        on_click(self, lambda e: self._undo())
        self.tip = Tooltip(self)
        self.tip.text = tip
        self._tick()

    # v50: ტაიმერები — მთავარ ფანჯარაზე (self._root().after). ადრე self.after-ით: დასრულებისას რგოლი საკუთარ
    # after-ში იშლებოდა და Tk-ს მისი ბრძანების წაშლა უკვე წაშლილ ვიჯეტზე უწევდა („NoneType … remove“ შეცდომა)

    def left(self):
        return max(0.0, self.secs - (time.perf_counter() - self.t0))

    def _frame(self, step):
        aq = int(round(self._a * 40))            # 40 საფეხური — fade რბილია, ქეში მცირე
        im = self._ims.get((step, aq))
        if im is None:
            def render():
                from PIL import Image, ImageDraw
                S, n = 4, self.SIZE
                pic = Image.new("RGBA", (n * S, n * S), (0, 0, 0, 0))
                d = ImageDraw.Draw(pic)
                box = [2 * S, 2 * S, (n - 2) * S, (n - 2) * S]
                fill, track, arc, icol = self._pal
                if fill:
                    d.ellipse(box, fill=theme.bg(fill))
                d.arc(box, 0, 360, fill=theme.bg(track), width=int(2.2 * S))
                if step > 0:
                    d.arc(box, -90, -90 + 360 * step / 100.0, fill=theme.fg(arc), width=int(2.2 * S))
                pic = pic.resize((n, n), Image.LANCZOS)
                isz = max(14, n // 2)
                ic = icons._render("undo", isz, theme.icon_color(icol), icons.STROKE)
                pic.alpha_composite(ic, ((n - isz) // 2, (n - isz) // 2))
                if aq < 40:
                    a = pic.getchannel("A").point(lambda v: v * aq // 40)
                    pic.putalpha(a)
                return pic
            im = theme.photo(self, render)
            self._ims[(step, aq)] = im
        return im

    def _paint(self):
        try:
            self._cur = self._frame(int(round(100 * self.left() / self.secs)))
            self.itemconfigure(self._ring, image=self._cur)
        except tk.TclError:
            pass

    def fade(self, a1, ms, done=None):
        """რბილი გამოჩენა/გაქრობა (smoothstep) — გამჭვირვალობით, ზომა და ადგილი არ იცვლება."""
        a0, t0 = self._a, time.perf_counter()

        def step():
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return
            t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
            self._a = a0 + (a1 - a0) * t * t * (3 - 2 * t)
            self._paint()
            if t < 1:
                self._root().after(15, step)
            elif done:
                done()
        step()

    def _tick(self):
        if self._done:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        left = self.left()
        self._paint()
        if left <= 0:
            self._done = True
            self.on_expire()
            return
        self._root().after(60, self._tick)

    def _undo(self):
        if not self._done:
            self._done = True
            self.on_undo()

    def set_bg(self, bg):
        tk.Canvas.configure(self, bg=bg)


# სტრიქონის ფერები: (სტრიქონის ფონი, ჩარჩო, დღეების აბის ფონი, აბის ტექსტი)
REM_COLORS = {
    "normal": (CARD, BORDER, FEE_BG, NAVY),
    "unknown": (CARD, BORDER, "#F3F5F8", MUTED),
    "yellow": ("#FFF7E0", "#F1D58E", "#F5C451", "#5C3B00"),
    "red": ("#FDECEC", "#F2B8B8", "#E5484D", "#FFFFFF"),
    "done": ("#EAF7EF", "#B9E2C8", GREEN, "#FFFFFF"),
    "ghost": ("#F6F7F9", "#E3E7ED", "#ECEFF3", "#A3ADBA"),
}
REM_COLS = ((0, 40), (1, 0), (2, 190), (3, 160), (4, 160), (5, 52), (6, 52), (7, 40))   # (სვეტი, მინ. სიგანე); 1 — იწელება


class RemRow:
    """ერთი შეხსენების სტრიქონი. ფერი იცვლება ადგილზე (ხელახლა აგების გარეშე — მოპტიჩკვისას არაფერი ხტება)."""

    def __init__(self, win, parent, idx, item):
        self.win, self.app, self.item = win, win.app, item
        A, f = win.app, win.app.f
        self.ghost = False
        self.outer = tk.Frame(parent, bg=BORDER)
        self.inner = tk.Frame(self.outer, bg=CARD)
        self.inner.pack(fill="both", expand=True, padx=1, pady=1)
        self.outer._round_r, self.outer._rc_inner = 10, self.inner
        g = self.inner
        for c, mn in REM_COLS:
            g.columnconfigure(c, minsize=mn, weight=1 if c == 1 else 0)
        self.num = tk.Label(g, text=str(idx), font=f["smallb"], anchor="center")
        self.num.grid(row=0, column=0, sticky="we", padx=(6, 0), pady=7)
        self.name = tk.StringVar(value=item.get("name", ""))
        self.ent = tk.Entry(g, textvariable=self.name, font=f["entry"], relief="flat", bd=0, highlightthickness=1,
                            fg=TEXT, highlightcolor=BLUE, width=10)
        self.ent.grid(row=0, column=1, sticky="we", padx=(4, 10), ipady=3)
        self.ent.bind("<Return>", lambda e: (self._save_name(), self.win.focus_set()))
        self.ent.bind("<FocusOut>", lambda e: self._save_name(), add="+")
        A.hist[str(self.name)] = History(self.name)
        self.qn = tk.Label(g, text=item.get("qn", "") or "—", font=f["base"], anchor="center")
        self.qn.grid(row=0, column=2, sticky="we")
        # v46: განცხადებაზე პასუხის ბოლო დღე (საფასურის N-ე სამუშაო დღე) — თარიღი
        self.ans = tk.Label(g, text=item.get("answer_by") or "—", font=f["base"], anchor="center")
        self.ans.grid(row=0, column=3, sticky="we")
        Tooltip(self.ans).text = "განცხადებას პასუხი ამ დღემდე უნდა გაეცეს (საფასურის მიხედვით, სამუშაო დღეებით)"
        self.pill = pill_label(g, "", CARD, NAVY, f["smallb"], minw=118)
        self.pill.grid(row=0, column=4)
        self.pill_tip = Tooltip(self.pill)
        self.chk = RCheck(g, item.get("done"), self._toggle)
        self.chk.grid(row=0, column=5)
        Tooltip(self.chk).text = "პასუხი მოვიდა"
        self.trash = A._btn(g, "", self._delete, bg=CARD, active="#FBE4E4", fg="#B42318", padx=6, pady=5, icon="trash")
        self.trash.grid(row=0, column=6)
        Tooltip(self.trash).text = "წაშლა"
        self.slot = tk.Frame(g, bg=CARD, width=UndoRing.SIZE, height=UndoRing.SIZE)
        self.slot.grid(row=0, column=7, padx=(0, 6))
        self.slot.grid_propagate(False)
        self.ring = None
        for w in (self.outer, self.inner, self.num, self.qn, self.ans, self.pill):
            w.bind("<Double-Button-1>", lambda e: self._open_letter(), add="+")
        self.apply()

    def _open_letter(self):
        p = self.item.get("path")
        if p and os.path.isfile(p):
            open_file(p)

    def state(self):
        import reminders
        return "ghost" if self.ghost else reminders.state(self.item)

    def apply(self):
        import reminders
        st = self.state()
        bg, bd, pb, pf = REM_COLORS[st]
        try:
            self.outer.configure(bg=bd)
            for w in (self.inner, self.num, self.qn, self.ans, self.slot):
                w.configure(bg=bg)
            self.ans.configure(text=self.item.get("answer_by") or "—", fg=NAVY if st != "ghost" else "#A3ADBA")
            self.num.configure(fg=MUTED if st != "ghost" else "#B5BEC9")
            self.qn.configure(fg=TEXT if st != "ghost" else "#A3ADBA")
            self.ent.configure(bg=bg, highlightbackground=bg, readonlybackground=bg,
                               fg=TEXT if st != "ghost" else "#A3ADBA", state="readonly" if st == "ghost" else "normal")
            set_pill(self.pill, reminders.days_text(self.item), pb, pf, outside=bg)
            self.pill_tip.text = f"ურბანულისთვის მიცემული ვადა (წერილში): {self.item.get('deadline') or '—'}"
            self.chk.set_bg(bg)
            self.trash.configure(bg=_mix(bg, "#000000", 0.035) if bg != CARD else "#F3F5F9")
            if self.ring is not None:
                self.ring.set_bg(bg)
            self.trash.refresh()
        except tk.TclError:
            pass

    def _save_name(self):
        import reminders
        v = self.name.get().strip()
        if self.ghost or v == (self.item.get("name") or ""):
            return
        self.item["name"] = v
        self.item["name_manual"] = True
        reminders.update(self.item["id"], name=v, name_manual=True)
        self.app.reminders_changed(skip=self.win)

    def _toggle(self, val):
        import reminders
        if self.ghost:
            self.chk.value = bool(self.item.get("done"))
            self.chk.draw()
            return
        self.item["done"] = bool(val)
        reminders.update(self.item["id"], done=bool(val))
        self.apply()
        self.app.reminders_changed(skip=self.win)

    def _delete(self):
        if self.ghost:
            return
        self.win.delete_rows([self])

    def set_ghost(self, on):
        self.ghost = on
        self.apply()

    def show_ring(self, secs, on_undo, on_expire):
        self.hide_ring()
        self.ring = UndoRing(self.slot, secs, on_undo, on_expire)
        self.ring.place(relx=0.5, rely=0.5, anchor="center")

    def hide_ring(self):
        if self.ring is not None:
            try:
                self.ring.destroy()
            except tk.TclError:
                pass
            self.ring = None


class RemindersWindow(ModernWindow):
    """შეხსენებები — ურბანულისთვის გაგზავნილი წერილების პასუხის ვადები (reminders.py).
    სტრიქონი: № | ქეისის სახელი (შესწორებადი) | განცხადების ნომერი | დარჩენილი დღეები | ✓ პასუხი მოვიდა | წაშლა.
    ≤ 2 დღე — ყვითელი, ვადის დღე და შემდეგ — წითელი (ზარზე წითელი რიცხვი), მოპტიჩკული — მწვანე.
    წაშლა: ფაილიდან მაშინვე იშლება; სტრიქონი 10 წამი ნაცრისფრად რჩება და ნაგვის ყუთის მარჯვნივ ჩნდება
    „დაბრუნება“ (რგოლი-უკუთვლა). ფანჯრის დახურვისას წაშლა საბოლოოა."""
    UNDO_SEC = 10
    MAX_ROWS = 8

    def __init__(self, app, anchor):
        super().__init__(app, "შეხსენებები", "bell", "#E5484D", width=1000, anchor=anchor, align="right",
                         subtitle="ურბანულის პასუხის ვადები")
        f = app.f
        foot = self.footer()
        for st, t in (("yellow", "2 დღე ან ნაკლები"), ("red", "ვადის დღე"), ("done", "პასუხი მოვიდა")):
            tk.Label(foot, text="", bg=REM_COLORS[st][2], width=2, font=f["tiny"]).pack(side="left", padx=(0, 6))
            tk.Label(foot, text=t, bg=CARD, fg=MUTED, font=f["small"]).pack(side="left", padx=(0, 16))
        tk.Label(foot, text="ორმაგი დაწკაპუნება — წერილის გახსნა", bg=CARD, fg=MUTED, font=f["small"]).pack(side="right")
        B = self.body
        # სათაურების სტრიქონი — იგივე სვეტები, რაც სტრიქონებს (სიმეტრია); ბოლოს — „ყველას წაშლა“ + დაბრუნება
        hd = tk.Frame(B, bg=CARD)
        hd.pack(fill="x", padx=2)
        for c, mn in REM_COLS:
            hd.columnconfigure(c, minsize=mn, weight=1 if c == 1 else 0)
        # სათაურები — ზუსტად სტრიქონის სვეტების თავზე: სახელი მარცხნივ (ველის ტექსტის დასაწყისთან), დანარჩენი —
        # სვეტის ცენტრში, ისევე როგორც მნიშვნელობები (სიმეტრია)
        for c, t, anc in ((0, "№", "center"), (1, "ქეისის სახელი", "w"), (2, "განცხადების ნომერი", "center"),
                          (3, "განცხადებაზე პასუხი", "center"), (4, "ურბანულის ვადა", "center")):
            tk.Label(hd, text=t, bg=CARD, fg=MUTED, font=f["smallb"], anchor=anc).grid(
                row=0, column=c, sticky="we", padx=((6, 0) if c == 0 else (6, 10) if c == 1 else (0, 0)))
        ok = tk.Label(hd, image=icons.icon(app, "check", 16, MUTED), bg=CARD)
        ok.grid(row=0, column=5)
        Tooltip(ok).text = "პასუხი მოვიდა"
        self.trash_all = app._btn(hd, "", self.delete_all, bg="#F3F5F9", active="#FBE4E4", fg="#B42318", padx=6,
                                  pady=5, icon="trash")
        self.trash_all.grid(row=0, column=6)
        Tooltip(self.trash_all).text = "ყველას წაშლა"
        self.all_slot = tk.Frame(hd, bg=CARD, width=UndoRing.SIZE, height=UndoRing.SIZE)
        self.all_slot.grid(row=0, column=7, padx=(0, 6))
        self.all_slot.grid_propagate(False)
        self.all_ring = None
        tk.Frame(B, bg=BORDER, height=1).pack(fill="x", pady=(6, 6))
        self.holder = tk.Frame(B, bg=CARD)
        self.holder.pack(fill="both", expand=True)
        self.sa = None
        self.rows = []
        self.pending = {}            # id → (gone, row)
        self.pending_all = None      # (gone, rows)
        self.build()
        self.show()
        self.after(30000, self._minute)

    # ------------------------------------------------ აგება
    def build(self):
        import reminders
        for r in self.rows:
            r.hide_ring()
        for w in self.holder.winfo_children():
            w.destroy()
        if self.sa is not None and self.sa in self.app.scrollables:
            self.app.scrollables.remove(self.sa)
        self.sa = None
        self.rows = []
        self.pending, self.pending_all = {}, None
        self._hide_all_ring()
        items = reminders.load()
        f = self.app.f
        if not items:
            e = tk.Frame(self.holder, bg=CARD)
            e.pack(fill="x", pady=(18, 22))
            tk.Label(e, image=icons.icon(self.app, "bell", 34, "#B7C2D0"), bg=CARD).pack()
            tk.Label(e, text="შეხსენებები ჯერ არ არის", bg=CARD, fg=NAVY, font=f["h2"]).pack(pady=(8, 2))
            tk.Label(e, text="ურბანულისთვის წერილის შექმნისას ვადა აქ ავტომატურად დაემატება.", bg=CARD, fg=MUTED,
                     font=f["small"]).pack()
            self.trash_all.configure(state="disabled")
            return
        self.trash_all.configure(state="normal")
        parent = self.holder
        if len(items) > self.MAX_ROWS:
            self.sa = ScrollArea(self.holder, CARD)
            self.sa.pack(fill="both", expand=True)
            self.app.scrollables.append(self.sa)
            parent = self.sa.inner
        for i, it in enumerate(items, 1):
            r = RemRow(self, parent, i, it)
            r.outer.pack(fill="x", pady=3, padx=(1, 4 if self.sa else 1))
            self.rows.append(r)
        if self.sa is not None:
            self.update_idletasks()
            h = sum(r.outer.winfo_reqheight() + 6 for r in self.rows[:self.MAX_ROWS])
            self.sa.configure(height=h)
            self.sa.pack_propagate(False)
            self.holder.configure(height=h)

    def refresh(self):
        """გარედან შეიცვალა (ახალი წერილი, შუაღამე) — ფერები/დღეები; შემადგენლობა შეიცვალა → თავიდან აგება."""
        import reminders
        if self._closing:
            return
        items = reminders.load()
        live = [r for r in self.rows if not r.ghost]
        if [x["id"] for x in items] != [r.item["id"] for r in live] or self.pending or self.pending_all:
            if not self.pending and not self.pending_all:
                self.build()
                self.relayout()
            return
        by = {x["id"]: x for x in items}
        for r in live:
            r.item = by[r.item["id"]]
            r.apply()

    def _minute(self):
        if self._closing:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        for r in self.rows:
            r.apply()
        self.after(30000, self._minute)

    # ------------------------------------------------ წაშლა / დაბრუნება
    def delete_rows(self, rows):
        import reminders
        rows = [r for r in rows if not r.ghost]
        if not rows:
            return
        for r in rows:
            gone = reminders.remove([r.item["id"]])
            r.set_ghost(True)
            self.pending[r.item["id"]] = (gone, r)
            r.show_ring(self.UNDO_SEC, lambda r=r: self._undo_row(r), lambda r=r: self._expire_row(r))
        self.app.reminders_changed(skip=self)

    def _undo_row(self, r):
        import reminders
        gone, _ = self.pending.pop(r.item["id"], (None, None))
        if gone:
            reminders.restore(gone)
        r.hide_ring()
        r.set_ghost(False)
        self.app.reminders_changed(skip=self)

    def _expire_row(self, r):
        self.pending.pop(r.item["id"], None)
        r.hide_ring()
        self._drop_rows([r])

    def _drop_rows(self, rows):
        for r in rows:
            try:
                r.outer.destroy()
            except tk.TclError:
                pass
            if r in self.rows:
                self.rows.remove(r)
        if not self.rows:
            self.build()
        else:
            for i, r in enumerate(self.rows, 1):
                r.num.configure(text=str(i))
        self.relayout()

    def delete_all(self):
        import reminders
        rows = [r for r in self.rows if not r.ghost]
        if not rows or self.pending_all:
            return
        gone = reminders.remove([r.item["id"] for r in rows])
        for r in rows:
            r.set_ghost(True)
        self.pending_all = (gone, rows)
        self._hide_all_ring()
        self.all_ring = UndoRing(self.all_slot, self.UNDO_SEC, self._undo_all, self._expire_all)
        self.all_ring.place(relx=0.5, rely=0.5, anchor="center")
        self.app.reminders_changed(skip=self)

    def _hide_all_ring(self):
        if self.all_ring is not None:
            try:
                self.all_ring.destroy()
            except tk.TclError:
                pass
            self.all_ring = None

    def _undo_all(self):
        import reminders
        pa, self.pending_all = self.pending_all, None
        self._hide_all_ring()
        if pa:
            gone, rows = pa
            reminders.restore(gone)
            for r in rows:
                if r.item["id"] not in self.pending:
                    r.set_ghost(False)
        self.app.reminders_changed(skip=self)

    def _expire_all(self):
        pa, self.pending_all = self.pending_all, None
        self._hide_all_ring()
        if pa:
            self._drop_rows([r for r in pa[1] if r.item["id"] not in self.pending])

    def close(self, result=None):
        # ბოლო ცვლილება (ველში აკრეფილი სახელი) ინახება; წაშლა უკვე ფაილშია — დაბრუნების ვადა აღარ გრძელდება
        for r in self.rows:
            try:
                r._save_name()
            except Exception:
                pass
        if self.sa is not None and self.sa in self.app.scrollables:
            self.app.scrollables.remove(self.sa)
        super().close(result)
        try:
            self.app._rem_win = None
        except Exception:
            pass


class Toast(tk.Toplevel):
    """ეკრანის ქვედა მარჯვენა კუთხის შეტყობინება (Windows-ის შეტყობინებების მსგავსი): ამოცურდება,
    ფოკუსს არ იპარავს, რჩება მანამ, სანამ მომხმარებელი არ დააჭერს. სხვა საქმეს არ აწყვეტინებს."""
    W, H = 380, 112

    def __init__(self, app, title, text, color, action_text=None, action=None, auto_close=0):
        super().__init__(app, bg=color)
        self.overrideredirect(True)
        try:
            self.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        try:
            self.attributes("-topmost", True)
        except Exception:
            pass
        f = app.f
        # მომრგვალებული შეტყობინება: ფანჯრის ფონი გამჭვირვალეა, ჩარჩო — ფერადი, მომრგვალებული კუთხეებით
        holder = self
        if ui.rounded_popup(self, ud.IS_WIN):
            holder = tk.Frame(self, bg=color); holder.pack(fill="both", expand=True)
        body = tk.Frame(holder, bg=CARD); body.pack(fill="both", expand=True, padx=1, pady=1)
        if holder is not self:
            holder._round_r, holder._rc_inner = 12, body
        top = tk.Frame(body, bg=CARD); top.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(top, text=title, bg=CARD, fg=color, font=f["h2"], anchor="w").pack(side="left")
        x = tk.Label(top, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=f["base"])
        x.pack(side="right"); on_click(x, lambda e: self.close())
        tk.Label(body, text=text, bg=CARD, fg=MUTED, font=f["small"], anchor="w", justify="left",
                 wraplength=self.W - 40).pack(fill="x", padx=12)
        btns = tk.Frame(body, bg=CARD); btns.pack(fill="x", padx=12, pady=(6, 10))
        if action_text and action:
            app._btn(btns, action_text, lambda: (self.close(), action()), bg=color, active=_mix(color, "#000000", 0.12),
                     padx=14, pady=4).pack(side="right")
            app._btn(btns, "მოგვიანებით", self.close, bg="#E6EBF2", active="#D5DCE6", fg=TEXT, padx=10, pady=4).pack(side="right", padx=(0, 8))
        else:
            app._btn(btns, "კარგი", self.close, bg="#E6EBF2", active="#D5DCE6", fg=TEXT, padx=14, pady=4).pack(side="right")
        if auto_close:
            self.after(int(auto_close * 1000), self.close)
        self.geometry(f"{self.W}x10+-3000+-3000")
        self.update_idletasks()
        h = max(self.H, self.winfo_reqheight())         # სიმაღლე — ტექსტის მიხედვით (შრიფტი Windows-ზე დიდია)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self._x, self._y = sw - self.W - 18, sh - h - 64
        self.geometry(f"{self.W}x{h}+{self._x}+{sh}")
        self._slide(sh)
        fade_window(self, 0.0, 1.0, 220)

    def _slide(self, y):
        if not self.winfo_exists():
            return
        # ამოცურება შენელებით (ადრე თანაბარი 24 px ბიჯით — ბოლოს „ჯახით“ ჩერდებოდა)
        y = max(self._y, y - max(2, int((y - self._y) * 0.22)))
        self.geometry(f"+{self._x}+{y}")
        if y > self._y:
            self.after(12, self._slide, y)

    def close(self):
        if getattr(self, "_closing", False):
            return
        self._closing = True

        def kill():
            try:
                self.withdraw()                  # ჯერ დამალვა — დაშლისას კუთხეები არ უნდა „ციმციმებდეს“
                self.destroy()
            except Exception:
                pass
        try:
            fade_window(self, float(self.attributes("-alpha")), 0.0, 160, kill)
        except Exception:
            kill()


# ---------------------------------------------------------------- ქართული ასოები ველებში (Windows)
# Windows 10/11-ში ჩართულია „Beta: Use Unicode UTF-8 for worldwide language support“ (სისტემის კოდირება
# 65001). ამ დროს Tk 9 ქართულ განლაგებაზე აკრეფილ ასოს არასწორად კითხულობს: „ა“-ს ნაცვლად ველში
# იწერება „áƒ“ (ასოს UTF-8 ბაიტები, Windows-1252-ით წაკითხული). ეს Tk-ის შეცდომაა, პროგრამის კოდი არ
# მონაწილეობს; ამ პარამეტრის გარეშე (ჩვეულებრივ Windows 11-ზე) ყველაფერი სწორად მუშაობდა.
# გამოსავალი: კლავიშის დაჭერისას სწორ ასოს Windows-ს თავად ვეკითხებით (ToUnicodeEx — მიმდინარე
# განლაგება, Shift/CapsLock) და, თუ Tk-მ სხვა ჩასვა, ვცვლით. Windows-ის პარამეტრების შეცვლა საჭირო არ არის.
_CP1252_HIGH = set(bytes(range(0x80, 0x100)).decode("cp1252", errors="ignore"))


def _vk_char(vk):
    """ვირტუალური კლავიშის კოდი → ასო მიმდინარე განლაგებით (ან None)."""
    try:
        import ctypes
        u = ctypes.windll.user32
        u.GetKeyboardLayout.restype = ctypes.c_void_p
        hkl = u.GetKeyboardLayout(0)
        state = (ctypes.c_ubyte * 256)()
        if not u.GetKeyboardState(state):
            return None
        u.MapVirtualKeyExW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
        sc = u.MapVirtualKeyExW(vk, 0, hkl)
        buf = ctypes.create_unicode_buffer(8)
        u.ToUnicodeEx.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int,
                                  ctypes.c_uint, ctypes.c_void_p]
        n = u.ToUnicodeEx(vk, sc, state, buf, 8, 4, hkl)      # 4 = კლავიატურის მდგომარეობა არ შეიცვალოს
        return buf.value[:n] if n > 0 else None
    except Exception:
        return None


def _fix_key_char(e):
    """v39: გაეშვება Tk-ის ჩასმამდე (იხ. _prepend_class_binding) — სწორ ასოს თავად ვსვამთ და „break“-ით Tk-ის
    ჩასმას ვაჩერებთ. ადრე ჯერ Tk „მოჯიბაკეს“ (áƒ…) სვამდა, შემდეგ ვასწორებდით — ეს შუალედური მდგომარეობა
    ისტორიაში ჩაიწერებოდა: Ctrl+Z-ზე აკრეფილი ასოები ჯერ უცნაურ სიმბოლოებად იქცეოდა და მხოლოდ მეორედ ქრებოდა."""
    ch = e.char or ""
    try:
        if e.state & 0x4 or e.state & 0x20000:          # Ctrl / Alt — მალსახმობები (Ctrl+C…) ჩვენი საქმე არ არის
            return None
    except Exception:
        pass
    # v54: ადრე ვასწორებდით მხოლოდ „მოჯიბაკეს“ (Windows-1252-ის 0x80–0xFF: á, ƒ, Ã…). ზოგ კომპიუტერზე/განლაგებაზე
    # Tk ქართულ ასოს „?“-ად აწვდის ან საერთოდ ცარიელს — მაშინ ქართული აკრეფა არ მუშაობდა. ახლა ამ შემთხვევებშიც
    # ასოს მიმდინარე განლაგებიდან ვიღებთ (ToUnicodeEx) და თავად ვსვამთ.
    mojibake = bool(ch) and all(c in _CP1252_HIGH for c in ch)
    lost = ch in ("", "?")
    if not mojibake and not lost:
        return None
    good = _vk_char(e.keycode)
    _key_diag(e, ch, good)
    if not good or good == ch or not good.isprintable():
        return None
    if lost and not all("\u10a0" <= c <= "\u10ff" or "\u1c90" <= c <= "\u1cbf" for c in good):
        return None                                      # „?“/ცარიელი — მხოლოდ ქართულ ასოს ვასწორებთ
    w = e.widget
    try:
        if str(w.cget("state")) in ("disabled", "readonly"):
            return "break"
    except Exception:
        pass
    try:
        if isinstance(w, tk.Text):
            if w.tag_ranges("sel"):
                w.delete("sel.first", "sel.last")
            w.insert("insert", good)
            w.see("insert")
        else:
            try:
                if w.selection_present():
                    w.delete("sel.first", "sel.last")
            except Exception:
                pass
            i = w.index("insert")
            w.insert(i, good)
            w.icursor(i + len(good))
            try:
                w.xview("insert")
            except Exception:
                pass
    except Exception:
        log_error(traceback.format_exc())
    return "break"


_KEY_DIAG = [0]


def _key_diag(e, ch, good):
    """დიაგნოსტიკა (keys.log): პირველი 40 შესწორებული/საეჭვო ღილაკი სესიაში — რას აწვდის Tk და რა უნდა ყოფილიყო."""
    if _KEY_DIAG[0] >= 40:
        return
    _KEY_DIAG[0] += 1
    try:
        with open(os.path.join(ud.DATA_DIR, "keys.log"), "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} v{VERSION} char={ch!r} keycode={e.keycode} "
                     f"keysym={e.keysym!r} state={e.state:#x} layout={good!r} widget={e.widget.winfo_class()}\n")
    except Exception:
        pass


def _prepend_class_binding(root, cls, seq, func):
    """კლასის ბმული, რომელიც Tk-ის საკუთარ ბმულამდე სრულდება (bind_class(add="+") ბოლოში ამატებს)."""
    root.bind_class(cls, seq, func, add="+")
    script = str(root.tk.call("bind", cls, seq))
    lines = script.split("\n")
    name = getattr(func, "__name__", "")
    mine = [l for l in lines if name and name in l]
    if not mine:
        return
    rest = [l for l in lines if l not in mine]
    root.tk.call("bind", cls, seq, "\n".join(mine + rest))


class Round2:
    """docflow — მეორე წრე. პირველი წრის (თანხმობა + ტექსტი + ბრძანება) დაფიქსირების შემდეგ წერილი უფროსთან
    მიდის; ხელმოწერისას docflow-ის „დოკუმენტებში“ ამ განცხადების სტრიქონი ყვითლდება და იგივე უნდა
    გაკეთდეს მეორედ (წერილი მაშინ განმცხადებელთან მიდის).

    პროგრამა პირველი წრის მომზადებისას განცხადებას „მოლოდინის“ სიაში ამატებს (settings.json →
    docflow_pending) და ყოველ ~1.5 წუთში ფონურად ამოწმებს (docflow.check_signed — ეკრანზე არაფერი იცვლება).
    ყვითელი სტრიქონი გამოჩნდა →
      • Chrome დამალულია/დახურულია → მეორე წრე ჩუმად მზადდება და შეტყობინება ამბობს „მზადაა“;
      • Chrome ეკრანზეა (მომხმარებელი მასში მუშაობს) → მის ეკრანს არ ვეხებით: შეტყობინება „მოვამზადო?“.
    „დაფიქსირება“ — ორივე წრეზე მხოლოდ მომხმარებელი. გამორთვა: settings.json-ში "docflow_round2": false."""
    POLL_SEC = 90
    EXPIRE_DAYS = 14
    ASK_AGAIN_SEC = 900                  # „მოგვიანებით“/შეცდომა → ავტომატურად 15 წუთში ისევ

    def __init__(self, app):
        self.app = app
        self.busy = False                # მეორე წრე ახლა მზადდება
        self.checking = False
        self.asked = {}                  # ნომერი → დრო (ბოლოს ვკითხეთ/ვერ მომზადდა)
        self.last_check = None           # ბოლო შემოწმების დრო (R2Popup-ში ჩანს)
        self.last_res = None             # ბოლო შედეგი: {ნომერი: ხელმოწერილია?} ან None (docflow მიუწვდომელი)
        self.profile = os.path.join(ud.DATA_DIR, "docflow_chrome")
        app.after(300, lambda: _safe(app.send._r2_show))
        if ud.IS_WIN:
            # „--signed“ — პროგრამა ფონურმა შემოწმებამ გახსნა (ხელი მოეწერა): მაშინვე ვამოწმებთ
            app.after(3000 if "--signed" in sys.argv else 15000, self._tick)

    def enabled(self):
        return self.app.settings.get("docflow_round2", True) is not False

    # ------------------------------------------------ სია
    def items(self):
        it = self.app.settings.get("docflow_pending")
        return [x for x in it if isinstance(x, dict) and x.get("n")] if isinstance(it, list) else []

    def _save(self, items):
        self.app.settings["docflow_pending"] = items
        ud.save_settings(self.app.settings)
        try:
            self.app.send._r2_show()
        except Exception:
            pass

    def add(self, number, text, order):
        if not self.enabled():
            return
        items = [x for x in self.items() if x["n"] != number]
        items.append({"n": number, "text": text, "order": order, "t": time.time()})
        self.asked.pop(number, None)
        self._save(items)

    def remove(self, number):
        self.asked.pop(number, None)
        self._save([x for x in self.items() if x["n"] != number])

    def restore(self, item):
        """„შეწყვეტის“ გაუქმება (10 წამი) — ჩანაწერი ბრუნდება იგივე სახით (დამატების დროც)."""
        if not isinstance(item, dict) or not item.get("n"):
            return
        items = [x for x in self.items() if x["n"] != item["n"]]
        items.append(item)
        items.sort(key=lambda x: float(x.get("t", 0)))
        self._save(items)

    def _put(self, fn):
        self.app.send.q.put(fn)

    # ------------------------------------------------ შემოწმება
    def _tick(self):
        try:
            self.check()
        except Exception:
            log_error(traceback.format_exc())
        sec = self.app.settings.get("docflow_poll_sec", self.POLL_SEC)
        self.app.after(int(max(30, sec if isinstance(sec, (int, float)) else self.POLL_SEC) * 1000), self._tick)

    def check(self, force=False):
        if not ud.IS_WIN or not self.enabled() or self.checking or self.busy or self.app.send._df_busy:
            return
        now = time.time()
        items = self.items()
        keep = [x for x in items if now - float(x.get("t", now)) < self.EXPIRE_DAYS * 86400]
        if len(keep) != len(items):
            self._save(keep)
        nums = [x["n"] for x in keep if force or now - self.asked.get(x["n"], 0) > self.ASK_AGAIN_SEC]
        if not nums:
            return
        import docflow
        self.checking = True
        _safe(self.app.send._r2_show)            # ფანჯარაში „მოწმდება…“

        def run():
            res = None
            try:
                res = docflow.check_signed(self.profile, nums, refocus=lambda: self._put(self.app.send._refocus_app))
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self._put(lambda: self._checked(res, force))
        threading.Thread(target=run, daemon=True).start()

    def _checked(self, res, force=False):
        self.checking = False
        self.last_check, self.last_res = time.time(), res
        _safe(self.app.send._r2_show)            # შედეგი ჩანს R2Popup-ში (ქვედა ზოლში ტექსტი აღარ იწერება)
        if res is None:
            return
        signed = [n for n, ok in res.items() if ok]
        if signed:
            self._signed(signed[0])          # დანარჩენი — შემდეგ შემოწმებაზე (ერთდროულად მხოლოდ ერთი)

    def _signed(self, number):
        import docflow
        it = next((x for x in self.items() if x["n"] == number), None)
        if not it or self.busy:
            return
        if not os.path.isfile(it.get("order", "")):
            self.remove(number)
            Toast(self.app, "✍  დოკუმენტი ხელმოწერილია",
                  f"{number}: ხელმძღვანელმა განმცხადებლისთვის გასაგზავნ წერილს ხელი მოაწერა, თუმცა ბრძანების "
                  f"ფაილი ({os.path.basename(it.get('order', ''))}) აღარ მოიძებნა. მეორე წრე გთხოვთ, ხელით შეასრულოთ.",
                  "#D9822B")
            return
        self._flash()
        if not docflow._port_from(self.profile) or docflow.is_hidden(self.profile):
            # Chrome არ ჩანს — ჯერ ვაცნობებთ, რომ მეორე წრე იწყება, შემდეგ ჩუმად ვამზადებთ (მზადყოფნაზე — მეორე
            # შეტყობინება). ადრე პირველი შეტყობინება არ იყო: ჩანდა მხოლოდ საბოლოო „მზადაა“
            Toast(self.app, "✍  დოკუმენტი ხელმოწერილია",
                  f"{number}: ხელმძღვანელმა განმცხადებლისთვის გასაგზავნ წერილს ხელი მოაწერა. პროგრამა იწყებს "
                  "მეორე წრის მომზადებას: თანხმობის მონიშვნას, წერილის ტექსტის ჩასმასა და ბრძანების დართვას.",
                  BLUE, auto_close=12)
            self.run(it, interactive=False)
        else:
            self.asked[number] = time.time()
            Toast(self.app, "✍  დოკუმენტი ხელმოწერილია",
                  f"{number}: ხელმძღვანელმა განმცხადებლისთვის გასაგზავნ წერილს ხელი მოაწერა. მოვამზადო მეორე წრე "
                  "(თანხმობის მონიშვნა, წერილის ტექსტის ჩასმა, ბრძანების დართვა)? „დაფიქსირებას“ თქვენ დააჭერთ.",
                  BLUE, "მომზადება", lambda: self.run(it, interactive=True))

    def _flash(self):
        """დავალებების ზოლში პროგრამის ხატულა ანათებს, სანამ პროგრამას არ გახსნით (ჩაკეცილისას შესამჩნევად)."""
        if not ud.IS_WIN:
            return
        try:
            import ctypes
            from ctypes import wintypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                            ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
            hwnd = int(self.app.wm_frame(), 16)
            fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)   # FLASHW_ALL | FLASHW_TIMERNOFG
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(fi))
        except Exception:
            pass

    # ------------------------------------------------ მომზადება
    def run(self, it, interactive):
        import docflow
        A, S = self.app, self.app.send
        number = it["n"]
        if self.busy or S._df_busy:
            if interactive:
                messagebox.showinfo("docflow", "docflow ახლა დაკავებულია — სცადეთ რამდენიმე წამში.")
            return
        self.busy = True
        S.status.configure(text=f"🌐 {number} — მეორე წრე მზადდება docflow-ში…")
        put = self._put

        def reveal():
            if ud.IS_WIN:
                try:
                    import ctypes
                    ctypes.windll.user32.AllowSetForegroundWindow(-1)
                except Exception:
                    pass
            threading.Thread(target=lambda: _safe(lambda: docflow.reveal(self.profile)), daemon=True).start()

        def ok(rep):
            self.busy = False
            self.remove(number)
            tm = next((l for l in rep.splitlines() if l.startswith("⏱")), "")
            S.status.configure(text=f"✔ {number} — მეორე წრე მზადაა. შეამოწმეთ და „დაფიქსირება“ თავად დააჭირეთ.  {tm}")
            if interactive:
                reveal()
            else:
                Toast(A, "✔  მეორე წრე მომზადებულია", f"{number}: თანხმობა მონიშნულია, წერილის ტექსტი ჩასმულია, "
                      "ბრძანება დართულია. გთხოვთ, გადაამოწმოთ და „დაფიქსირებას“ თავად დააჭიროთ.", GREEN, "🌐  გახსნა", reveal)

        def fail(err):
            self.busy = False
            self.asked[number] = time.time()
            S.status.configure(text=f"✖ {number} — მეორე წრე: {err[:120]}")
            Toast(A, "✖  მეორე წრე ვერ მომზადდა", f"{number}: {err[:160]}", "#B4232A", "ხელახლა",
                  lambda: self.run(it, interactive=True))

        def job():
            try:
                rep = docflow.fill(self.profile, number, it.get("text", ""), it["order"], log=lambda m: None,
                                   step=lambda i: None, refocus=lambda: put(S._refocus_app), round2=True,
                                   attach=A.settings.get("docflow_attach", True) is not False)
                put(lambda: ok(rep))
            except docflow.DocflowError as e:
                put(lambda e=e: fail(str(e)))
            except Exception:
                tb = traceback.format_exc(); log_error(tb)
                put(lambda: fail("მოულოდნელი შეცდომა (დეტალები errors.log-ში)"))
        threading.Thread(target=job, daemon=True).start()


class R2Popup(tk.Toplevel):
    """ხელმოწერის მოლოდინში მყოფი განცხადებები (Round2) — პატარა ფანჯარა ღილაკის თავზე.
    თითო განცხადება: ნომერი, როდის დაემატა, ბოლო შემოწმების შედეგი და „შეწყვეტა“ (10 წამი „დაბრუნება“).
    ქვემოთ: ბოლო შემოწმების დრო და „ახლავე შემოწმება“. იხურება: ✕, Esc, ფანჯრის გარეთ დაწკაპუნება, ღილაკი."""
    W = 440
    UNDO_SEC = 10

    def __init__(self, app, anchor, below=False):
        super().__init__(app, bg=BLUE)
        self.app, self.anchor = app, anchor
        self.below = below                   # v46: მართვის პანელიდან — ზედა ზოლის ღილაკის ქვეშ
        self._screen = app.current
        self.overrideredirect(True)
        try:
            self.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        f = app.f
        holder = self
        if ui.rounded_popup(self, ud.IS_WIN):
            holder = tk.Frame(self, bg="#C9D6EA"); holder.pack(fill="both", expand=True)
        self.body = body = tk.Frame(holder, bg=CARD); body.pack(fill="both", expand=True, padx=1, pady=1)
        if holder is not self:
            holder._round_r, holder._rc_inner = 12, body
        top = tk.Frame(body, bg=CARD); top.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(top, image=icons.icon(app, "clock", 18, BLUE), bg=CARD).pack(side="left", padx=(0, 8))
        tk.Label(top, text="ხელმოწერის მოლოდინი", bg=CARD, fg=NAVY, font=f["h2"]).pack(side="left")
        x = tk.Label(top, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=f["base"])
        x.pack(side="right"); on_click(x, lambda e: self.close())
        # v46: ტექსტი ფანჯრის სიგანეზე იკეცება (ადრე ხაზის გადატანა ხელით იყო და Windows-ზე მარჯვნივ იჭრებოდა)
        tk.Label(body, text="ხელმოწერისთანავე პროგრამა მეორე წრეს თავად მოამზადებს. პროგრამის დახურვის "
                            "შემდეგაც ამოწმებს — ყოველ 30 წუთში (ხელმოწერისას პროგრამა თავად გაიხსნება).",
                 bg=CARD, fg=MUTED, font=f["small"], anchor="w", justify="left", wraplength=self.W - 32).pack(
            fill="x", padx=14)
        self.list = tk.Frame(body, bg=CARD); self.list.pack(fill="x", padx=14, pady=(8, 2))
        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", padx=14, pady=(6, 0))
        foot = tk.Frame(body, bg=CARD); foot.pack(fill="x", padx=14, pady=(8, 12))
        self.when = tk.Label(foot, text="", bg=CARD, fg=MUTED, font=f["small"], anchor="w", justify="left")
        self.when.pack(side="left", fill="x", expand=True)
        self.btn_check = app._btn(foot, "ახლავე შემოწმება", self._check_now, padx=12, pady=6, icon="search")
        self.btn_check.pack(side="right")
        self.rows = {}               # ნომერი → სტრიქონის Frame
        self.stopped = {}            # ნომერი → (ჩანაწერი, დარჩენილი წამი) — „დაბრუნება“-ს მოლოდინში
        self.refresh()
        self.bind("<Escape>", lambda e: self.close())
        self._click_id = app.bind_all("<Button-1>", self._outside, add="+")
        # გარეთ დაწკაპუნება ყოველთვის „all“-მდე არ აღწევს (ზოგი ველი/გადახვევის არე დაწკაპუნებას „ჭამს“) —
        # ამიტომ ვიჭერთ ფოკუსის დაკარგვასაც: ფანჯრის გარეთ დაწკაპუნებისას ფოკუსი მთავარ ფანჯარაზე გადადის
        self.bind("<FocusOut>", lambda e: self.after(60, self._focus_lost), add="+")
        self._conf_id = app.bind("<Configure>", lambda e: self._place() if e.widget is app else None, add="+")
        self._place(first=True)
        fade_window(self, 0.0, 1.0, 180)
        self.after(1000, self._tick)
        self.focus_force()

    # ------------------------------------------------ მდებარეობა: ღილაკის თავზე, მარცხენა კიდით
    def _place(self, first=False):
        try:
            self.update_idletasks()
            h = self.body.winfo_reqheight() + 2
            a = self.anchor
            x = a.winfo_rootx()
            y = a.winfo_rooty() - h - 8
            if self.below:
                x = a.winfo_rootx() + a.winfo_width() - self.W
                y = a.winfo_rooty() + a.winfo_height() + 8
            sw = self.winfo_screenwidth()
            x = max(4, min(x, sw - self.W - 4))
            self._y_final = max(4, y)
            if first:                                    # პირველად — 10px-ით ქვემოდან ამოცურდება (ზემოდან — ქვემოთ)
                y0 = self._y_final - 10 if self.below else self._y_final + 10
                self.geometry(f"{self.W}x{h}+{x}+{y0}")
                self._x = x
                self._slide(y0)
            else:
                self._x = x
                self.geometry(f"{self.W}x{h}+{x}+{self._y_final}")
        except tk.TclError:
            pass

    def _slide(self, y):
        if not self.winfo_exists():
            return
        if y < self._y_final:
            y = min(self._y_final, y + max(1, int((self._y_final - y) * 0.3)))
        else:
            y = max(self._y_final, y - max(1, int((y - self._y_final) * 0.3)))
        self.geometry(f"+{self._x}+{y}")
        if y != self._y_final:
            self.after(12, self._slide, y)

    # ------------------------------------------------ სია
    def refresh(self):
        if not self.winfo_exists():
            return
        R = self.app.round2
        f = self.app.f
        items = R.items()
        live = {x["n"] for x in items}
        allit = items + [it for n, (it, _l) in self.stopped.items() if n not in live]
        shown = [x["n"] for x in sorted(allit, key=lambda x: float(x.get("t", 0)))]   # შეწყვეტილი ადგილზე რჩება
        # ხელახლა ვაშენებთ მხოლოდ მაშინ, როცა შემადგენლობა შეიცვალა (წამების მთვლელი ცალკე ახლდება)
        key = tuple(shown) + tuple(sorted(self.stopped))
        if key != getattr(self, "_key", None):
            self._key = key
            for r in self.rows.values():
                r.destroy()
            self.rows = {}
            by = {x["n"]: x for x in items}
            for n in shown:
                self.rows[n] = self._row(n, by.get(n) or self.stopped[n][0], n in self.stopped)
            if not shown:
                r = tk.Label(self.list, text="სია ცარიელია — შესამოწმებელი განცხადება აღარ არის.", bg=CARD, fg=MUTED,
                             font=f["small"], anchor="w")
                r.pack(fill="x", pady=4)
                self.rows[None] = r
        # შედეგები და ბოლო შემოწმება
        res = R.last_res or {}
        for n, r in self.rows.items():
            st = getattr(r, "_state", None)
            if st is not None and n not in self.stopped:
                if R.checking:
                    st.configure(text="მოწმდება…", fg=MUTED)
                elif n in res:
                    st.configure(text="ხელმოწერილია ✔" if res[n] else "ჯერ ხელმოუწერელია", fg=GREEN if res[n] else MUTED)
        bg = self.app.settings.get("docflow_bg_last") if isinstance(self.app.settings.get("docflow_bg_last"), dict) else {}
        if R.checking:
            t = "docflow-ში მოწმდება…"
        elif not R.last_check and bg.get("t"):
            t = "ბოლო შემოწმება (პროგრამა დახურული იყო): " + time.strftime("%d.%m %H:%M", time.localtime(bg["t"]))
        elif R.last_check:
            t = "ბოლო შემოწმება: " + time.strftime("%H:%M", time.localtime(R.last_check))
            if R.last_res is None:
                t += "\ndocflow მიუწვდომელი იყო — ცოტა ხანში ისევ შევამოწმებ"
        else:
            sec = self.app.settings.get("docflow_poll_sec", R.POLL_SEC)
            sec = sec if isinstance(sec, (int, float)) else R.POLL_SEC
            t = f"მოწმდება ავტომატურად, ყოველ {max(30, sec) / 60:g} წუთში"
        self.when.configure(text=t)
        busy = R.checking or R.busy or not items
        self.btn_check.configure(state="disabled" if busy else "normal",
                                 text="მოწმდება…" if R.checking else "ახლავე შემოწმება")
        self._place()

    def _row(self, n, item, stopped):
        f = self.app.f
        r = tk.Frame(self.list, bg=CARD); r.pack(fill="x", pady=3)
        left = tk.Frame(r, bg=CARD); left.pack(side="left", fill="x", expand=True)
        num = tk.Label(left, text=n, bg=CARD, fg=MUTED if stopped else TEXT, font=f["entry"], anchor="w")
        num.pack(anchor="w")
        if stopped:
            tk.Label(left, text="შემოწმება შეწყდა", bg=CARD, fg="#B42318", font=f["small"], anchor="w").pack(anchor="w")
            # v46: ერთიანი „დაბრუნება“ — ხატულა + რგოლი-უკუთვლა (UndoRing); დრო R2Popup._tick-ს მიჰყვება
            b = UndoRing(r, self.stopped[n][1], lambda n=n: self._undo(n), lambda: None, size=30,
                         tip="შემოწმების დაბრუნება")
            b.pack(side="right", anchor="center")
            r._undo_btn = None
        else:
            t = item.get("t")
            sub = tk.Frame(left, bg=CARD); sub.pack(anchor="w")
            tk.Label(sub, text="დაემატა " + time.strftime("%d.%m %H:%M", time.localtime(float(t))) if t else "",
                     bg=CARD, fg=MUTED, font=f["small"]).pack(side="left")
            tk.Label(sub, text="  ·  ", bg=CARD, fg=MUTED, font=f["small"]).pack(side="left")
            r._state = tk.Label(sub, text="ჯერ არ შემოწმებულა", bg=CARD, fg=MUTED, font=f["small"])
            r._state.pack(side="left")
            b = self.app._btn(r, "შეწყვეტა", lambda n=n: self._stop(n), bg="#F3F5F9", active="#FBE4E4",
                              fg="#B42318", padx=10, pady=5, icon="x")
            b.pack(side="right", anchor="center")
            Tooltip(b).text = "ამ განცხადების შემოწმება წყდება — მეორე წრეს ხელით გააკეთებთ"
        return r

    # ------------------------------------------------ შეწყვეტა / დაბრუნება
    def _stop(self, n):
        R = self.app.round2
        item = next((x for x in R.items() if x["n"] == n), None)
        if item is None:
            return
        self.stopped[n] = (item, self.UNDO_SEC)
        R.remove(n)                                      # → send._r2_show → refresh

    def _undo(self, n):
        item = self.stopped.pop(n, (None,))[0]
        if item:
            self.app.round2.restore(item)                # → refresh

    def _tick(self):
        if not self.winfo_exists() or getattr(self, "_closing", False):
            return
        try:                                             # სხვა ეკრანზე გადასვლა / ჩაკეცვა — ფანჯარა იხურება
            if self.app.current is not self._screen or self.app.state() == "iconic":
                self.close()
                return
        except tk.TclError:
            pass
        changed = False
        for n in list(self.stopped):
            item, left = self.stopped[n]
            left -= 1
            if left <= 0:
                del self.stopped[n]
                changed = True
                continue
            self.stopped[n] = (item, left)
            b = getattr(self.rows.get(n), "_undo_btn", None)
            if b is not None:
                try:
                    b.configure(text=f"დაბრუნება ({left})")
                except tk.TclError:
                    pass
        if changed:
            self.refresh()
            if not self.app.round2.items() and not self.stopped:
                self.after(900, self.close)           # ბოლო ჩანაწერიც მოიხსნა — ფანჯარა რბილად იხურება
        self.after(1000, self._tick)

    def _check_now(self):
        self.app.round2.check(force=True)
        self.refresh()

    # ------------------------------------------------ დახურვა
    def _outside(self, e):
        try:
            w = e.widget
            if not self.winfo_exists():
                return
            if isinstance(w, str) or w.winfo_toplevel() is self:
                return
            a = self.anchor
            while w is not None:                         # ღილაკზე დაწკაპუნებას თავად ღილაკი ამუშავებს (toggle)
                if w is a:
                    return
                w = w.master
        except (tk.TclError, AttributeError, KeyError):
            return
        self.close()

    def _focus_lost(self):
        try:
            if getattr(self, "_closing", False) or not self.winfo_exists():
                return
            f = self.focus_get()
            if f is not None and f.winfo_toplevel() is self:
                return
            # ღილაკზე დაწკაპუნება (toggle) — თვითონ დახურავს; აქ მხოლოდ დანარჩენი შემთხვევები
            a = self.anchor
            px, py = self.winfo_pointerxy()
            if a.winfo_rootx() <= px < a.winfo_rootx() + a.winfo_width() and \
                    a.winfo_rooty() <= py < a.winfo_rooty() + a.winfo_height():
                return
        except (tk.TclError, KeyError, AttributeError):
            pass
        self.close()

    def close(self):
        if getattr(self, "_closing", False):
            return
        self._closing = True
        try:
            # bind_all-ის ჩვენი ბმული — მხოლოდ ჩვენი (სხვების ბმულები რჩება)
            _unbind(self.app, "all", "<Button-1>", self._click_id)
            _unbind(self.app, str(self.app), "<Configure>", self._conf_id)
        except Exception:
            pass
        for n in list(self.stopped):                    # დაბრუნების ვადა ჯერ არ გასულა — შეწყვეტა საბოლოოა
            self.stopped.pop(n, None)

        def kill():
            try:
                self.withdraw(); self.destroy()
            except Exception:
                pass
        try:
            fade_window(self, float(self.attributes("-alpha")), 0.0, 140, kill)
        except Exception:
            kill()
        try:
            self.app.send._r2_show()
        except Exception:
            pass


def _unbind(w, tag, seq, funcid):
    """ერთი კონკრეტული ბმულის მოხსნა (tkinter-ის unbind ყველას შლის)."""
    if not funcid:
        return
    script = w.tk.call("bind", tag, seq)
    keep = "\n".join(l for l in str(script).split("\n") if funcid not in l)
    w.tk.call("bind", tag, seq, keep)
    try:
        w.deletecommand(funcid)
    except tk.TclError:
        pass


def _safe(fn):
    try:
        fn()
    except Exception:
        pass


class SendView(tk.Frame):
    """წერილი განმცხადებელს — ხელმოწერილი ბრძანების გაგზავნა (ბრძანება წერილის დანართია).
    ყველა მონაცემი ბრძანების PDF-იდან აიღება; თავფურცელი — არასავალდებულო, დასადასტურებლად."""

    def __init__(self, app):
        super().__init__(app, bg=BG)
        self.app = A = app
        self.q = queue.Queue()
        self.files, self.result = [], None
        self.gen, self._after, self._busy = 0, None, 0
        self._filling = False
        f = A.f
        # ---------- header
        head = tk.Frame(self, bg=NAVY); head.pack(fill="x")
        A._btn(head, "⌂  მთავარი", A.show_home, bg="#2C4D78", active="#36598A", padx=12, pady=6).pack(side="left", padx=(14, 0), pady=12)
        A._stage_head(head, "send")
        self._nc_btn = A._btn(head, "ახალი ქეისი", self.new_case, bg="#2C4D78", active="#36598A", padx=12, pady=6, icon="reset")
        self._nc_btn.pack(side="right", padx=(6, 18), pady=12)
        mb = A._menubtn(head, "წერილის შაბლონი  ▾", padx=12, pady=6, icon="template")
        A.template_menu(mb, ["send"]); mb.pack(side="right", pady=12)
        # ---------- bottom
        bot = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=BORDER); bot.pack(side="bottom", fill="x")
        self.status = A._status_label(bot, "ჩააგდეთ ხელმოწერილი ბრძანება (PDF).")
        # მეორე წრის მოლოდინში მყოფი განცხადებები (იხ. Round2) — ღილაკი ქვედა ზოლის მარცხნივ; დაჭერით
        # იშლება პატარა ფანჯარა (R2Popup): განცხადებების სია, თითოეულზე „შეწყვეტა“, „ახლავე შემოწმება“.
        # v38: ადრე აქ წარწერა იყო, რომელიც სტატუსის წინ იდებოდა (pack before=status). v36-ში სტატუსი ზოლიდან
        # მოიხსნა — ამის გამო წარწერის ჩადებაც ჩუმად ვარდებოდა და ფუნქცია ეკრანიდან გაქრა.
        # v39: docflow-ის დრო — რამდენ ხანში მოამზადა პროგრამამ docflow ღილაკის დაჭერიდან. ადგილი დაჯავშნულია
        # (ზოლის მარცხენა კიდე), ამიტომ გამოჩენა/განახლება სხვა ღილაკებს არ ძრავს
        self.tm_slot = tk.Frame(bot, bg=CARD, width=250, height=40)
        self.tm_slot.pack(side="left", padx=(14, 0)); self.tm_slot.pack_propagate(False)
        self.tm_lbl = tk.Label(self.tm_slot, text="", bg=CARD, fg=CARD, font=f["smallb"], padx=10, pady=4,
                               compound="left", anchor="w")
        self.tm_lbl.pack(side="left")
        self.tm_tip = Tooltip(self.tm_lbl)
        self._tm = None                   # {"t0": დაწყება, "state": "run"|"done"|"fail", "secs": …}
        self.r2_btn = A._btn(bot, "", self._r2_toggle, bg=CARD, active="#DCE6F6", fg=CARD, font=f["smallb"],
                             padx=12, pady=8, icon="clock")
        self.r2_tip = Tooltip(self.r2_btn)
        self.r2_tip.text = "ხელმოწერის მოლოდინში მყოფი განცხადებები"
        self._r2_pop = None
        A._btn(bot, "წერილის შექმნა", self.generate, bg=GREEN, active=GREEN_D, font=f["btn"], padx=26, pady=10).pack(side="right", padx=16, pady=10)
        self._df_busy = False
        self.df_btn = A._btn(bot, "docflow-ში მომზადება", self.docflow, bg=BLUE, active=BLUE_D, font=f["btn"], padx=20, pady=10,
                             icon="upload")
        self.df_btn.pack(side="right", padx=(16, 0), pady=10)
        # მზადაა-მდგომარეობაში ჩნდება: docflow-ის ხელახლა მომზადება (ძირითადი ღილაკი მაშინ „ნახვაა“)
        self.df_again = A._btn(bot, "↻", self._docflow_again, bg="#2C4D78", active="#36598A", font=f["btn"], padx=10, pady=10)
        Tooltip(self.df_again).text = ("docflow-ში თავიდან მომზადება: Chrome ითიშება და თავიდან ირთვება\n"
                                       "(იგივე, რაც პროგრამის დახურვა და ხელახლა გახსნა)")
        self._df_ready = None          # (განცხადების ნომერი) — docflow მზადაა, Chrome ეკრანს მიღმაა
        self._df_profile = None
        self._df_watching = False
        Tooltip(self.df_btn).text = ("ხსნის docflow-ს ცალკე Chrome-ის ფანჯარაში, პოულობს განცხადებას, ირჩევს „თანხმობას“,\n"
                             "კომენტარში წერს წერილის ტექსტს და ურთავს ხელმოწერილ ბრძანებას.\n"
                             "გაგზავნას პროგრამა არ აკეთებს — შეამოწმეთ და „დაფიქსირება“ თავად დააჭირეთ.")
        # ---------- body
        body = tk.Frame(self, bg=BG); body.pack(fill="both", expand=True, padx=14, pady=12)
        left = tk.Frame(body, bg=BG, width=350); left.pack(side="left", fill="y"); left.pack_propagate(False)
        c, b, _ = A._card(left, "დოკუმენტები", SEND_COLOR); c.pack(fill="both", expand=True)
        self.drop = tk.Label(b, text=drop_text("ხელმოწერილი ბრძანება, თავფურცელი"),
                             bg="#FBEAF1", fg=SEND_COLOR, font=f["base"], cursor="hand2", wraplength=290,
                             highlightthickness=2, highlightbackground="#EBB3CB", pady=16)
        self.drop.pack(fill="x", pady=(6, 8))
        self.drop.bind("<Button-1>", lambda e: self.pick())
        self.flist = tk.Frame(b, bg=CARD); self.flist.pack(fill="both", expand=True)
        self.docs_foot = DocsFooter(b, A, lambda: [f["path"] for f in self.files], SEND_COLOR)
        self.docs_foot.pack(fill="x")
        if TkinterDnD:
            for w in (self.drop, self.flist, left):
                try:
                    w.drop_target_register(DND_FILES); w.dnd_bind("<<Drop>>", lambda ev: self.add(A.tk.splitlist(ev.data)))
                except Exception:
                    pass
        self.state = tk.Label(b, text="", bg=CARD, fg=MUTED, font=f["small"], anchor="w")   # (v36: არ ჩანს)

        right = tk.Frame(body, bg=BG); right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.canvas = cv = ScrollArea(right, BG); cv.pack(fill="both", expand=True)
        A.scrollables.append(cv)
        F = cv.inner
        F.columnconfigure(0, weight=1, uniform="s"); F.columnconfigure(1, weight=1, uniform="s")
        self.banner = A._banner(right, cv)
        self.vars, self.entries, self.chips, self.tips = {}, {}, {}, {}
        for col, key in enumerate(("order", "app")):
            title, color, fields = SEND_FIELDS[key]
            c, b, _ = A._card(F, title, color)
            c.grid(row=1, column=col, sticky="nsew", padx=(0, 5) if col == 0 else (5, 0), pady=(0, 10))
            for k, label, width in fields:
                tk.Label(b, text=label, bg=CARD, fg=MUTED, font=f["small"]).pack(anchor="w", pady=(8, 1))
                row = tk.Frame(b, bg=CARD); row.pack(fill="x")
                v = tk.StringVar()
                e = tk.Entry(row, textvariable=v, width=width, font=f["entry"], relief="flat", bd=0,
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
                e.pack(side="left", ipady=4, padx=(0, 8))
                chip = tk.Label(row, text="", font=f["smallb"], padx=7, pady=2, bg=CARD); chip.pack(side="left")
                self.tips[k] = Tooltip(chip)
                v.trace_add("write", lambda *a, kk=k: self._edited(kk))
                A.hist[str(v)] = History(v)
                self.vars[k], self.entries[k], self.chips[k] = v, e, chip
            if key == "app":
                tk.Label(b, text="სხვა განცხადებები  (თარიღი ; ნომერი — თითო ხაზზე)",
                         bg=CARD, fg=MUTED, font=f["small"], wraplength=420, justify="left").pack(anchor="w", pady=(10, 1))
                self.more = tk.Text(b, height=3, width=34, font=f["entry"], relief="flat", highlightthickness=1, padx=6, pady=4,
                                    highlightbackground=BORDER, highlightcolor=BLUE, undo=True, wrap="none")
                self.more.pack(anchor="w")
                self.more.bind("<<Modified>>", self._more_mod)
        # ადრესატი — ბრძანებიდან (ინფორმაციისთვის: წერილის რეგისტრაციისას ადრესატად მიეთითება)
        c, b, _ = A._card(F, "ადრესატი", "#D9822B")
        c.grid(row=2, column=0, columnspan=2, sticky="we", pady=(0, 10))
        self.addressee = tk.Label(b, text="—", bg=CARD, fg=TEXT, font=f["base"], anchor="w", justify="left", wraplength=900)
        self.addressee.pack(fill="x", pady=(6, 0))
        # გადახედვა
        c, b, _ = A._card(F, "წერილის ტექსტი", NAVY)
        c.grid(row=3, column=0, columnspan=2, sticky="we", pady=(0, 10))
        self.preview = tk.Label(b, text="", bg="#F2F6FD", fg=NAVY, wraplength=900, justify="left", anchor="w",
                                font=f["base"], padx=10, pady=8)
        self.preview.pack(fill="x", pady=(6, 0))
        self.extra = {}
        self.clear_fields()
        self.after(150, self._poll)

    # ---------------------------------------------------------------- მეორე წრე (იხ. Round2)
    R2_BG, R2_FG = "#EAF1FD", BLUE

    def _r2_show(self):
        """ღილაკი ჩანს მხოლოდ მაშინ, როცა სიაში რამე არის; გამოჩენა/გაქრობა — რბილად (ფერით).
        ზოლის მარცხენა ნაწილი სხვა არაფერს უკავია, ამიტომ ღილაკის გაჩენა სხვა ელემენტებს არ აძრავებს."""
        items = self.app.round2.items() if hasattr(self.app, "round2") else []
        b = self.r2_btn
        pop = self._r2_pop if (self._r2_pop is not None and self._r2_pop.winfo_exists()) else None
        if pop is not None:
            pop.refresh()
        if not items and pop is not None and pop.stopped and not getattr(pop, "_closing", False):
            return               # „დაბრუნება“ ჯერ შესაძლებელია — ღილაკი (ფანჯრის საყრდენი) რჩება
        if not items:
            if b.winfo_manager() and not getattr(b, "_going", False):
                b._going = True

                def gone():
                    b._going = False
                    if not (self.app.round2.items() if hasattr(self.app, "round2") else []):
                        b.pack_forget()
                animate(b, {"bg": CARD, "fg": CARD}, 300, done=gone)
            return
        b._going = False
        b.configure(text=f"ხელმოწერის მოლოდინი  ·  {len(items)}")
        if not b.winfo_manager():
            b.configure(bg=CARD, fg=CARD)
            b.pack(side="left", padx=(8, 0), pady=10)
        animate(b, {"bg": self.R2_BG, "fg": self.R2_FG}, 360)

    # ---------------------------------------------------------------- docflow-ის დრო (v39)
    TM_RUN = ("#EEF3FB", BLUE)
    TM_OK = ("#E8F6EE", "#1E7A45")
    TM_FAIL = ("#FDECEC", "#B42318")

    @staticmethod
    def _fmt_secs(sec):
        sec = int(round(sec))
        if sec < 60:
            return f"{sec} წამში"
        return f"{sec // 60} წთ {sec % 60:02d} წმ-ში"

    def _tm_start(self):
        self._tm = {"t0": time.perf_counter(), "state": "run"}
        bg, fg = self.TM_RUN
        self.tm_lbl.configure(image=icons.icon(self.app, "timer", 16, fg))
        self._tm_paint()
        animate(self.tm_lbl, {"bg": bg, "fg": fg}, 360)
        self.tm_tip.text = "docflow-ის მომზადება მიმდინარეობს — დრო ითვლება ღილაკზე დაჭერიდან"
        self.after(1000, self._tm_tick)

    def _tm_tick(self):
        if not self._tm or self._tm["state"] != "run":
            return
        self._tm_paint()
        self.after(1000, self._tm_tick)

    def _tm_paint(self):
        t = self._tm
        if not t:
            return
        sec = (t.get("secs") if t["state"] != "run" else time.perf_counter() - t["t0"]) or 0
        if t["state"] == "run":
            txt = f"მზადდება  ·  {int(sec) // 60}:{int(sec) % 60:02d}"
        elif t["state"] == "done":
            txt = f"მზადაა  ·  {self._fmt_secs(sec)}"
        else:
            txt = f"შეწყდა  ·  {self._fmt_secs(sec)}"
        self.tm_lbl.configure(text="  " + txt)

    def _tm_stop(self, ok):
        t = self._tm
        if not t or t["state"] != "run":
            return
        t["secs"] = time.perf_counter() - t["t0"]
        t["state"] = "done" if ok else "fail"
        bg, fg = self.TM_OK if ok else self.TM_FAIL
        self.tm_lbl.configure(image=icons.icon(self.app, "check" if ok else "x", 16, fg))
        self._tm_paint()
        animate(self.tm_lbl, {"bg": bg, "fg": fg}, 420)
        self.tm_tip.text = (f"docflow-ში მომზადებას დასჭირდა {self._fmt_secs(t['secs'])[:-2]}\n"
                            "(„docflow-ში მომზადება“ ღილაკზე დაჭერიდან)") if ok else "docflow-ის მომზადება ვერ დასრულდა"

    def _tm_hide(self):
        if not self._tm:
            return
        self._tm = None
        animate(self.tm_lbl, {"bg": CARD, "fg": CARD}, 300,
                done=lambda: self.tm_lbl.configure(image="", text="") if not self._tm else None)

    def _r2_toggle(self):
        p = self._r2_pop
        if p is not None and p.winfo_exists():
            p.close()
        else:
            self.r2_tip.hide()                   # მინიშნება ფანჯარას არ უნდა ფარავდეს
            self._r2_pop = R2Popup(self.app, self.r2_btn)

    # ---------------------------------------------------------------- infra
    def run(self, job, priority=1):
        self._busy += 1
        def wrap():
            try:
                job(self.q.put)
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self.q.put(lambda: setattr(self, "_busy", self._busy - 1))
        self.app.worker.submit(wrap, priority)

    def _poll(self):
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ---------------------------------------------------------------- ფაილები
    def pick(self):
        A = self.app
        init = A.settings.get("last_in") or os.path.expanduser("~")
        paths = filedialog.askopenfilenames(title="ხელმოწერილი ბრძანება", initialdir=init,
                                            filetypes=[("PDF / DjVu", "*.pdf *.PDF *.djvu *.DJVU *.djv"), ("ყველა ფაილი", "*.*")])
        if paths:
            A.settings["last_in"] = os.path.dirname(paths[0]); ud.save_settings(A.settings)
            self.add(paths)

    def add(self, paths):
        have = {path_key(ud.original_of(x["path"])) for x in self.files}
        new = []
        for p in expand_paths(paths):
            if path_key(p) not in have:
                have.add(path_key(p)); new.append(p)
        if not new:
            return
        self._df_reset()
        self.state.configure(text="ფაილების ამოცნობა…")
        for p in new:
            self._row(p, "pending")
            def job(put, p=p):
                try:
                    k = engine.classify_path(p)
                except Exception:
                    k = "other"
                put(lambda: self._kind_ready(p, k))
            self.run(job, priority=0)

    def _row(self, p, k):
        A = self.app
        row = tk.Frame(self.flist, bg=CARD); row.pack(fill="x", pady=2)
        rec = {"path": p, "kind": k, "row": row}
        A._reg_row(p, row)
        badge = A._menubtn(row, "", font=A.f["tiny"], width=13, padx=6, pady=3)
        m = PopMenu(badge)
        for kk, nm in engine.KINDS.items():
            m.add_command(label=nm, command=lambda r=rec, kk=kk: self._set_kind(r, kk, reprocess=True),
                              icon="dot", color=KIND_COLOR.get(kk, MUTED))
        badge.configure(menu=m); badge.pack(side="left"); rec["badge"] = badge
        A._pages_btn(row, lambda: self.schedule(300), rec, self)
        name = os.path.basename(p)
        lbl = tk.Label(row, text=" " + (name if len(name) <= 24 else name[:22] + "…"), bg=CARD, fg=TEXT, font=A.f["small"], anchor="w")
        lbl.pack(side="left", fill="x", expand=True); A._name_tip(rec, lbl)
        for w_ in (row, lbl):
            w_.bind("<Double-Button-1>", lambda e, r=rec: open_file(r["path"]))
        x = tk.Label(row, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=A.f["base"])
        x.pack(side="right"); on_click(x, lambda e, r=rec: self._remove(r))
        self.files.append(rec)
        self._set_kind(rec, k)
        A.update_idletasks()

    def _kind_ready(self, p, k):
        for rec in self.files:
            if rec["path"] == p and rec["kind"] == "pending":
                self._set_kind(rec, k)
        if k == "order":
            self._prewarm()
        self.schedule()

    def _refocus_app(self):
        """უხილავმა Chrome-მა ფოკუსი შეიძლება წაიღოს — ვაბრუნებთ პროგრამას (თუ ის ჩაკეცილი არ არის)."""
        A = self.app
        try:
            if A.state() == "iconic":
                return
            if ud.IS_WIN and not self._chrome_has_focus():
                # v43: ფოკუსი Chrome-ს არ წაუღია (მომხმარებელი სხვა პროგრამაშია ან უკვე ჩვენთანაა) — არაფერს ვაკეთებთ.
                # ადრე ყოველ ფონურ შემოწმებაზე (90 წმ) ვცდილობდით ფანჯრის წინ წამოწევას; სხვა პროგრამაში მომუშავე
                # მომხმარებლისგან Windows ფოკუსს არ გვაძლევს და სანაცვლოდ დავალებების ზოლში ხატულას აციმციმებს —
                # ხატულა ყვითლად ციმციმებდა, თუმცა ბრძანება ხელმოუწერელი იყო.
                return
            A.focus_force()
            if ud.IS_WIN:
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(int(A.wm_frame(), 16))
        except Exception:
            pass

    def _chrome_has_focus(self):
        """ფოკუსი Chrome-მა წაიღო? (წინა პლანზე docflow-ის Chrome-ია, ან — მისი დამალვის შემდეგ — არაფერი)"""
        try:
            import ctypes
            import docflow
            from ctypes import wintypes
            u = ctypes.windll.user32
            fg = u.GetForegroundWindow()
            if not fg:
                return True                      # Chrome-ის დამალვის შემდეგ წინა პლანი ცარიელია — ჩვენ ვიბრუნებთ
            buf = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(fg, buf, 64)
            if buf.value in ("Progman", "WorkerW"):  # სამუშაო მაგიდა — იგივე
                return True
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(fg, ctypes.byref(pid))
            cpid = docflow._read_pid(os.path.join(ud.DATA_DIR, "docflow_chrome"))
            return bool(cpid) and int(pid.value) == int(cpid)
        except Exception:
            return False

    def _prewarm(self, number=None):
        """ხელმოწერილი ბრძანება ჩაგდებულია → docflow-ს წინასწარ, ჩუმად ვამზადებთ (Chrome უხილავად
        იხსნება და შედის), რომ „docflow-ში მომზადება“ რამდენიმე წამში დასრულდეს. მომხმარებელი ამას
        ვერ ამჩნევს: არც ფანჯარა, არც taskbar-ის ხატულა, არც შეტყობინება. გამორთვა: settings.json-ში
        "docflow_prewarm": false."""
        if not ud.IS_WIN or self._df_busy or self.app.settings.get("docflow_prewarm", True) is False:
            return
        A = self.app
        if number:
            A._df_want = number                  # ველების შევსების შემდეგ: განცხადებაც წინასწარ მოიძებნოს
        if getattr(A, "_df_warming", False):
            return                               # მიმდინარე მომზადება დასრულებისას ამ ნომერსაც მოძებნის
        want = getattr(A, "_df_want", None)
        if want and want == getattr(A, "_df_searched", None) and time.time() - getattr(A, "_df_warm_at", 0) < 120:
            return
        if not want and time.time() - getattr(A, "_df_warm_at", 0) < 120:
            return
        import docflow
        prof = os.path.join(ud.DATA_DIR, "docflow_chrome")
        self._df_profile = prof
        A._df_warming = True

        def run():
            ok = False
            try:
                for _ in range(2):               # ამასობაში ნომერი გამოჩნდა/შეიცვალა → კიდევ ერთხელ (მხოლოდ ძებნა)
                    num = getattr(A, "_df_want", None)
                    ok = docflow.prewarm(prof, refocus=lambda: self.q.put(self._refocus_app), number=num)
                    if ok and num:
                        A._df_searched = num
                    if not ok or getattr(A, "_df_want", None) == num or self._df_busy:
                        break
            except Exception:
                log_error(traceback.format_exc())
            finally:
                A._df_warming = False
                if ok:
                    A._df_warm_at = time.time()
        threading.Thread(target=run, daemon=True).start()

    def _set_kind(self, rec, k, reprocess=False):
        rec["kind"] = k
        rec["badge"].configure(text=SHORT_KIND[k] + " ▾", bg=KIND_COLOR[k], activebackground=KIND_COLOR[k])
        if reprocess:
            self.schedule()

    def _remove(self, rec):
        rec["row"].destroy()
        self.files = [x for x in self.files if x is not rec]
        self._df_reset()
        self.schedule()

    def new_case(self):
        snap = {"files": [(f["path"], f["kind"]) for f in self.files],
                "manual": {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"},
                "more": self.more.get("1.0", "end").strip() if getattr(self, "_more_manual", False) else None}
        self.app._smooth_clear(self, lambda: (self._new_case(), self.app._offer_undo(self, snap)))

    def _restore_case(self, snap):
        self._new_case()
        self._restore_manual = dict(snap["manual"])
        if snap["more"] is not None:
            self._restore_more = snap["more"]
        for p, k in snap["files"]:
            self._row(p, k)
        self.schedule(150)

    def _new_case(self):
        self._df_reset()
        if self._tm and self._tm.get("state") != "run":
            self._tm_hide()                      # ახალ ქეისზე ძველი დრო აღარ ეკუთვნის
        self.gen += 1
        if self._after:
            self.app.after_cancel(self._after); self._after = None
        for rec in self.files:
            rec["row"].destroy()
        self.files, self.result, self.extra = [], None, {}
        self.clear_fields()
        self.status.configure(text="ახალი ქეისი — ჩააგდეთ ხელმოწერილი ბრძანება.")

    # ---------------------------------------------------------------- დამუშავება
    def schedule(self, delay=900):
        if self._after:
            self.app.after_cancel(self._after)
        self.gen += 1
        self._after = None
        if any(x["kind"] == "pending" for x in self.files):
            return
        self.state.configure(text="⏳ დამუშავება იწყება…")
        self._after = self.app.after(delay, self.process)

    def process(self):
        self._after = None
        if not self.files:
            self.result = None; self.extra = {}; self.clear_fields(); self.state.configure(text=""); return
        gen = self.gen
        paths = [x["path"] for x in self.files]
        kinds = {x["path"]: x["kind"] for x in self.files}

        def job(put):
            if gen != self.gen:
                return
            put(lambda: self.state.configure(text="⏳ მუშავდება…"))
            try:
                fld, extra = engine.process_send(paths, kinds, log=lambda m: put(lambda m=m: self.state.configure(text="⏳ " + m[:50])))
                put(lambda: self.fill(fld, extra) if gen == self.gen else None)
            except Exception:
                tb = traceback.format_exc(); log_error(tb)
                put(lambda: (self.state.configure(text="✖ შეცდომა"), messagebox.showerror("შეცდომა", tb[-800:])))
        self.run(job)

    def clear_fields(self):
        self._filling = True
        for k, v in self.vars.items():
            v.set(""); self._status(k, "empty", "")
        self.more.delete("1.0", "end"); self.more.edit_modified(False)
        self._more_manual = False
        self._filling = False
        for v in self.vars.values():
            self.app.hist[str(v)].reset()
        self.addressee.configure(text="—")
        self.banner.hide()
        self._preview()

    def fill(self, fld, extra):
        self.result, self.extra = fld, extra
        manual = {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"}
        manual.update(self.__dict__.pop("_restore_manual", None) or {})   # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        more_manual = self.more.get("1.0", "end").strip() if getattr(self, "_more_manual", False) else None
        if more_manual is None:
            more_manual = self.__dict__.pop("_restore_more", None)
        self._filling = True
        for k in self.vars:
            fv = fld[k]
            self.vars[k].set(fix_symbols(fv.best() or ""))
            tip = "\n".join(f"{s}:  {v}" for v, s in fv.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._status(k, fv.status(), tip, len(fv.cands))
        self.more.delete("1.0", "end")
        self.more.insert("1.0", "\n".join(f"{d} ; {q}" for d, q in extra.get("apps", [])[1:]))
        self.more.edit_modified(False)
        self._filling = False
        for k, val in manual.items():                      # ხელით შეცვლილი ველი არ იკარგება
            self._filling = True; self.vars[k].set(val); self._filling = False
            self._status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        if more_manual is not None:
            self.more.delete("1.0", "end"); self.more.insert("1.0", more_manual); self.more.edit_modified(False)
            self._more_manual = True
        for v in self.vars.values():
            self.app.hist[str(v)].reset()
        ap = extra.get("applicant")
        code = extra.get("code")
        self.addressee.configure(text=(ap or "ბრძანებაში ვერ ვიპოვე — ადრესატი მიუთითეთ რეგისტრაციისას.")
                                 + (f"\nქონება: ს.კ.: {code}" if code else ""))
        w = extra.get("warnings", [])
        if w:
            self.banner.show("⚠  " + "\n⚠  ".join(w))
        else:
            self.banner.hide()
        self.state.configure(text="✔ დამუშავდა" if any(x["kind"] == "order" for x in self.files) else "⚠ ბრძანება ვერ მოიძებნა")
        self.status.configure(text="გადახედეთ ველებს და დააჭირეთ „წერილის შექმნა“.")
        self._preview()
        num = render.num(self.vars["qn"].get()).replace(" ", "")
        if num and any(x["kind"] == "order" for x in self.files):
            self._prewarm(num)                   # docflow-ში განცხადება ფონურად წინასწარ მოიძებნოს

    def _status(self, k, st, tip, n=0):
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": "✎ ხელით", "empty": ""}[st]
        status_anim(self.entries[k], self.chips[k], st, txt)
        self.tips[k].text = tip

    def _edited(self, k):
        if not self._filling:
            self._status(k, "manual", "შეცვლილია ხელით")
        self._preview()

    def _more_mod(self, _e=None):
        if self.more.edit_modified():
            if not self._filling:
                self._more_manual = True
            self.more.edit_modified(False)
            self._preview()

    # ---------------------------------------------------------------- მნიშვნელობები / გადახედვა
    def apps(self):
        """[(თარიღი, QN)] — პირველი ძირითადი ველებიდან, დანარჩენი „სხვა განცხადებებიდან“."""
        out = [(self.vars["cover_date"].get().strip(), self.vars["qn"].get().strip())]
        for line in self.more.get("1.0", "end").splitlines():
            if not line.strip():
                continue
            parts = [x.strip() for x in re.split(r"[;,\t]", line, maxsplit=1)]
            if len(parts) == 1:
                m = engine.APP_NUM_RE.search(line)
                parts = [line.replace(m.group(0), "").strip(), m.group(0)] if m else [line.strip(), ""]
            d, q = parts[0], parts[1]
            if parse_date(q) and not parse_date(d):          # „QN… ; თარიღი“ — შებრუნებული რიგი
                d, q = q, d
            out.append((d, q))
        return out

    def values(self):
        return {"apps": self.apps(), "order_date": self.vars["order_date"].get(), "order_num": self.vars["order_num"].get()}

    def _preview(self):
        try:
            c = render.build_send_context(self.values())
        except Exception:
            return
        others = c["სხვა_განცხადებები"]
        apps = f"{c['განცხადების_თარიღი'] or '…'} №{c['განცხადების_ნომერი'] or '…'}"
        for i, g in enumerate(others):
            apps += (" და " if i == len(others) - 1 else ", ") + f"{g['თარიღი']} №{g['ნომერი']}"
        word = "განცხადებების" if others else "განცხადების"
        self.preview.configure(text=f"თქვენი {apps} {word} შესაბამისად, გიგზავნით ქალაქ თბილისის მუნიციპალიტეტის სსიპ - "
                                    f"ქონების მართვის სააგენტოს {c['ბრძანების_თარიღი'] or '…'} №{c['ბრძანების_ნომერი'] or '…'} ბრძანებას.")

    # ---------------------------------------------------------------- შექმნა
    def validate(self, v):
        probs = []
        od = parse_date(v["order_date"])
        if not od:
            probs.append("ბრძანების თარიღი ცარიელია ან არასწორია")
        on = render.num(v["order_num"])
        if not on:
            probs.append("ბრძანების ნომერი ცარიელია")
        elif not re.fullmatch(r"[ა-ჰ]\s*\d{1,3}\s*\.\s*\d{5,}", on):
            probs.append(f"ბრძანების ნომერი „{on}“ უჩვეულო ფორმატისაა (მოსალოდნელია მაგ. ბ61.01263234)")
        for i, (d, q) in enumerate(v["apps"], 1):
            nm = "განცხადების" if i == 1 else f"{georgian.ordinal(i)} განცხადების"
            if not parse_date(d):
                probs.append(f"{nm} თარიღი ცარიელია ან არასწორია")
            elif od and parse_date(d) > od:
                probs.append(f"{nm} თარიღი ბრძანების თარიღზე გვიანია — გადაამოწმეთ")
            qq = render.num(q).replace(" ", "")
            if not qq or engine.app_num(qq) != qq:
                probs.append(f"{nm} ნომერი ცარიელია ან უჩვეულო ფორმატისაა (მოსალოდნელია QN… ან …-61)")
        return probs

    def generate(self):
        if self._busy or self._after or any(x["kind"] == "pending" for x in self.files):
            messagebox.showinfo("წერილი", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        v = self.values()
        probs = self.validate(v)
        if probs and not messagebox.askyesno("გადაამოწმეთ", "ყურადღება:\n\n• " + "\n• ".join(probs) + "\n\nმაინც შევქმნა წერილი?"):
            return
        code = self.extra.get("code") or render.num(v["order_num"]) or "ბრძანება"
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"წერილი განმცხადებელს - {code}")
        path = filedialog.asksaveasfilename(title="წერილის შენახვა", initialdir=self._out_dir(), initialfile=safe + ".docx",
                                            defaultextension=".docx", filetypes=[("Word", "*.docx")])
        if not path:
            return
        A = self.app
        A.settings["send_out_dir"] = os.path.dirname(path); ud.save_settings(A.settings)
        try:
            render.render_send(ud.user_tpl("send"), path, v)
        except render.TemplateError as e:
            messagebox.showerror("შაბლონის შეცდომა", "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია.\n\n"
                                 f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი.")
            return
        except PermissionError:
            messagebox.showerror("შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            messagebox.showerror("შეცდომა", traceback.format_exc()[-800:])
            return
        self.status.configure(text="✔ შენახულია: " + path + "   ·   დანართად დაურთეთ ხელმოწერილი ბრძანება.")
        ud.open_path(path)

    # ---------------------------------------------------------------- docflow
    def docflow(self, fresh=False):
        """docflow-ში მომზადება: რეზოლუცია „თანხმობა“ + კომენტარი (წერილის ტექსტი) + ბრძანება ფაილად.
        საბოლოო გაგზავნა („დაფიქსირება“) — მხოლოდ მომხმარებლის ხელით (იხ. docflow.py).
        fresh — Chrome ჯერ ითიშება და თავიდან ირთვება (იგივე, რაც პროგრამის დახურვა-გახსნა)."""
        if self._df_busy:
            messagebox.showinfo("docflow", "docflow-ის მომზადება უკვე მიმდინარეობს — მოიცადეთ.")
            return
        if getattr(self.app, "round2", None) and self.app.round2.busy:
            messagebox.showinfo("docflow", "ახლა მეორე წრე მზადდება (უფროსმა ხელი მოაწერა) — მოიცადეთ რამდენიმე წამი.")
            return
        if self._df_ready:                      # უკვე მზადაა → ღილაკი Chrome-ს აჩენს (ხელახლა არ ავსებს)
            self._df_show()
            return
        if self._busy or self._after or any(x["kind"] == "pending" for x in self.files):
            messagebox.showinfo("docflow", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        order = next((x["path"] for x in self.files if x["kind"] == "order"), None)
        if not order:
            messagebox.showwarning("docflow", "ხელმოწერილი ბრძანება (PDF) არ არის ჩაგდებული — ის კომენტარის ფაილად უნდა დაერთოს.")
            return
        if not order.lower().endswith(".pdf"):
            if not messagebox.askyesno("docflow", f"ბრძანების ფაილი PDF არ არის:\n{os.path.basename(order)}\n\nმაინც დავურთო?"):
                return
        v = self.values()
        probs = self.validate(v)
        number = render.num(v["apps"][0][1]).replace(" ", "")
        if not number:
            messagebox.showwarning("docflow", "განცხადების ნომერი ცარიელია — docflow-ში ძებნა მის მიხედვით ხდება.")
            return
        try:
            text = render.send_text(ud.user_tpl("send"), v)
        except render.TemplateError as e:
            messagebox.showerror("შაბლონის შეცდომა", f"წერილის შაბლონი დაზიანებულია:\n\n{e}")
            return
        msg = (f"docflow-ში მოვამზადებ განცხადებას {number}:\n\n"
               f"•  რეზოლუცია: „თანხმობა“\n•  კომენტარი — წერილის ტექსტი:\n     „{text[:300]}{'…' if len(text) > 300 else ''}“\n"
               f"•  კომენტარის ფაილი: {os.path.basename(order)}\n\n")
        if len(v["apps"]) > 1:
            msg += f"⚠ წერილში {len(v['apps'])} განცხადებაა — docflow-ში ვავსებ მხოლოდ პირველს ({number}).\n\n"
        if probs:
            msg += "ყურადღება:\n•  " + "\n•  ".join(probs) + "\n\n"
        msg += ("ბრძანების ფაილი docflow-ზე მაშინვე აიტვირთება, მაგრამ განმცხადებელს არაფერი გაეგზავნება, "
                "სანამ თქვენ თავად არ დააჭერთ „დაფიქსირებას“.\n\n")
        if self.app.round2.enabled():
            msg += ("მეორე წრე: დაფიქსირების შემდეგ პროგრამა თავად შეამოწმებს, მოაწერა თუ არა უფროსმა ხელი "
                    "(ყვითელი სტრიქონი), და იგივეს მეორედ მოამზადებს — „დაფიქსირებას“ ისევ თქვენ დააჭერთ.\n\n")
        msg += (
                "Chrome ფონურად იმუშავებს — შეგიძლიათ პროგრამა ჩაკეცოთ. დასრულებისას შეგატყობინებთ "
                "და Chrome თავად გამოჩნდება.\n\nგავაგრძელო?")
        if not messagebox.askyesno("docflow-ში მომზადება", msg):
            return
        self._df_start(number, text, order, fresh)

    def _df_start(self, number, text, order, fresh=False):
        import docflow
        profile = os.path.join(ud.DATA_DIR, "docflow_chrome")
        self._df_profile = profile
        self._df_busy = True
        self._df_restart = False
        self.df_btn.configure(text="docflow…", icon="clock")
        if not fresh or not self._tm or self._tm.get("state") != "run":
            self._tm_start()                     # („თავიდან“ — დრო გრძელდება, ახლიდან არ იწყება)
        put = self.q.put
        win = DocflowProgress(self.app, number, docflow.STEPS)
        stop = threading.Event()
        win.on_stop = stop.set

        def restart():
            """„თავიდან“: მიმდინარე ცდა წყდება, Chrome ითიშება და მომზადება სუფთად იწყება — პროგრამის
            დახურვა-გახსნის გარეშე. Chrome მაშინვე ითიშება, ამიტომ ჩარჩენილი ნაბიჯიც მაშინვე წყდება."""
            if self._df_busy:
                self._df_restart = True
                stop.set()
                win.message("Chrome-ს თავიდან ვრთავ…")
                threading.Thread(target=lambda: docflow.restart_chrome(profile), daemon=True).start()
            else:
                win.destroy()
                self._df_start(number, text, order, fresh=True)
        win.on_restart = restart

        def job():
            try:
                rep = docflow.fill(profile, number, text, order,
                                   log=lambda m: put(lambda m=m: (win.message(m), self.status.configure(text="🌐 " + m.replace("LOGIN:", "")))),
                                   step=lambda i: put(lambda i=i: win.step(i)), stop=stop.is_set,
                                   refocus=lambda: put(win.refocus), fresh=fresh,
                                   attach=self.app.settings.get("docflow_attach", True) is not False)
                warn = " ".join(l for l in rep.splitlines() if l.startswith("⚠"))
                tm = next((l for l in rep.splitlines() if l.startswith("⏱")), "")
                put(lambda: (self.status.configure(text="✔ docflow მზადაა — შეამოწმეთ და „დაფიქსირება“ თავად დააჭირეთ." + (("  " + warn) if warn else "") + (("   " + tm) if tm else "")),
                             self._tm_stop(True),
                             self._df_set_ready(number),
                             self.app.round2.add(number, text, order),
                             win.done(rep, lambda: docflow.reveal(profile))))
            except docflow.DocflowError as e:
                if not self._df_restart:
                    put(lambda e=e: (self.status.configure(text="✖ docflow: " + str(e)[:120]), self._tm_stop(False),
                                     win.failed(str(e), lambda: docflow.reveal(profile))))
            except Exception:
                tb = traceback.format_exc(); log_error(tb)
                if not self._df_restart:
                    put(lambda: (self.status.configure(text="✖ docflow: შეცდომა"), self._tm_stop(False),
                                 win.failed("მოულოდნელი შეცდომა (დეტალები errors.log-ში):\n" + tb[-500:], lambda: docflow.reveal(profile))))
            finally:
                def after():
                    self._df_busy = False
                    self._df_button()
                    if self._df_restart:                 # „თავიდან“ — ახალი, სუფთა ცდა
                        self._df_restart = False
                        try:
                            win.destroy()
                        except tk.TclError:
                            pass
                        self._df_start(number, text, order, fresh=True)
                put(after)
        threading.Thread(target=job, daemon=True).start()
        if not self._df_watching:
            self._df_watching = True
            self.after(700, self._df_watch)

    def _df_button(self):
        """ძირითადი ღილაკი: მზადაა → „docflow-ის ნახვა“ (+ „↻“ ხელახლა), თორემ — „docflow-ში მომზადება“."""
        if self._df_busy:
            return
        if self._df_ready:
            self.df_btn.configure(text="docflow-ის ნახვა (მზადაა)", bg=GREEN, activebackground=GREEN_D, icon="open")
            self.df_again.pack(side="right", padx=(16, 0), pady=10, before=self.df_btn)
        else:
            self.df_btn.configure(text="docflow-ში მომზადება", bg=BLUE, activebackground=BLUE_D, icon="upload")
            self.df_again.pack_forget()

    def _df_set_ready(self, number):
        self._df_ready = number
        self._df_button()

    def _df_reset(self):
        """ქეისი შეიცვალა (ახალი/წაშლილი ფაილი, ახალი ქეისი) — „ნახვა“ აღარ შეესაბამება."""
        if self._df_ready:
            self._df_ready = None
            self._df_button()

    def _docflow_again(self):
        """„↻“: docflow-ში თავიდან მომზადება Chrome-ის გადატვირთვით (იგივე ეფექტი, რაც პროგრამის
        დახურვა-გახსნას ჰქონდა — ადრე ეს ღილაკი იმავე, შესაძლოა ჩარჩენილ Chrome-ში ავსებდა)."""
        self._df_ready = None
        self._df_button()
        self.docflow(fresh=True)

    def _df_show(self):
        """Chrome-ის ფანჯრის გამოჩენა (ეკრანს მიღმიდან) — ფონურ ნაკადში, რომ პროგრამა არ გაიყინოს."""
        import docflow
        prof = self._df_profile
        if not prof:
            return
        if ud.IS_WIN:
            try:
                import ctypes
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
        put = self.q.put

        def run():
            try:
                docflow.reveal(prof)
            except Exception as e:
                put(lambda e=e: (self._df_reset(), self.status.configure(
                    text=f"docflow-ის ფანჯარა დახურულია — „docflow-ში მომზადება“ თავიდან ავსებს. ({e})")))
        threading.Thread(target=run, daemon=True).start()

    def _df_watch(self):
        """ეკრანს მიღმა მყოფი Chrome-ის ხატულაზე (taskbar, Alt+Tab) დაჭერისას ფანჯარა უხილავად აქტიურდებოდა —
        ასეთ შემთხვევაში მას ავტომატურად ეკრანზე გადმოვიტანთ. მუშაობის დროს არა (მაშინ Chrome
        ფოკუსს თავად იღებს და პროგრამა მას უკან აბრუნებს)."""
        try:
            if ud.IS_WIN and not self._df_busy and self._df_profile:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                hwnd = u.GetForegroundWindow()
                r = wintypes.RECT()
                if hwnd and u.GetWindowRect(hwnd, ctypes.byref(r)) and r.left < -20000 and r.top < -20000:
                    if not getattr(self, "_df_revealing", False):
                        self._df_revealing = True
                        self._df_show()
                        self.after(3000, lambda: setattr(self, "_df_revealing", False))
        except Exception:
            pass
        self.after(600, self._df_watch)

    def _out_dir(self):
        """ბრძანების PDF-ის ქეისის საქაღალდე: თუ იქ არის „გაგზავნ…“/„განმცხადებ…“ ქვესაქაღალდე — ის,
        თორემ ბრძანების საქაღალდე; ბრძანების გარეშე — ბოლოს გამოყენებული/Documents."""
        order = next((x["path"] for x in self.files if x["kind"] == "order"), None)
        if order:
            odir = os.path.dirname(ud.original_of(order)); parent = os.path.dirname(odir)
            for base in (parent, odir):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if "გაგზავნ" in e or "განმცხადებ" in e:
                        return os.path.join(base, e)
            return odir
        return self.app.settings.get("send_out_dir") or os.path.join(os.path.expanduser("~"), "Documents")


SWAP_COLOR = BLUE
SWAP_GROUPS = {   # key: (სათაური, ფერი, [(ველი, წარწერა)])
    "contract": ("ხელშეკრულება", "#2E6BD9", [
        ("contract_date", "ხელშეკრულების (ბრძანების) თარიღი"),
        ("contract_num", "ხელშეკრულების (ბრძანების) ნომერი"),
        ("role", "მხარის სტატუსი  (მოიჯარედ…)")]),
    "app": ("განცხადება", "#7A4FD6", [
        ("cover_date", "განცხადების თარიღი"),
        ("qn", "განცხადების ნომერი  (QN… ან …-61)")]),
    "property": ("ქონება", "#0E9F8E", [
        ("code", "საკადასტრო კოდი"),
        ("address", "მისამართი  (ბრძანებაში ჩასაწერი ფორმით)")]),
    "cur": ("ამჟამინდელი მოსარგებლე", "#D9822B", [
        ("cur_name", "სახელი, გვარი / დასახელება"),
        ("cur_id", "პირადი ნომერი / საიდენტიფიკაციო კოდი")]),
    "new": ("მომავალი მოსარგებლე", "#1E7A45", [
        ("new_name", "სახელი, გვარი / დასახელება"),
        ("new_id", "პირადი ნომერი / საიდენტიფიკაციო კოდი")]),
}


class SwapView(tk.Frame):
    """ბრძანება — მხარის ჩანაცვლება (სარგებლობა): მოიჯარის (მოსარგებლის) შეცვლა ხელშეკრულებაში.
    წყაროები: ამონაწერი, განცხადების თავფურცელი (+ ხელნაწერი ფორმა), სკანირებული ხელშეკრულება (ადასტურებს).
    აგებულება — SendView-ს ნიმუშით (ერთი ობიექტი, ველები ბარათებში, სტატუსის ნიშნები)."""

    def __init__(self, app):
        super().__init__(app, bg=BG)
        self.app = A = app
        self.q = queue.Queue()
        self.files, self.result, self.extra = [], None, {}
        self.gen, self._after, self._busy = 0, None, 0
        self._filling = False
        f = A.f
        # ---------- header
        head = tk.Frame(self, bg=NAVY); head.pack(fill="x")
        A._btn(head, "⌂  მთავარი", A.show_home, bg="#2C4D78", active="#36598A", padx=12, pady=6).pack(side="left", padx=(14, 0), pady=12)
        A._stage_head(head, "swap")
        self._nc_btn = A._btn(head, "ახალი ქეისი", self.new_case, bg="#2C4D78", active="#36598A", padx=12, pady=6, icon="reset")
        self._nc_btn.pack(side="right", padx=(6, 18), pady=12)
        mb = A._menubtn(head, "ბრძანების შაბლონი  ▾", padx=12, pady=6, icon="template")
        A.template_menu(mb, ["swap"]); mb.pack(side="right", pady=12)
        # ---------- bottom
        bot = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=BORDER); bot.pack(side="bottom", fill="x")
        self.status = A._status_label(bot, "")
        A._btn(bot, "ბრძანების შექმნა", self.generate, bg=GREEN, active=GREEN_D, font=f["btn"], padx=26, pady=10).pack(side="right", padx=16, pady=10)
        # ---------- body
        body = tk.Frame(self, bg=BG); body.pack(fill="both", expand=True, padx=14, pady=12)
        left = tk.Frame(body, bg=BG, width=350); left.pack(side="left", fill="y"); left.pack_propagate(False)
        c, b, _ = A._card(left, "დოკუმენტები", SWAP_COLOR); c.pack(fill="both", expand=True)
        self.drop = tk.Label(b, text=drop_text("ამონაწერი, თავფურცელი, ხელშეკრულება"),
                             bg="#EAF1FD", fg=SWAP_COLOR, font=f["base"], cursor="hand2", wraplength=290,
                             highlightthickness=2, highlightbackground="#9DBCF0", pady=16)
        self.drop.pack(fill="x", pady=(6, 8))
        self.drop.bind("<Button-1>", lambda e: self.pick())
        self.flist = tk.Frame(b, bg=CARD); self.flist.pack(fill="both", expand=True)
        self.docs_foot = DocsFooter(b, A, lambda: [x["path"] for x in self.files], SWAP_COLOR)
        self.docs_foot.pack(fill="x")
        if TkinterDnD:
            for w in (self.drop, self.flist, left):
                try:
                    w.drop_target_register(DND_FILES); w.dnd_bind("<<Drop>>", lambda ev: self.add(A.tk.splitlist(ev.data)))
                except Exception:
                    pass
        self.state = tk.Label(b, text="", bg=CARD, fg=MUTED, font=f["small"], anchor="w")   # (არ ჩანს — როგორც სხვა ეკრანებზე)

        right = tk.Frame(body, bg=BG); right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.canvas = cv = ScrollArea(right, BG); cv.pack(fill="both", expand=True)
        A.scrollables.append(cv)
        F = cv.inner
        F.columnconfigure(0, weight=1, uniform="w"); F.columnconfigure(1, weight=1, uniform="w")
        self.banner = A._banner(right, cv)
        self.vars, self.entries, self.chips, self.tips = {}, {}, {}, {}
        g = self._group(F, "contract"); g.grid(row=1, column=0, sticky="nsew", padx=(0, 5), pady=(0, 10))
        g = self._group(F, "app"); g.grid(row=1, column=1, sticky="nsew", padx=(5, 0), pady=(0, 10))
        g = self._group(F, "property"); g.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(0, 10))
        g = self._group(F, "cur"); g.grid(row=3, column=0, sticky="nsew", padx=(0, 5), pady=(0, 10))
        g = self._group(F, "new"); g.grid(row=3, column=1, sticky="nsew", padx=(5, 0), pady=(0, 10))
        c, b, _ = A._card(F, "ბრძანების ტექსტი", NAVY)
        c.grid(row=4, column=0, columnspan=2, sticky="we", pady=(0, 10))
        self.preview = tk.Label(b, text="", bg="#F2F6FD", fg=NAVY, wraplength=900, justify="left", anchor="w",
                                font=f["base"], padx=10, pady=8)
        self.preview.pack(fill="x", pady=(6, 0))
        # გადახვევის არის სიგანეს მიჰყვება (ვიწრო ეკრანზე ტექსტი არ იჭრება)
        b.bind("<Configure>", lambda e: self.preview.configure(wraplength=max(300, e.width - 24)), add="+")
        self.clear_fields()
        self.after(150, self._poll)

    def _group(self, parent, key):
        A, f = self.app, self.app.f
        title, color, fields = SWAP_GROUPS[key]
        c, b, _ = A._card(parent, title, color)
        for k, label in fields:
            tk.Label(b, text=label, bg=CARD, fg=MUTED, font=f["small"]).pack(anchor="w", pady=(8, 1))
            row = tk.Frame(b, bg=CARD); row.pack(fill="x")
            v = tk.StringVar()
            if k == "role":
                e = ttk.Combobox(row, textvariable=v, width=FIELD_W, font=f["entry"], style="empty.TCombobox",
                                 values=list(dict.fromkeys(engine.USE_ROLES.values())))
            else:
                e = tk.Entry(row, textvariable=v, width=FIELD_W, font=f["entry"], relief="flat", bd=0,
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, fg=TEXT)
            chip = tk.Label(row, text="", font=f["smallb"], padx=7, pady=2, bg=CARD)
            if k == "address":                       # გრძელი ტექსტი — მთელ სიგანეზე; ლექსიკონის ხატულა სტატუსის მარჯვნივ
                A._lex_slot(row, self)
                chip.pack(side="right")
                e.pack(side="left", ipady=4, padx=(0, 8), fill="x", expand=True)
            else:
                e.pack(side="left", ipady=4, padx=(0, 8))
                chip.pack(side="left")
            self.tips[k] = Tooltip(chip)
            v.trace_add("write", lambda *a, kk=k: self._edited(kk))
            A.hist[str(v)] = History(v)
            self.vars[k], self.entries[k], self.chips[k] = v, e, chip
            if k == "address":
                v.trace_add("write", lambda *a: A._lex_soon(self))
                e.bind("<FocusOut>", lambda ev: A._lex_check(self), add="+")
        if key == "app":
            tk.Label(b, text="სხვა განცხადებები  (თარიღი ; ნომერი — თითო ხაზზე)", bg=CARD, fg=MUTED,
                     font=f["small"]).pack(anchor="w", pady=(10, 1))
            self.more = tk.Text(b, height=2, width=34, font=f["entry"], relief="flat", highlightthickness=1, padx=6, pady=4,
                                highlightbackground=BORDER, highlightcolor=BLUE, undo=True, wrap="none")
            self.more.pack(anchor="w")
            self.more.bind("<<Modified>>", self._more_mod)
        return c

    # ---------------------------------------------------------------- infra (SendView-ს მსგავსად)
    def run(self, job, priority=1):
        self._busy += 1
        def wrap():
            try:
                job(self.q.put)
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self.q.put(lambda: setattr(self, "_busy", self._busy - 1))
        self.app.worker.submit(wrap, priority)

    def _poll(self):
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ---------------------------------------------------------------- ფაილები
    def pick(self):
        A = self.app
        init = A.settings.get("last_in") or os.path.expanduser("~")
        paths = filedialog.askopenfilenames(title="ამონაწერი, თავფურცელი, ხელშეკრულება", initialdir=init,
                                            filetypes=[("PDF / DjVu", "*.pdf *.PDF *.djvu *.DJVU *.djv"), ("ყველა ფაილი", "*.*")])
        if paths:
            A.settings["last_in"] = os.path.dirname(paths[0]); ud.save_settings(A.settings)
            self.add(paths)

    def add(self, paths):
        have = {path_key(ud.original_of(x["path"])) for x in self.files}
        new = []
        for p in expand_paths(paths):
            if path_key(p) not in have:
                have.add(path_key(p)); new.append(p)
        for p in new:
            self._row(p, "pending")
            def job(put, p=p):
                try:
                    k = engine.classify_path(p)
                except Exception:
                    k = "other"
                put(lambda: self._kind_ready(p, k))
            self.run(job, priority=0)

    def _row(self, p, k):
        A = self.app
        row = tk.Frame(self.flist, bg=CARD); row.pack(fill="x", pady=2)
        rec = {"path": p, "kind": k, "row": row}
        A._reg_row(p, row)
        badge = A._menubtn(row, "", font=A.f["tiny"], width=13, padx=6, pady=3)
        m = PopMenu(badge)
        for kk, nm in engine.KINDS.items():
            m.add_command(label=nm, command=lambda r=rec, kk=kk: self._set_kind(r, kk, reprocess=True),
                          icon="dot", color=KIND_COLOR.get(kk, MUTED))
        badge.configure(menu=m); badge.pack(side="left"); rec["badge"] = badge
        A._pages_btn(row, lambda: self.schedule(300), rec, self)
        name = os.path.basename(p)
        lbl = tk.Label(row, text=" " + (name if len(name) <= 24 else name[:22] + "…"), bg=CARD, fg=TEXT, font=A.f["small"], anchor="w")
        lbl.pack(side="left", fill="x", expand=True); A._name_tip(rec, lbl)
        for w_ in (row, lbl):
            w_.bind("<Double-Button-1>", lambda e, r=rec: open_file(r["path"]))
        x = tk.Label(row, text="✕", bg=CARD, fg="#B0B8C4", cursor="hand2", font=A.f["base"])
        x.pack(side="right"); on_click(x, lambda e, r=rec: self._remove(r))
        self.files.append(rec)
        self._set_kind(rec, k)
        A.update_idletasks()

    def _kind_ready(self, p, k):
        for rec in self.files:
            if rec["path"] == p and rec["kind"] == "pending":
                self._set_kind(rec, k)
        self.schedule()

    def _set_kind(self, rec, k, reprocess=False):
        rec["kind"] = k
        rec["badge"].configure(text=SHORT_KIND[k] + " ▾", bg=KIND_COLOR[k], activebackground=KIND_COLOR[k])
        if reprocess:
            self.schedule()

    def _remove(self, rec):
        rec["row"].destroy()
        self.files = [x for x in self.files if x is not rec]
        self.schedule()

    def new_case(self):
        snap = {"files": [(x["path"], x["kind"]) for x in self.files],
                "manual": {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"},
                "more": self.more.get("1.0", "end").strip() if getattr(self, "_more_manual", False) else None}
        self.app._smooth_clear(self, lambda: (self._new_case(), self.app._offer_undo(self, snap)))

    def _restore_case(self, snap):
        self._new_case()
        self._restore_manual = dict(snap["manual"])
        if snap["more"] is not None:
            self._restore_more = snap["more"]
        for p, k in snap["files"]:
            self._row(p, k)
        self.schedule(150)

    def _new_case(self):
        self.gen += 1
        if self._after:
            self.app.after_cancel(self._after); self._after = None
        for rec in self.files:
            rec["row"].destroy()
        self.files, self.result, self.extra = [], None, {}
        self.clear_fields()

    # ---------------------------------------------------------------- დამუშავება
    def schedule(self, delay=900):
        if self._after:
            self.app.after_cancel(self._after)
        self.gen += 1
        self._after = None
        if any(x["kind"] == "pending" for x in self.files):
            return
        self._after = self.app.after(delay, self.process)

    def process(self):
        self._after = None
        if not self.files:
            self.result = None; self.extra = {}; self.clear_fields(); return
        gen = self.gen
        paths = [x["path"] for x in self.files]
        kinds = {x["path"]: x["kind"] for x in self.files}

        def job(put):
            if gen != self.gen:
                return
            try:
                fld, extra = engine.process_swap(paths, kinds, log=lambda m: None)
                put(lambda: self.fill(fld, extra) if gen == self.gen else None)
            except Exception:
                tb = traceback.format_exc(); log_error(tb)
                put(lambda: messagebox.showerror("შეცდომა", tb[-800:]))
        self.run(job)

    def clear_fields(self):
        self._filling = True
        for k, v in self.vars.items():
            v.set(""); self._status(k, "empty", "")
        self.more.delete("1.0", "end"); self.more.edit_modified(False)
        self._more_manual = False
        self._filling = False
        self._auto_addr = ""
        for v in self.vars.values():
            self.app.hist[str(v)].reset()
        self.banner.hide()
        self.app._lex_hide(self)
        self._preview()

    def fill(self, fld, extra):
        self.result, self.extra = fld, extra
        manual = {k: v.get() for k, v in self.vars.items() if self.chips[k].cget("text") == "✎ ხელით"}
        manual.update(self.__dict__.pop("_restore_manual", None) or {})   # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        more_manual = self.more.get("1.0", "end").strip() if getattr(self, "_more_manual", False) else None
        if more_manual is None:
            more_manual = self.__dict__.pop("_restore_more", None)
        self._filling = True
        for k in self.vars:
            fv = fld[k]
            val = fv.best() or ""
            # სახელები fix_symbols-ზე არ გადის (იურიდიული პირის დასახელებაში „N“ არ უნდა შეიცვალოს)
            self.vars[k].set(val if k in ("cur_name", "new_name") else fix_symbols(val))
            tip = "\n".join(f"{s}:  {v}" for v, s in fv.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._status(k, fv.status(), tip, len(fv.cands))
        self._auto_addr = self.vars["address"].get()          # (ლექსიკონი: ხელით შესწორების ამოცნობა)
        self.more.delete("1.0", "end")
        self.more.insert("1.0", "\n".join(f"{d} ; {q}" for d, q in extra.get("apps", [])[1:]))
        self.more.edit_modified(False)
        self._filling = False
        for k, val in manual.items():                      # ხელით შეცვლილი ველი არ იკარგება
            self._filling = True; self.vars[k].set(val); self._filling = False
            self._status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        if more_manual is not None:
            self.more.delete("1.0", "end"); self.more.insert("1.0", more_manual); self.more.edit_modified(False)
            self._more_manual = True
        for v in self.vars.values():
            self.app.hist[str(v)].reset()
        w = extra.get("warnings", [])
        if w:
            self.banner.show("⚠  " + "\n⚠  ".join(w))
        else:
            self.banner.hide()
        self._preview()

    def _status(self, k, st, tip, n=0):
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": "✎ ხელით", "empty": ""}[st]
        status_anim(self.entries[k], self.chips[k], st, txt)
        self.tips[k].text = tip

    def _edited(self, k):
        if not self._filling:
            self._status(k, "manual", "შეცვლილია ხელით")
        self._preview()

    def _more_mod(self, _e=None):
        if self.more.edit_modified():
            if not self._filling:
                self._more_manual = True
            self.more.edit_modified(False)
            self._preview()

    # ---------------------------------------------------------------- მნიშვნელობები / გადახედვა
    def apps(self):
        """[(თარიღი, ნომერი)] — პირველი ძირითადი ველებიდან, დანარჩენი „სხვა განცხადებებიდან“ (SendView.apps-ის ფორმატი)."""
        return SendView.apps(self)

    def values(self):
        v = {k: var.get().strip() for k, var in self.vars.items()}
        v["apps"] = self.apps()
        return v

    def _preview(self):
        try:
            c = render.build_swap_context(self.values())
        except Exception:
            return
        dots = lambda x: x or "…"
        others = c["სხვა_განცხადებები"]
        apps = f"{dots(c['განცხადების_თარიღი'])} №{dots(c['განცხადების_ნომერი'])}"
        for i, g in enumerate(others):
            apps += (" და " if i == len(others) - 1 else ", ") + f"{g['თარიღი']} №{g['ნომერი']}"
        word = "განცხადებების" if others else "განცხადების"
        cur, new = dots(c["ამჟამინდელი_მოსარგებლე"]), dots(c["მომავალი_მოსარგებლე"])
        self.preview.configure(text=(
            f"{dots(c['მისამართი'])} არსებულ მიწის ნაკვეთზე (ს.კ.: {dots(c['საკადასტრო_კოდი'])}) … "
            f"{dots(c['ხელშეკრულების_თარიღი'])} №{dots(c['ხელშეკრულების_ნომერი'])} ბრძანებით (ხელშეკრულებით) წარმოშობილ "
            f"სახელშეკრულებო ურთიერთობაში {dots(c['მხარის_სტატუსი'])} {cur} ნაცვლად, {new} განსაზღვრის თაობაზე\n\n"
            f"…ასევე, {dots(c['მხარეები'])} {apps} {word} გათვალისწინებით,\n\n"
            f"1. … ნაცვლად განისაზღვროს {dots(c['მომავალი_მოსარგებლე_სახ'])} …\n"
            f"3. დაევალოს {dots(c['მომავალი_მოსარგებლე_მიც'])} წინამდებარე ბრძანების … რეგისტრაცია."))

    # ---------------------------------------------------------------- შექმნა
    def validate(self, v):
        probs = []
        cd = parse_date(v["contract_date"])
        if not cd:
            probs.append("ხელშეკრულების თარიღი ცარიელია ან არასწორია")
        if not render.num(v["contract_num"]):
            probs.append("ხელშეკრულების ნომერი ცარიელია")
        if not v["role"]:
            probs.append("მხარის სტატუსი (მოიჯარედ…) ცარიელია")
        if not CAD_RE_FULL.fullmatch(render.num(v["code"])):
            probs.append("საკადასტრო კოდი ცარიელია ან უჩვეულო ფორმატისაა")
        if not v["address"]:
            probs.append("მისამართი ცარიელია")
        for who, nk, ik in (("ამჟამინდელი", "cur_name", "cur_id"), ("მომავალი", "new_name", "new_id")):
            if not v[nk]:
                probs.append(f"{who} მოსარგებლის სახელი ცარიელია")
            if len(re.sub(r"\D", "", v[ik])) not in (9, 11) or re.sub(r"\D", "", v[ik]) != v[ik].replace(" ", ""):
                probs.append(f"{who} მოსარგებლის პირადი ნომერი / საიდენტიფიკაციო კოდი უნდა იყოს 11 ან 9 ციფრი")
        if v["cur_id"] and v["cur_id"] == v["new_id"]:
            probs.append("ამჟამინდელი და მომავალი მოსარგებლე ერთი და იგივე პირია — გადაამოწმეთ")
        for i, (d, q) in enumerate(v["apps"], 1):
            nm = "განცხადების" if i == 1 else f"{georgian.ordinal(i)} განცხადების"
            dd = parse_date(d)
            if not dd:
                probs.append(f"{nm} თარიღი ცარიელია ან არასწორია")
            elif cd and dd < cd:
                probs.append(f"{nm} თარიღი ხელშეკრულების თარიღზე ადრეა — გადაამოწმეთ")
            qq = render.num(q).replace(" ", "")
            if not qq or engine.app_num(qq) != qq:
                probs.append(f"{nm} ნომერი ცარიელია ან უჩვეულო ფორმატისაა (მოსალოდნელია QN… ან …-61)")
        return probs

    def generate(self):
        if self._busy or self._after or any(x["kind"] == "pending" for x in self.files):
            messagebox.showinfo("ბრძანება", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        v = self.values()
        probs = self.validate(v)
        if probs and not messagebox.askyesno("გადაამოწმეთ", "ყურადღება:\n\n• " + "\n• ".join(probs) + "\n\nმაინც შევქმნა ბრძანება?"):
            return
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"ბრძანება - მხარის ჩანაცვლება - {render.num(v['code']) or 'ს.კ'}")
        path = filedialog.asksaveasfilename(title="ბრძანების შენახვა", initialdir=self._out_dir(), initialfile=safe + ".docx",
                                            defaultextension=".docx", filetypes=[("Word", "*.docx")])
        if not path:
            return
        A = self.app
        A.settings["swap_out_dir"] = os.path.dirname(path); ud.save_settings(A.settings)
        try:
            render.render_swap(ud.user_tpl("swap"), path, v)
        except render.TemplateError as e:
            messagebox.showerror("შაბლონის შეცდომა", "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია.\n\n"
                                 f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი.")
            return
        except PermissionError:
            messagebox.showerror("შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            messagebox.showerror("შეცდომა", traceback.format_exc()[-800:])
            return
        self.status.configure(text="✔ შენახულია: " + path)
        ud.open_path(path)

    def _out_dir(self):
        """ქეისის საქაღალდე (ამონაწერის/თავფურცლის): თუ მასში ან ზემოთ არის „4. …“/„ბრძანებ…“ ქვესაქაღალდე — ის."""
        src = next((x["path"] for k in ("extract", "cover", "contract") for x in self.files if x["kind"] == k), None)
        if src:
            sdir = os.path.dirname(ud.original_of(src)); parent = os.path.dirname(sdir)
            for base in (sdir, parent):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if "ბრძანებ" in e or re.match(r"^\s*4\s*[.)\-_ ]", e):
                        return os.path.join(base, e)
            return sdir
        return self.app.settings.get("swap_out_dir") or os.path.join(os.path.expanduser("~"), "Documents")


CAD_RE_FULL = re.compile(engine.CAD)


def _cloak(hwnd, on):
    """DWM-ის „დაფარვა“ (DWMWA_CLOAK, Windows 8+): ფანჯარა ჩვეულებრივად იხატება, მაგრამ ეკრანზე არ ჩანს."""
    try:
        import ctypes
        v = ctypes.c_int(1 if on else 0)
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 13, ctypes.byref(v), 4) == 0
    except Exception:
        return False


def _dwm_flush_now():
    try:
        import ctypes
        ctypes.windll.dwmapi.DwmFlush()
    except Exception:
        pass


def _normal_placement(a, mw, mh, x0, y0, w=1360, h=780):
    """გადიდებული ფანჯრის „ჩვეულებრივი“ (არაგადიდებული) ზომა და ადგილი — სამუშაო არეს ცენტრში. გადიდების ღილაკზე
    ან სათაურზე ორმაგი დაწკაპუნებით ფანჯარა აქ დაბრუნდება (ადრე ეკრანის გარეთ რჩებოდა — გაშვების კადრის ადგილი)."""
    try:
        import ctypes
        from ctypes import wintypes

        class WP(ctypes.Structure):
            _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                        ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                        ("rcNormalPosition", wintypes.RECT)]
        hwnd = int(a.wm_frame(), 16)
        wp = WP(); wp.length = ctypes.sizeof(WP)
        u = ctypes.windll.user32
        if not u.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            return
        w, h = min(w, mw), min(h, mh)
        left, top = x0 + (mw - w) // 2, y0 + max(0, (mh - h) // 2)
        wp.rcNormalPosition = wintypes.RECT(left, top, left + w + 16, top + h + 39)
        u.SetWindowPlacement(hwnd, ctypes.byref(wp))
    except Exception:
        pass


def _virtual_left():
    """ყველა მონიტორის საერთო არეს მარცხენა კიდე (SM_XVIRTUALSCREEN)."""
    try:
        import ctypes
        return ctypes.windll.user32.GetSystemMetrics(76)
    except Exception:
        return 0


def _maximized_client():
    """გადიდებული ფანჯრის შიდა არეს ზომა და მდებარეობა (სამუშაო არე სათაურის ზოლის გარეშე) — ან None."""
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):    # SPI_GETWORKAREA
            return None
        cap = ctypes.windll.user32.GetSystemMetrics(4)                                       # SM_CYCAPTION
        w, h = r.right - r.left, r.bottom - r.top - cap
        return (w, h, r.left, r.top) if w > 400 and h > 300 else None
    except Exception:
        return None


def main():
    try:
        import faulthandler
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        faulthandler.enable(open(os.path.join(ud.DATA_DIR, "crash.log"), "a"))   # „უხმო“ გათიშვის მიზეზი იწერება აქ
    except Exception:
        pass
    _safe(lambda: ud.cleanup_edited(min_age=86400))      # გათიშვისას დარჩენილი დროებითი ფაილები
    _safe(ud.prune_backups)                              # 30 დღეზე ძველი სარეზერვო ასლები
    a = App()

    def report(exc, val, tb):
        if exc is tk.TclError and "application has been destroyed" in str(val):
            return            # დახურვისას რიგში დარჩენილი დაწკაპუნება — შეცდომა არ არის
        text = "".join(traceback.format_exception(exc, val, tb))
        log_error(text)
        messagebox.showerror("შეცდომა", "მოხდა შეცდომა (დეტალები ჩაიწერა errors.log-ში):\n\n" + text[-700:])
    a.report_callback_exception = report
    # გამოჩენა გაშვებისას — როგორც Windows-ის ჩვეულებრივი ფანჯარა (Explorer, Word): Windows-ის საკუთარი
    # გახსნის ანიმაციით. v57: ადრე ფანჯარა უხილავად (alpha 0) იშლებოდა და რბილად ჩნდებოდა (fade-in), შემდეგ
    # კი სამუდამოდ „გამჭვირვალე“ (layered, alpha 0.999) რჩებოდა — ასეთ ფანჯარას Windows სხვანაირად ხატავს:
    # ჩაკეცვა-აკეცვა ნელი იყო, ანიმაცია არ ჩანდა, ხატვა ნელდებოდა. ახლა ფანჯარა ჩვეულებრივია.
    mode = a.settings.get("win_mode", "native")
    if ud.IS_WIN and mode == "layered":           # ძველი ქცევა (შედარებისთვის; settings.json → "win_mode")
        try:
            a.attributes("-alpha", 0.0)
            a.deiconify()
            a.state("zoomed")
            theme.title_bar(a)
            a.update()
            try:
                import ctypes
                ctypes.windll.dwmapi.DwmFlush()
            except Exception:
                pass
            a.after(40, lambda: fade_window(a, 0.0, 0.999, 260, top_alpha=0.999))
            a.after(600, lambda: theme.title_bar(a) if theme.is_dark() else None)
        except tk.TclError:
            a.deiconify()
    elif ud.IS_WIN:
        try:
            # გამოჩენამდე (ფანჯარა ჯერ დამალულია): ელემენტები უკვე საბოლოო (გადიდებული ფანჯრის) ზომაზე ლაგდება და
            # მომრგვალებული კუთხეებიც იდება — ადრე ეს ფანჯრის გამოჩენის შემდეგ ხდებოდა და ფილები ცალ-ცალკე, შავად
            # და კუთხეებში „სიმბოლოებით“ ჩნდებოდა. გამოჩენისას Tk-ს მხოლოდ დახატვა რჩება (Windows-ის ანიმაციის დროს).
            # v57: ფანჯარა ჯერ ეკრანის გარეთ (მარცხნივ) ჩნდება საბოლოო ზომით — Windows მასში ყველა ელემენტს ქმნის და
            # Tk ყველაფერს ხატავს (ეკრანზე ეს არ ჩანს); შემდეგ ფანჯარა თავის ადგილას გადაინაცვლებს უკვე დახატული.
            # ადრე ფანჯარა ცარიელი ჩნდებოდა და ელემენტები ~0.5–1 წმ-ის განმავლობაში, ნაწილ-ნაწილ, ზემოდან ქვემოთ ივსებოდა.
            g = _maximized_client()
            if g:
                w, h, x0, y0 = g
                off = _virtual_left() - w - 200
                a.geometry("%dx%d+%d+%d" % (w, h, off, y0))
                if getattr(a, "rounder", None) is not None:
                    a.update_idletasks()
                    a.rounder.sync(a.current)
                theme.title_bar(a)
                a.deiconify()
                for _ in range(6):                   # ელემენტების შექმნა/განლაგება ეტაპობრივად ხდება — რამდენჯერმე
                    a.update()
                paint_sync(a, full=True)
                a.update()
                # გადიდებისას Windows ფანჯრის გამოსახულებას თავიდან ქმნის — ამ დროს ფანჯარა „დაფარულია“ (DWM cloak:
                # ჩვეულებრივად იხატება, მაგრამ ეკრანზე არ ჩანს) და ჩნდება მხოლოდ ბოლომდე დახატული (ადრე ~0.1 წმ
                # თეთრი/ნახევრად დახატული კადრი ჩანდა)
                hwnd = int(a.wm_frame(), 16)
                cloaked = _cloak(hwnd, True)
                try:
                    a.geometry("+%d+%d" % (x0, y0))
                    a.update_idletasks()             # გადაადგილება ახლავე (გადიდებამდე) — თორემ ჩვეულებრივ
                    a.wm_state("zoomed")             # (არაგადიდებულ) მდგომარეობაში ფანჯარა ეკრანის გარეთ რჩებოდა
                    _normal_placement(a, w, h, x0, y0)
                    theme.title_bar(a)
                    for _ in range(3):
                        a.update()
                    paint_sync(a, full=True)
                    a.update()
                    if cloaked:
                        _dwm_flush_now()
                finally:
                    if cloaked:
                        _cloak(hwnd, False)
                try:                                 # წინა პლანზე (ეკრანის გარეთ გამოჩენისას შეიძლება სხვა ფანჯრის უკან დარჩეს)
                    a.lift()
                    a.focus_force()
                    import ctypes
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            else:
                a.wm_state("zoomed")
                theme.title_bar(a)
                paint_sync(a)
            a.update()
        except tk.TclError:
            a.deiconify()
    else:
        a.deiconify()

    # ავტომატური განახლება: ფონური შემოწმება; ფანჯარა გამოჩნდა → ახალი ვერსია „კარგია“ (დაბრუნება აღარ სჭირდება)
    try:
        import updater
        a.after(4000, updater.mark_ok)

        def update_ready(v):
            def restart():
                a._restart = True
                on_close()
            Toast(a, "✔  განახლება მზადაა", f"ვერსია {v} ჩამოიტვირთა და დაყენდება პროგრამის დახურვისას.\n"
                  "ახლავე გადატვირთვისას ეკრანზე შევსებული მონაცემები გასუფთავდება.", GREEN,
                  "გადატვირთვა ახლავე", restart, auto_close=25)
        updater.start_background(a, update_ready)
    except Exception:
        log_error(traceback.format_exc())

    def on_close():
        # ჯერ ფანჯარა მთლიანად იმალება, მერე იშლება: ადრე ვიჯეტები სათითაოდ იშლებოდა და ღილაკებთან/ველებთან
        # წამიერად თეთრი კვადრატები (კუთხეები) ჩანდა. დამალული ფანჯრის დაშლა ეკრანზე აღარაფერს ცვლის.
        try:
            a._cover_kill()
            if ud.IS_WIN and a.state() != "iconic" and mode == "layered":   # რბილი გაქრობა (~0.16 წმ)
                t0 = time.perf_counter()
                while True:
                    t = min(1.0, (time.perf_counter() - t0) / 0.16)
                    a.attributes("-alpha", max(0.0, 0.999 * (1 - t * t * (3 - 2 * t))))
                    a.update_idletasks()
                    if t >= 1:
                        break
                    time.sleep(0.012)
            a.withdraw()
            a.update_idletasks()
        except Exception:
            pass
        # v39: ხელმოწერის მოლოდინში მყოფი განცხადებები — დახურვის შემდეგაც მოწმდება (Windows-ის დაგეგმილი
        # ამოცანა, ყოველ 30 წუთში; იხ. fonuri.py). სია ცარიელია → ამოცანა იშლება
        try:
            import fonuri
            if a.round2.enabled() and a.round2.items():
                fonuri.install_task(30)
            elif ud.IS_WIN:
                fonuri.remove_task()
        except Exception:
            log_error(traceback.format_exc())
        # დამალული (მომხმარებლისთვის უხილავი) Chrome ფონში არ უნდა დარჩეს
        try:
            import docflow
            t = threading.Thread(target=docflow.shutdown_hidden, args=(os.path.join(ud.DATA_DIR, "docflow_chrome"),), daemon=True)
            t.start(); t.join(3)
        except Exception:
            pass
        a.destroy()
        # „მხოლოდ პროგრამაში“ შეცვლილი (ერთჯერადი) ფაილები — ჯერ იხურება (Windows გახსნილს არ შლის), მერე იშლება
        try:
            for p in ud.edited_paths():
                engine.forget(p)
            ud.cleanup_edited()
        except Exception:
            log_error(traceback.format_exc())
        # ჩამოტვირთული განახლება — ახლა იცვლება ფაილები (შემდეგი გაშვება უკვე ახალი ვერსიით);
        # „გადატვირთვა ახლავე“ → პროგრამა თავიდან იხსნება
        try:
            import fonuri
            fonuri.release_mutex()
            import updater
            updater.apply_staged()
            if getattr(a, "_restart", False):
                updater.relaunch()
        except Exception:
            log_error(traceback.format_exc())
    a.protocol("WM_DELETE_WINDOW", on_close)
    a.mainloop()


if __name__ == "__main__":
    main()
