# -*- coding: utf-8 -*-
"""დოკუმენტების სვეტი: ჩასაგდები ველი, ფაილების სია, საერთო მიმდინარეობა, „ყველას გახსნა“.

ოთხივე დოკუმენტის ეკრანი ამ კომპონენტს იყენებს. ფაილი სიაში მაშინვე ჩნდება („ამოცნობა…“), ტიპი ფონურად დგინდება."""
import math
import mmap
import os
import tempfile
import threading
import time
import traceback
import zipfile

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QGraphicsOpacityEffect, QHBoxLayout, QSizePolicy,
                               QVBoxLayout, QWidget)

import engine
import userdata as ud

from . import icons
from . import palette as P
from .pages import PageEditor
from .widgets import Button, Card, Label, ScrollArea, elide, font, rrect, scrolling
from .windows import PopMenu, Toast, show_error, show_info
from .work import expand_paths, log_error, path_key

KIND_COLOR = {"pending": "#A7B1BF", "contract": "#2E6BD9", "cover": "#7A4FD6", "letter": "#9B59B6",
              "extract": "#0E9F8E", "poa": "#D9822B", "order": "#C2417A", "other": "#8A94A3"}
SHORT_KIND = {"pending": "ამოცნობა…", "contract": "ხელშეკრულება", "cover": "თავფურცელი", "letter": "წერილი",
              "extract": "ამონაწერი", "poa": "მინდობილობა", "order": "ბრძანება", "other": "სხვა"}


def open_file(win, path):
    if not os.path.exists(path):
        show_error(win, "ფაილი", "ფაილი ვეღარ მოიძებნა:\n" + path)
        return
    ud.open_path(path)


# ---------------------------------------------------------------- საქაღალდე და ZIP
ZIP_NAME = "მასალები.zip"
_FOLDER_RANK = ("extract", "contract", "cover", "order", "letter", "poa", "other", "pending")


def _is_temp(folder):
    """დროებითი საქაღალდე: არქივიდან (WinRAR/7-Zip/Windows-ის ZIP) ან Outlook-იდან პირდაპირ გადმოტანილი ფაილი იქ
    იშლება. realpath — Windows-ზე TEMP ზოგჯერ მოკლე სახელითაა ჩაწერილი („SHA7F~1.GOG“)."""
    real = path_key(os.path.realpath(folder)) + os.sep
    tmp = path_key(os.path.realpath(tempfile.gettempdir())) + os.sep
    return real.startswith(tmp) or "rar$" in real.lower() or "content.outlook" in real.lower()


def _archive_folder(path):
    """WinRAR-იდან გადმოტანილი ფაილის არქივის საქაღალდე ან None. გზაში არქივი არ ჩანს (Temp\\Rar$DRa…), ამიტომ
    ვეძებთ WinRAR-ის ბოლო არქივებში იმას, რომელშიც ამ სახელის ფაილია (სახელი RAR/ZIP-ში შეუკუმშავად წერია)."""
    if "rar$" not in path.lower():
        return None
    name = os.path.basename(path).encode("utf-8")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\WinRAR\ArcHistory") as key:
            n = winreg.QueryInfoKey(key)[1]
            vals = sorted((winreg.EnumValue(key, i)[:2] for i in range(n)), key=lambda x: (len(x[0]), x[0]))
    except (ImportError, OSError):
        return None
    for _, arc in vals:
        try:
            if not isinstance(arc, str) or _is_temp(os.path.dirname(arc)):
                continue
            with open(arc, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                if m.find(name) >= 0:
                    return os.path.dirname(os.path.abspath(arc))
        except (OSError, ValueError):            # არქივი აღარ არის / ცარიელია
            continue
    return None


def _home_of(path):
    """საქაღალდე, საიდანაც დოკუმენტი მოვიდა (არქივიდან — არქივისა); დროებითი ან წაშლილი — None."""
    path = os.path.abspath(ud.original_of(path))
    d = os.path.dirname(path)
    if _is_temp(d):
        d = _archive_folder(path)
    return d if d and os.path.isdir(d) else None


def case_folder(files):
    """საქაღალდე, სადაც პროგრამისთვის გაზიარებული დოკუმენტები დევს (შესაქმნელი Word-ისა და ZIP-ის ადგილი).
    files — [{"path", "kind"}]. პირველ რიგში — საიდანაც ხელშეკრულება მოვიდა. ხელშეკრულების გარეშე: სადაც მეტი
    დოკუმენტია; თანაბრისას — ამონაწერის… საქაღალდე. ადრე არქივიდან გადმოტანილი ფაილების დროებითი საქაღალდე
    (AppData\\Local\\Temp\\Rar$DRa…) იმარჯვებდა — დროებითი აღარასოდეს შეთავაზდება. ვერ დადგინდა — None."""
    found = {}
    for f in sorted(files, key=lambda x: x.get("kind") != "contract"):
        d = _home_of(f["path"])
        if not d:
            continue
        if f.get("kind") == "contract":
            return d
        kind = f.get("kind")
        rank = _FOLDER_RANK.index(kind) if kind in _FOLDER_RANK else len(_FOLDER_RANK)
        n, best, name = found.get(path_key(d), (0, rank, d))
        found[path_key(d)] = (n + 1, min(best, rank), name)
    if not found:
        return None
    return min(found.values(), key=lambda x: (-x[0], x[1]))[2]


def ask_zip_path(win, folder):
    """შენახვის ფანჯარა: დოკუმენტების საქაღალდე და სახელი „მასალები“ უკვე ჩაწერილი. "" — გაუქმდა.
    არსებული ფაილის ჩანაცვლებაზე თავად Windows-ის ფანჯარა ეკითხება."""
    path, _ = QFileDialog.getSaveFileName(win, "მასალების შენახვა", os.path.join(folder, ZIP_NAME), "ZIP (*.zip)")
    if not path:
        return ""
    path = os.path.normpath(path)
    return path if path.lower().endswith(".zip") else path + ".zip"


def write_zip(paths, out):
    """paths → ZIP (სახელები — საწყისი ფაილისა; ერთნაირი სახელი ორჯერ — „(2)“). ჯერ დროებით ფაილში."""
    used = set()
    tmp = out + ".tmp_generacia"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in paths:
                base, ext = os.path.splitext(os.path.basename(ud.original_of(p)))
                name, n = base + ext, 2
                while name.lower() in used:
                    name = f"{base} ({n}){ext}"
                    n += 1
                used.add(name.lower())
                z.write(p, name)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def screen_files(win):
    """მიმდინარე ეკრანის ყველა დოკუმენტი (წერილის ეკრანზე — ყველა კონფიგურაციისა), გამეორების გარეშე."""
    out, seen = [], set()
    for panel in win.stack.currentWidget().findChildren(DocsPanel):
        if panel.dead:
            continue
        for f in panel.files:
            k = path_key(f["path"])
            if k not in seen:
                seen.add(k)
                out.append(f)
    return out


def apply_edit(win, out, origs, to_folder, clicked=None):
    """„დოკუმენტის ცვლილების“ შედეგი ქეისის სიებში: საწყისი ფაილის სტრიქონი შედეგზე გადადის, გაერთიანებული
    დანარჩენი ნაწილების სტრიქონები ქრება. clicked — (სვეტი, სტრიქონი), საიდანაც რედაქტორი გაიხსნა.
    to_folder=False — საქაღალდეში არაფერი შეცვლილა: მხოლოდ ის სვეტი იცვლება."""
    if not to_folder and clicked is None:
        return                      # მთავარი ეკრანიდან ახალ ფაილად — ქეისები არ იცვლება
    consumed = {path_key(o) for o in origs}
    panels = [clicked[0]] if not to_folder else win.findChildren(DocsPanel)
    for panel in panels:
        if panel.dead:
            continue
        mine = [r for r in panel.files if path_key(ud.original_of(r["path"])) in consumed]
        if not mine:
            continue
        keep = next((r for r in mine if clicked and r is clicked[1]), None) or \
            next((r for r in mine if path_key(ud.original_of(r["path"])) == path_key(origs[0])), mine[0])
        for r in mine:
            if r is not keep:
                panel.files = [f for f in panel.files if f is not r]
                panel._drop_row(r)
        panel.footer.refresh()
        panel._after_pages(keep, out)


# ---------------------------------------------------------------- მიმდინარეობა
class ProgressHub(QObject):
    """სკანის წაკითხვის (OCR) მიმდინარეობა: engine.on_progress → აქ → ყველა დოკუმენტების სვეტის ზოლი."""
    IDLE = 1.8               # წამი — ფონური ნაკადი ამდენ ხანს უქმადაა → წაკითხვა დასრულდა
    PAGE_SEC = 2.5           # ერთი გვერდის საწყისი შეფასება (შემდეგ — გაზომილი საშუალო)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.prog = {}       # path_key → (წაკითხული, სულ, იწყება, დრო)
        self.times = {}
        self.footers = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        # ფონური ნაკადიდან — მხოლოდ გაგზავნა მთავარ ნაკადში
        engine.on_progress = lambda path, done, total, starting: win.after(
            0, lambda t=time.perf_counter(): self._report(path, done, total, starting, t))

    def _report(self, path, done, total, starting, t):
        key = path_key(path)
        st = self.times.setdefault(key, {"t0": None, "list": []})
        if starting:
            st["t0"] = t
        elif st["t0"]:
            st["list"] = (st["list"] + [t - st["t0"]])[-6:]
            st["t0"] = None
        self.prog[key] = (done, total, starting, t)
        if not self.timer.isActive():
            self.timer.start(120)

    def _tick(self):
        try:
            all_done = self.win.worker.idle_for() > self.IDLE
            times = [x for st in self.times.values() for x in st["list"]]
            page_sec = (sum(times) / len(times)) if times else self.PAGE_SEC
            for foot in self.footers:
                keys = foot.keys()
                mine = [self.prog[k] for k in keys if k in self.prog]
                if all_done or not mine:
                    foot.finish()
                    continue
                d = sum(x[0] for x in mine)
                tot = sum(max(1, x[1]) for x in mine)
                stamp = tuple(sorted(mine))
                fresh = stamp != foot.stamp
                foot.stamp = stamp
                foot.progress(d, tot, any(x[2] for x in mine), fresh, page_sec)
            if all_done:
                self.prog.clear()
                self.times.clear()
                self.timer.stop()
        except Exception:
            log_error(traceback.format_exc())


class _ProgressLine(QWidget):
    """წარწერა, პროცენტი და თხელი ზოლი — ადგილი ყოველთვის დაჯავშნულია, გამოჩენა/გაქრობა გამჭვირვალობით."""

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.color = color
        self.setFixedHeight(28)
        self.caption, self.alpha, self.frac, self.goal = "", 0.0, 0.0, 0.0
        self._done = None
        self._secs = None
        self._f0 = self._t0 = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.fader = None

    def fade(self, to, ms, done=None):
        if self.fader is not None:
            self.fader.stop()
        an = QVariantAnimation(self)
        an.setDuration(ms)
        an.setStartValue(float(self.alpha))
        an.setEndValue(float(to))
        an.valueChanged.connect(self._set_alpha)
        if done:
            an.finished.connect(done)
        an.start()
        self.fader = an

    def _set_alpha(self, v):
        self.alpha = v
        self.update()

    def set_fraction(self, f, done=None, secs=None):
        """ზოლი რბილად იზრდება და მხოლოდ წინ მიდის; secs — გვერდის კითხვისას ნელი „ცოცვა“."""
        self.goal = max(self.frac, float(f))
        self._done, self._secs = done, secs
        self._f0, self._t0 = self.frac, time.perf_counter()
        self.timer.start(16)

    def _tick(self):
        if self._secs:
            k = 1 - math.exp(-3 * (time.perf_counter() - self._t0) / self._secs)
            self.frac = self._f0 + (self.goal - self._f0) * k
            if self.goal - self.frac < 0.002:
                self.frac = self.goal
        else:
            d = self.goal - self.frac
            self.frac = self.goal if abs(d) < 0.004 else self.frac + d * 0.18
        self.update()
        if self.frac >= self.goal:
            self.timer.stop()
            cb, self._done = self._done, None
            if cb:
                cb()

    def paintEvent(self, e):
        if self.alpha <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        p.setFont(font(8))
        p.setPen(QColor(P.fg(P.MUTED, P.CARD)))
        r = QRectF(0, 0, self.width(), self.height() - 8)
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, self.caption)
        p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, f"{int(round(100 * min(1.0, self.goal)))}%")
        bar = QRectF(0, self.height() - 6, self.width(), 4)
        p.fillPath(rrect(bar, 2), QColor(P.bg(P.mix(self.color, "#FFFFFF", 0.82))))
        w = bar.width() * max(0.0, min(1.0, self.frac))
        if w >= 4:
            p.fillPath(rrect(QRectF(bar.x(), bar.y(), w, 4), 2), QColor(P.bg(self.color)))
        p.end()


class DocsFooter(QWidget):
    def __init__(self, win, paths_fn, color=P.BLUE, parent=None):
        super().__init__(parent)
        self.win, self.paths_fn = win, paths_fn
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(2)
        self.line = _ProgressLine(color)
        v.addWidget(self.line)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.btn = Button("ყველას გახსნა", self.open_all, "files", bg=P.CARD, active="#E4ECFB", fg=color, pt=9,
                          padx=10, pady=5)
        self.btn.tip = "ყველა ჩაგდებული დოკუმენტის გახსნა"
        row.addWidget(self.btn, 1)
        self.zip_btn = Button("ZIP", self.save_zip, "archive", bg=P.CARD, active="#E4ECFB", fg=color,
                              pt=9, padx=10, pady=5)
        self.zip_btn.tip = ("ეკრანზე ატვირთული ყველა დოკუმენტი ერთ ZIP ფაილში — „მასალები“,\n"
                            "შენახვის ფანჯარა იხსნება იმ საქაღალდეში, სადაც დოკუმენტებია")
        row.addWidget(self.zip_btn, 1)
        v.addLayout(row)
        for b in (self.btn, self.zip_btn):
            b.alpha = 0.0
            b.setEnabled(False)
        self._zipping = False
        self.stamp = None
        self._active = False
        self._shown = False
        self._an = None

    def keys(self):
        return {path_key(p) for p in self.paths_fn() if p}

    def refresh(self):
        n = len([p for p in self.paths_fn() if p])
        if n:
            self.btn.setText(f"ყველას გახსნა  ·  {n}")
            self.btn.setEnabled(True)
            self.zip_btn.setEnabled(not self._zipping)
        if bool(n) != self._shown:
            self._shown = bool(n)
            self.btn.setEnabled(self._shown)
            self.zip_btn.setEnabled(self._shown and not self._zipping)
            if self._an is not None:
                self._an.stop()
            an = QVariantAnimation(self)
            an.setDuration(420 if n else 300)
            an.setStartValue(float(self.btn.alpha))
            an.setEndValue(1.0 if n else 0.0)
            an.valueChanged.connect(self.btn.set_alpha)
            an.valueChanged.connect(self.zip_btn.set_alpha)
            an.start()
            self._an = an

    def save_zip(self):
        files = screen_files(self.win)
        paths = [f["path"] for f in files if os.path.exists(f["path"])]
        if not paths:
            show_error(self.win, "ZIP", "დოკუმენტები ვეღარ მოიძებნა.")
            return
        out = ask_zip_path(self.win, case_folder(files) or os.path.expanduser("~"))
        if not out:
            return
        folder, name = os.path.split(out)
        missing = len(files) - len(paths)
        self._zipping = True
        self.zip_btn.setEnabled(False)

        def done(error):
            self._zipping = False
            self.zip_btn.setEnabled(self._shown)
            if error is not None:
                show_error(self.win, "ZIP", "ZIP ფაილი ვერ შეინახა" + (
                    " — „" + name + "“ სხვა პროგრამაშია გახსნილი." if isinstance(error, PermissionError)
                    else ":\n" + str(error)))
                return
            Toast("✔  " + name + " შენახულია", f"{len(paths)} დოკუმენტი → {folder}"
                  + (f"\n{missing} ფაილი ვეღარ მოიძებნა" if missing else ""), P.GREEN,
                  "საქაღალდის გახსნა", lambda: ud.open_path(folder), auto_close=7)

        def job():
            try:
                write_zip(paths, out)
                error = None
            except Exception as e:
                log_error(traceback.format_exc())
                error = e
            self.win.after(0, lambda: done(error))
        threading.Thread(target=job, daemon=True).start()     # Google Drive-ზე წაკითხვა ფანჯარას არ აჩერებს

    def open_all(self):
        paths = [p for p in self.paths_fn() if p and os.path.exists(p)]
        for i, p in enumerate(paths):               # ცოტა შუალედით — Windows-ს ფანჯრები რიგრიგობით გაეხსნას
            QTimer.singleShot(i * 180, lambda p=p: ud.open_path(p))

    def progress(self, done, total, starting, fresh, page_sec):
        total = max(1, total)
        line = self.line
        if not self._active:
            self._active = True
            line.frac = line.goal = 0.0
            line.fade(1.0, 360)
        line.caption = f"დოკუმენტები იკითხება  ·  გვერდი {min(done + (1 if starting else 0), total)} / {total}"
        if fresh:
            if starting:
                line.set_fraction(min(1.0, (done + 0.92) / total), secs=page_sec * 1.6)
            else:
                line.set_fraction(min(1.0, done / total))
        line.update()

    def finish(self):
        if not self._active:
            return
        self._active = False
        self.stamp = None
        line = self.line
        line.caption = "დოკუმენტები წაკითხულია"

        def gone():
            QTimer.singleShot(350, lambda: None if self._active else line.fade(0.0, 420))
        line.set_fraction(1.0, done=gone)


# ---------------------------------------------------------------- ფაილის სტრიქონი
class _KindBadge(QAbstractButton):
    """ფაილის ტიპის ფერადი ნიშანი; დაწკაპუნება — ტიპის შეცვლა."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind = "pending"
        self.setFont(font(8))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        fm = QFontMetrics(self.font())
        w = max(fm.horizontalAdvance(t) for t in SHORT_KIND.values()) + 30
        self.setFixedSize(max(104, w), fm.height() + 8)

    def set_kind(self, k):
        self.kind = k
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = KIND_COLOR[self.kind]
        if self.isDown() or (self.underMouse() and not scrolling()):
            color = P.mix(color, "#000000", 0.08)
        p.fillPath(rrect(self.rect(), 7), QColor(P.bg(color)))
        p.setPen(QColor("#FFFFFF"))
        p.setFont(self.font())
        if self.kind == "pending":
            icons.draw(p, "clock", 7, (self.height() - 11) / 2, 11, "#FFFFFF")
        text = SHORT_KIND[self.kind] + ("" if self.kind == "pending" else "  ▾")
        p.drawText(self.rect().adjusted(14 if self.kind == "pending" else 0, 0, 0, 0), Qt.AlignCenter, text)
        p.end()


class _FileName(QWidget):
    """ფაილის სახელი (გრძელი — „…“-ით); ორმაგი დაწკაპუნება ხსნის."""

    def __init__(self, row):
        super().__init__(row)
        self.row = row
        self.text, self.tip, self.color = "", "", P.TEXT
        self.setFont(font(9))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(QFontMetrics(self.font()).height() + 6)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(QColor(P.fg(self.color, P.CARD)))
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, elide(self.text, self.font(), self.width()))
        p.end()


class _RemoveX(QWidget):
    def __init__(self, cmd, parent=None):
        super().__init__(parent)
        self.cmd = cmd
        self.hover = self.down = False
        self.setFixedSize(20, 20)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        self.down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self.down = self.down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            self.cmd()

    def paintEvent(self, e):
        p = QPainter(self)
        icons.draw(p, "x", 4, 4, 12, P.fg("#C0392B" if self.hover else "#B0B8C4", P.CARD))
        p.end()


class _FileRow(QWidget):
    def __init__(self, panel, rec):
        super().__init__()
        self.panel, self.rec = panel, rec
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(6)
        self.badge = _KindBadge()
        self.badge.clicked.connect(lambda _=False: panel.kind_menu(rec))
        h.addWidget(self.badge)
        self.pages = Button("", lambda: panel.open_pages(rec), "doc_edit", bg=P.CARD, active="#EEF3FB", fg=P.MUTED,
                            pt=8, padx=5, pady=3)
        self.pages.tip = "დოკუმენტის ცვლილება (წაშლა, გადაადგილება, ამოტრიალება, გაერთიანება, DjVu → PDF)"
        h.addWidget(self.pages)
        self.name = _FileName(self)
        h.addWidget(self.name, 1)
        h.addWidget(_RemoveX(lambda: panel.remove(rec), self))
        self.update_name()

    def update_name(self):
        path = self.rec["path"]
        src = ud.original_of(path)
        edited = src != path
        self.name.text = os.path.basename(src)
        self.name.tip = src + ("\n✎ შეცვლილია მხოლოდ პროგრამაში (დახურვისას წაიშლება) — საქაღალდეში ძველი "
                               "ვერსიაა" if edited else "") + "\n(ორმაგი დაწკაპუნება — ფაილის გახსნა)"
        self.name.color = P.BLUE if edited else P.TEXT
        self.name.update()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            open_file(self.panel.win, self.rec["path"])


BLUE_DROP = ("#EAF1FD", "#DCE9FC", "#9DBCF0", P.BLUE)       # ფონი, ფონი ჩაგდებისას, ჩარჩო, ტექსტი/აქტიური ჩარჩო


class _DropZone(QWidget):
    def __init__(self, text, cmd, colors=BLUE_DROP, parent=None):
        super().__init__(parent)
        self.cmd = cmd
        self.colors = colors
        self.over = self.down = False
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 16, 10, 16)
        self.label = Label(text, colors[3], colors[0], pt=10, wrap=True)
        self.label.setAlignment(Qt.AlignCenter)
        v.addWidget(self.label)

    def set_over(self, on):
        self.over = on
        self.update()

    def mousePressEvent(self, e):
        self.down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self.down = self.down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            self.cmd()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill, over, border, active = self.colors
        p.fillPath(rrect(r, 10), QColor(P.bg(over if self.over else fill)))
        p.setPen(QPen(QColor(P.bg(active if self.over else border)), 2))
        p.drawPath(rrect(r, 10))
        p.end()


# ---------------------------------------------------------------- სვეტი
class DocsPanel(Card):
    """files: [{"path", "kind", "row"}]. changed() — ფაილების ნაკრები/ტიპი შეიცვალა (ეკრანი ამუშავებს).
    embedded — ბარათის შიგნით (კონფიგურაციის სვეტი): საკუთარი ჩარჩო, სათაური და შიდა გადახვევა არ აქვს."""

    def __init__(self, win, hint, dialog_title, changed, color=P.BLUE, parent=None, embedded=False,
                 drop_colors=BLUE_DROP):
        super().__init__(parent, stripe=color)
        self.win, self.dialog_title, self.changed = win, dialog_title, changed
        self.embedded = embedded
        self.files = []
        self.dead = False              # წაშლილი კონფიგურაცია — დაგვიანებული პასუხი აღარ მუშავდება
        self.on_classified = None      # ფაილის ტიპი დადგინდა: fn(ტიპი)
        self.on_edit = None            # მომხმარებელმა ფაილი დაამატა ან ამოშალა
        self.setAcceptDrops(True)
        v = QVBoxLayout(self)
        v.setSpacing(0)
        if embedded:
            v.setContentsMargins(0, 6, 0, 0)
        else:
            v.setContentsMargins(15, 13, 15, 10)
            v.addWidget(Label("დოკუმენტები", color, pt=12, bold=True))
            v.addSpacing(8)
        self.drop = _DropZone(f"ჩააგდე დოკუმენტები აქ\n({hint})", self.add_dialog, drop_colors)
        v.addWidget(self.drop)
        v.addSpacing(8)
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.list.addStretch(1)
        if embedded:
            v.addWidget(body)
            v.addStretch(1)
        else:
            self.scroll = ScrollArea(body, P.CARD)
            v.addWidget(self.scroll, 1)
        self.footer = DocsFooter(win, self.paths, color)
        v.addWidget(self.footer)
        win.progress.footers.append(self.footer)

    def paintEvent(self, e):
        if not self.embedded:
            super().paintEvent(e)

    def dispose(self):
        self.dead = True
        if self.footer in self.win.progress.footers:
            self.win.progress.footers.remove(self.footer)

    def paths(self):
        return [f["path"] for f in self.files]

    def pending(self):
        return any(f["kind"] == "pending" for f in self.files)

    # ------------------------------------------------ ჩაგდება / არჩევა
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.drop.set_over(True)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.drop.set_over(False)

    def dropEvent(self, e):
        self.drop.set_over(False)
        paths = [os.path.normpath(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        # Explorer-ს არ ველოდებით — ჩაგდება მაშინვე სრულდება
        QTimer.singleShot(0, lambda: self.add(paths))

    def add_dialog(self):
        init = self.win.settings.get("last_in") or os.path.expanduser("~")
        paths, _ = QFileDialog.getOpenFileNames(self.win, self.dialog_title, init,
                                                "PDF / DjVu (*.pdf *.djvu *.djv);;ყველა ფაილი (*)")
        if paths:
            paths = [os.path.normpath(p) for p in paths]
            self.win.settings["last_in"] = os.path.dirname(paths[0])
            ud.save_settings(self.win.settings)
            self.add(paths)

    def add(self, paths):
        have = {path_key(ud.original_of(f["path"])) for f in self.files}
        new = []
        for p in expand_paths(paths, engine.SUPPORTED):
            if path_key(p) not in have:
                have.add(path_key(p))
                new.append(p)
        if not new:
            return
        if self.on_edit:
            self.on_edit()
        self.show_added([(p, "pending") for p in new])
        for p in new:
            self._classify(p, 0)

    def _classify(self, path, priority, then=None):
        def work(p=path):
            try:
                k = engine.classify_path(p)
            except Exception:
                log_error(traceback.format_exc())
                k = "other"
            self.win.after(0, lambda: then(k) if then else self._classified(p, k))
        self.win.worker.submit(work, priority=priority)

    def _classified(self, path, kind):
        if self.dead:
            return
        for rec in self.files:
            if rec["path"] == path and rec["kind"] == "pending":
                self.set_kind(rec, kind)
        if self.on_classified:
            self.on_classified(kind)
        self.changed()

    def show_added(self, items):
        for p, k in items:
            rec = {"path": p, "kind": k}
            rec["row"] = _FileRow(self, rec)
            self.list.insertWidget(self.list.count() - 1, rec["row"])
            self.files.append(rec)
            self.set_kind(rec, k)
        self.footer.refresh()

    # ------------------------------------------------ სტრიქონის მოქმედებები
    def set_kind(self, rec, k):
        rec["kind"] = k
        rec["row"].badge.set_kind(k)

    def kind_menu(self, rec):
        menu = PopMenu(self.win)

        def choose(k):
            if rec in self.files:
                self.set_kind(rec, k)
                self.changed()
        for k, name in engine.KINDS.items():
            menu.add_command(name, lambda k=k: choose(k), "dot", KIND_COLOR.get(k, P.MUTED))
        menu.popup_under(rec["row"].badge)

    def open_pages(self, rec):
        if not rec["path"].lower().endswith((".pdf", ".djvu", ".djv")):
            show_info(self.win, "გვერდების რედაქტირება",
                      "გვერდების რედაქტირება შესაძლებელია მხოლოდ PDF და DjVu ფაილებში.")
            return
        if not os.path.exists(rec["path"]):
            show_error(self.win, "გვერდების რედაქტირება", "ფაილი ვეღარ მოიძებნა:\n" + rec["path"])
            return
        others = [f["path"] for f in self.files if f is not rec and f["path"].lower().endswith(engine.SUPPORTED)]
        PageEditor(self.win, rec["path"],
                   lambda out, origs, folder: apply_edit(self.win, out, origs, folder, (self, rec)),
                   case_files=others, in_case=True)

    def _after_pages(self, rec, path):
        """გვერდები შეიცვალა — დოკუმენტი თავიდან იკითხება. path — სადაც შედეგი ჩაიწერა (საწყისი ფაილი ან
        პროგრამის ასლი): სტრიქონი ამ ფაილზე გადადის. „სხვა“ ტიპი (ხშირად გვერდულად დასკანერებული გვერდის გამო)
        მობრუნების შემდეგ თავიდან დგინდება."""
        if self.dead or rec not in self.files:
            return
        if path != rec["path"]:
            rec["path"] = path
            rec["row"].update_name()
        if rec["kind"] not in ("other", "pending"):
            self.changed()
            return

        def got(k):
            if self.dead or rec not in self.files:
                return
            if rec["kind"] == "pending" or (k != "other" and rec["kind"] == "other"):
                self.set_kind(rec, k)
            self.changed()
        self._classify(path, -1, got)

    def _drop_row(self, rec):
        row = rec["row"]
        row.hide()
        self.list.removeWidget(row)
        row.deleteLater()

    def remove(self, rec):
        if rec not in self.files:
            return
        self.files = [f for f in self.files if f is not rec]
        self._drop_row(rec)
        self.footer.refresh()
        if self.on_edit:
            self.on_edit()
        self.changed()

    def clear(self):
        files, self.files = self.files, []
        for rec in files:
            self._drop_row(rec)
        self.footer.refresh()

    def fade_effects(self):
        """„ახალი ქეისი“: სტრიქონების გაქრობის ეფექტები (საერთო ანიმაცია ეკრანს მართავს)."""
        out = []
        for rec in self.files:
            eff = QGraphicsOpacityEffect(rec["row"])
            eff.setOpacity(1.0)
            rec["row"].setGraphicsEffect(eff)
            out.append(eff)
        return out
