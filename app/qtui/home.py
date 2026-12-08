# -*- coding: utf-8 -*-
"""მთავარი ეკრანი: ზედა ზოლი, „დღეს“ ბარათი, განყოფილებები (გადათრევით), ფილები."""
import datetime as _dt
import math
import time

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import reminders
import userdata as ud

from . import icons
from . import palette as P
from .stages import HOME_SECTIONS
from .tiles import GhostTile, HomeTile
from .widgets import (Button, Card, IconView, Label, Line, Pill, ScrollArea, Surface, dwm_flush, elide, font,
                      paint_card, rrect)

WEEKDAYS = ("ორშაბათი", "სამშაბათი", "ოთხშაბათი", "ხუთშაბათი", "პარასკევი", "შაბათი", "კვირა")
MONTHS = ("იანვარი", "თებერვალი", "მარტი", "აპრილი", "მაისი", "ივნისი", "ივლისი", "აგვისტო", "სექტემბერი",
          "ოქტომბერი", "ნოემბერი", "დეკემბერი")
OV_W = 300

# ვადის „აბის“ ფერები: მდგომარეობა → (ფონი, ტექსტი)
PILL_COLORS = {"normal": (P.FEE_BG, P.NAVY), "unknown": ("#F3F5F8", P.MUTED), "yellow": ("#F5C451", "#5C3B00"),
               "red": ("#E5484D", "#FFFFFF"), "done": (P.GREEN, "#FFFFFF")}


class _Clickable(QWidget):
    def __init__(self, cmd, parent=None):
        super().__init__(parent)
        self.cmd = cmd
        self._down = False
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        self._down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self._down = self._down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            self.cmd()


class Calendar(QWidget):
    """„კალენდრის ფურცელი“: თვე ლურჯ ზოლზე და რიცხვი."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.date = _dt.date.today()
        self.setFixedSize(58, 62)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_card(p, self.rect(), 12, P.CARD, P.BORDER, stripe=P.BLUE, stripe_h=20)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(font(9, True))
        p.drawText(QRectF(0, 0, 58, 21), Qt.AlignCenter, MONTHS[self.date.month - 1][:3])
        p.setPen(QColor(P.fg(P.NAVY, P.CARD)))
        p.setFont(font(19, True))
        p.drawText(QRectF(0, 20, 58, 41), Qt.AlignCenter, str(self.date.day))
        p.end()


class Stat(_Clickable):
    def __init__(self, label, color, tint, cmd):
        super().__init__(cmd)
        self.label, self.color, self.tint, self.n = label, color, tint, 0
        self.setFixedHeight(58)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.n > 0
        fill = self.tint if on else "#F4F6F9"
        p.fillPath(rrect(self.rect(), 10), QColor(P.bg(fill)))
        w = self.width()
        p.setFont(font(17, True))
        p.setPen(QColor(P.fg(self.color if on else "#A3ADBA", fill)))
        p.drawText(QRectF(0, 4, w, 32), Qt.AlignCenter, str(self.n))
        p.setFont(font(8))
        p.setPen(QColor(P.fg(self.color if on else P.MUTED, fill)))
        p.drawText(QRectF(0, 35, w, 18), Qt.AlignCenter, self.label)
        p.end()


class Overview(Card):
    """„დღეს“ — თარიღი, ვადების მთვლელები, უახლოესი ვადები, „შეხსენებები“ წითელი რიცხვით."""

    def __init__(self, win, parent=None):
        super().__init__(parent, stripe=P.BLUE)
        self.win = win
        self._sig = None
        outer = QVBoxLayout(self)
        # ზარის ღილაკს მარჯვნივ რიცხვის ადგილი (7px) აქვს დაჯავშნული — დანარჩენს იმდენივე ეთმობა (სიმეტრია)
        outer.setContentsMargins(17, 22, 10, 15)
        outer.setSpacing(0)
        v = QVBoxLayout()
        v.setContentsMargins(0, 0, Button.BADGE_M, 0)
        v.setSpacing(0)
        outer.addLayout(v, 1)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.cal = Calendar()
        top.addWidget(self.cal)
        tx = QVBoxLayout()
        tx.setContentsMargins(0, 6, 0, 0)
        tx.setSpacing(0)
        self.wd = Label("", P.NAVY, pt=15, bold=True)
        self.date = Label("", P.MUTED)
        tx.addWidget(self.wd)
        tx.addWidget(self.date)
        tx.addStretch(1)
        top.addLayout(tx, 1)
        v.addLayout(top)
        v.addSpacing(12)
        v.addWidget(Line())
        v.addSpacing(12)
        st = QHBoxLayout()
        st.setSpacing(8)
        self.stats = []
        for lbl, col, tint in (("ვადაგასული", "#D92D20", "#FDECEC"), ("≤ 2 დღე", "#B54708", "#FFF4D6"),
                               ("აქტიური", P.BLUE, "#EAF1FD")):
            s = Stat(lbl, col, tint, win.open_reminders)
            self.stats.append(s)
            st.addWidget(s, 1)
        v.addLayout(st)
        v.addSpacing(12)
        v.addWidget(Label("უახლოესი ვადები", P.MUTED, pt=9, bold=True))
        v.addSpacing(4)
        # სია იღებს დარჩენილ ადგილს: ბარათის სიმაღლე განყოფილებისას უდრის
        self.list = QWidget()
        self.list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)
        self.list_layout = QVBoxLayout(self.list)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(4)
        v.addWidget(self.list, 1)
        self.bell = Button("შეხსენებები", win.open_reminders, "bell", bg=P.LIGHT_BTN[0], active=P.LIGHT_BTN[1],
                           fg=P.NAVY, padx=12, pady=8, badge=True)
        outer.addWidget(self.bell)

    def refresh(self, items):
        d = _dt.date.today()
        act = [x for x in items if not x.get("done")]
        counts = (sum(1 for x in act if reminders.state(x) == "red"),
                  sum(1 for x in act if reminders.state(x) == "yellow"), len(act))
        near = sorted((x for x in act if reminders.days_left(x) is not None), key=reminders.days_left)[:4]
        n = reminders.red_count(items)
        self.bell.set_count(n)
        self.bell.tip = f"ვადა ამოიწურა: {n}" if n else "ურბანულის პასუხის ვადები"
        sig = (d, counts, tuple((x.get("id"), x.get("name"), x.get("deadline")) for x in near))
        if sig == self._sig:
            return
        self._sig = sig
        self.cal.date = d
        self.cal.update()
        self.wd.setText(WEEKDAYS[d.weekday()])
        self.date.setText(f"{d.day} {MONTHS[d.month - 1]}, {d.year}")
        for s, c in zip(self.stats, counts):
            s.n = c
            s.update()
        while self.list_layout.count():
            it = self.list_layout.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        if not near:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 4, 0, 0)
            h.setSpacing(6)
            h.addWidget(IconView("check", 16, P.GREEN))
            h.addWidget(Label("აქტიური ვადა არ არის", P.MUTED, pt=9))
            h.addStretch(1)
            self.list_layout.addWidget(row)
        for x in near:
            bg, fg = PILL_COLORS[reminders.state(x)]
            dl = reminders.days_left(x)
            row = _Clickable(self.win.open_reminders)
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(10)
            pill = Pill("გასულია" if dl < 0 else reminders.days_text(x), bg, fg, minw=78)
            h.addWidget(pill)
            name = x.get("name") or x.get("qn") or "—"
            nl = Label(elide(name, font(9), OV_W - 34 - pill.width() - 10), pt=9)
            nl.tip = (f"{name}\nგანცხადება: {x.get('qn') or '—'}\nურბანულის ვადა: {x.get('deadline') or '—'}"
                      f"\nგანცხადებაზე პასუხი: {x.get('answer_by') or '—'}")
            h.addWidget(nl, 1)
            self.list_layout.addWidget(row)
        self.list_layout.addStretch(1)


class _DragHeader(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.SizeAllCursor)


class Section(Card):
    """განყოფილება: ბარათი ფერადი ზოლით, სათაური, 3 ადგილი. სათაურით (⠿) გადაითრევა."""

    def __init__(self, board, title, keys, parent=None):
        super().__init__(parent, stripe=P.NAVY)
        self.board, self.title = board, title
        v = QVBoxLayout(self)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        hdr = _DragHeader()
        h = QHBoxLayout(hdr)
        h.setContentsMargins(16, 16, 16, 8)
        h.addWidget(Label(title, P.NAVY, pt=12, bold=True))
        h.addStretch(1)
        grip = IconView("grip", 18, "#A3ADBA")
        grip.tip = "გადაათრიეთ განყოფილების ადგილის შესაცვლელად"
        h.addWidget(grip)
        v.addWidget(hdr)
        self.header = hdr
        row = QHBoxLayout()
        row.setContentsMargins(18, 4, 18, 18)
        row.setSpacing(12)
        win = board.screen_.win
        for key in keys:
            row.addWidget(HomeTile(key, lambda k=key: win.show_screen(k)))
        for _ in range(max(0, 3 - len(keys))):
            row.addWidget(GhostTile())
        v.addLayout(row)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() <= self.header.geometry().bottom():
            self.board.press(self.title, e.globalPosition().y())

    def mouseMoveEvent(self, e):
        self.board.motion(e.globalPosition().y())

    def mouseReleaseEvent(self, e):
        self.board.release()


class Board(QWidget):
    """განყოფილებები აბსოლუტური მდებარეობით — გადათრევისას სხვები უწყვეტად მიჰყვება, აშვებისას რბილად „ჯდება“."""
    GAP = 18
    PAD = 12                 # ზედა/ქვედა სათადარიგო ადგილი — გადათრეული კიდეზე არ იჭრება
    FOLLOW = 0.045           # გადაწეული განყოფილება გადათრეულს მიჰყვება (წმ, რბილი „მიწევა“)

    def __init__(self, screen):
        super().__init__()
        self.screen_ = screen
        self.settings = screen.win.settings
        self.overview = Overview(screen.win, self)
        self.secs = {t: Section(self, t, keys, self) for t, keys in HOME_SECTIONS}
        saved = [t for t in (self.settings.get("home_order") or []) if t in self.secs]
        self.order = saved + [t for t, _ in HOME_SECTIONS if t not in saved]
        self.y, self.tw, self.drag = {}, {}, None
        self._last_tick = 0.0
        self.show_overview = True
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)
        self.relayout()

    def sec_size(self):
        w = max(s.sizeHint().width() for s in self.secs.values())
        return w, {t: s.sizeHint().height() for t, s in self.secs.items()}

    def slots(self, order):
        _w, hs = self.sec_size()
        out, y = {}, 0
        for t in order:
            out[t] = (y, hs[t])
            y += hs[t] + self.GAP
        return out, max(0, y - self.GAP)

    def relayout(self):
        W, hs = self.sec_size()
        self.x0 = (OV_W + 18) if self.show_overview else 0
        self.W = W
        slots, total = self.slots(self.order)
        self.setFixedSize(self.x0 + W, total + 2 * self.PAD)
        self.overview.setVisible(self.show_overview)
        for t, (y, _h) in slots.items():
            if not (self.drag and self.drag.get("on") and self.drag["sid"] == t):
                self.put(t, y)

    def put(self, t, y):
        self.y[t] = y
        s = self.secs[t]
        h = s.sizeHint().height()
        s.setGeometry(self.x0, self.PAD + round(y), self.W, h)
        # „დღეს“ — მხოლოდ „კონფიგურაციის მოხსნის“ გვერდით, მასთან ერთად მოძრაობს
        if t == HOME_SECTIONS[0][0] and self.show_overview:
            self.overview.setGeometry(0, self.PAD + round(y), OV_W, h)

    # ------------------------------------------------ გადათრევა
    def press(self, t, gy):
        self.drag = {"sid": t, "y0": gy, "on": False}

    def motion(self, gy):
        d = self.drag
        if not d:
            return
        t = d["sid"]
        if not d["on"]:
            if abs(gy - d["y0"]) < 5:
                return
            d["on"] = True
            self.tw.clear()
            d["grab"] = d["y0"] - self.mapToGlobal(self.rect().topLeft()).y() - self.PAD - self.y.get(t, 0)
            d["order0"] = list(self.order)
            d["f"], d["tt"] = {}, time.perf_counter()
            self.secs[t].raise_()
            if t == HOME_SECTIONS[0][0]:
                self.overview.raise_()
        d["py"] = gy - self.mapToGlobal(self.rect().topLeft()).y() - self.PAD
        # მხოლოდ გაჩერებული ტაიმერი ირთვება: ყოველ მოძრაობაზე start() ათვლას თავიდან იწყებდა და სანამ მაუსი
        # მოძრაობდა (მოვლენა ~8 მწმ-ში), კადრი საერთოდ არ სრულდებოდა — განყოფილებები მხოლოდ პაუზაზე ინაცვლებდა
        self._kick()

    def _targets(self):
        """გადათრეული — მაუსთან; სხვები — უწყვეტად, მისი მდებარეობის პროპორციულად."""
        d = self.drag
        t = d["sid"]
        _w, hs = self.sec_size()
        hd, g = hs[t], self.GAP
        _s, total = self.slots(self.order)
        y = max(-10, min(total - hd + 10, d["py"] - d["grab"]))
        cd = y + hd / 2
        out, base = {t: y}, 0
        for o in [x for x in d["order0"] if x != t]:
            ho = hs[o]
            pivot = base + ho / 2 + (hd + g) / 2
            f = max(0.0, min(1.0, 0.5 + (pivot - cd) / (ho + g)))
            out[o] = base + f * (hd + g)
            d["f"][o] = f
            base += ho + g
        return out

    def _kick(self):
        if not self.timer.isActive():
            self.timer.start(0)

    def _tick(self):
        synced = dwm_flush()                 # კადრი ეკრანის განახლებას ემთხვევა (როგორც გადახვევისას)
        now = time.perf_counter()
        gap, self._last_tick = now - self._last_tick, now
        d = self.drag
        busy = False
        if d and d.get("on"):
            busy = True
            dt = max(0.001, now - d.get("tt", now))
            d["tt"] = now
            k = 1 - math.exp(-dt / self.FOLLOW)
            for t, ty in self._targets().items():
                if t == d["sid"]:
                    self.put(t, ty)
                else:
                    cy = self.y.get(t, ty)
                    self.put(t, ty if abs(ty - cy) < 0.5 else cy + (ty - cy) * k)
        for t, (y0, y1, t0, ms) in list(self.tw.items()):
            k = min(1.0, (now - t0) * 1000 / ms)
            self.put(t, y0 + (y1 - y0) * (1 - (1 - k) ** 3))
            if k >= 1:
                self.tw.pop(t, None)
        QApplication.sendPostedEvents(self.window(), QEvent.UpdateRequest)     # დახატვა ახლავე
        if busy or self.tw:
            # dwm_flush თავად ელოდება ეკრანს; დამატებითი პაუზა მხოლოდ მაშინ, თუ ის არ ელოდა (ცარიელი ბრუნვა არ იყოს).
            # ადრე ხანგრძლივი დახატვის შემდეგ 12 მწმ ემატებოდა და კადრი ორ განახლებას იკავებდა
            self.timer.start(0 if synced and gap > 0.006 else 12)

    def release(self):
        d, self.drag = self.drag, None
        if not d or not d.get("on"):
            return
        t = d["sid"]
        others = [x for x in d["order0"] if x != t]
        before = [x for x in others if d["f"].get(x, 0) < 0.5]
        after = [x for x in others if d["f"].get(x, 0) >= 0.5]
        self.order = before + [t] + after
        slots, _ = self.slots(self.order)
        for x, (y, _h) in slots.items():
            self.tw[x] = (self.y.get(x, y), y, time.perf_counter(), 230)
        self._kick()
        if self.settings.get("home_order") != self.order:
            self.settings["home_order"] = list(self.order)
            ud.save_settings(self.settings)


class HomeScreen(Surface):
    def __init__(self, win):
        super().__init__(P.BG)
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = Surface(P.NAVY)
        head.setFixedHeight(60)
        h = QHBoxLayout(head)
        h.setContentsMargins(18, 11, 18, 11)
        h.setSpacing(0)
        h.addWidget(IconView("doc", 22, "#FFFFFF", ctx=P.NAVY, badge=P.BLUE, pad=8))
        h.addSpacing(10)
        h.addWidget(Label("გენერაცია", "#FFFFFF", P.NAVY, pt=16, bold=True))
        h.addStretch(1)
        dark = P.is_dark()
        self.theme_btn = Button("", win.toggle_theme, "sun" if dark else "moon", bg=P.HEAD_BTN,
                                active=P.HEAD_BTN_H, padx=11, pady=9, outside=P.NAVY)
        self.theme_btn.setFixedSize(38, 38)
        self.theme_btn.tip = "დღის რეჟიმი" if dark else "ღამის რეჟიმი"
        h.addWidget(self.theme_btn)
        h.addSpacing(10)
        self.edit_btn = Button("დოკუმენტის ცვლილება", win.open_editor, "doc_edit", bg=P.HEAD_BTN, active=P.HEAD_BTN_H,
                               padx=14, pady=9, outside=P.NAVY)
        self.edit_btn.setFixedHeight(38)
        self.edit_btn.tip = "PDF / DjVu: წაშლა, გადაადგილება, ამოტრიალება, გაერთიანება, DjVu → PDF"
        h.addWidget(self.edit_btn)
        h.addSpacing(10)
        self.panel_btn = Button("მართვის პანელი", win.open_panel, "sliders", bg=P.HEAD_BTN, active=P.HEAD_BTN_H,
                                padx=14, pady=9, outside=P.NAVY)
        self.panel_btn.setFixedHeight(38)
        h.addWidget(self.panel_btn)
        v.addWidget(head)

        # განყოფილებები მატულობს და პატარა ეკრანზე გადახვევა სჭირდება
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(28, 26 - Board.PAD, 18, max(0, 18 - Board.PAD))
        self.board = Board(self)
        cl.addWidget(self.board, 0, Qt.AlignHCenter | Qt.AlignTop)
        cl.addStretch(1)
        self.scroll = ScrollArea(content)
        v.addWidget(self.scroll, 1)

        foot = Label("ყველაფერი თქვენს კომპიუტერზე მუშავდება — ფაილები ინტერნეტში არ იგზავნება.",
                     P.MUTED, P.BG, pt=9)
        foot.setAlignment(Qt.AlignCenter)
        foot.setContentsMargins(0, 12, 0, 12)
        v.addWidget(foot)

    def theme_changed(self):
        dark = P.is_dark()
        self.theme_btn.set_icon_name("sun" if dark else "moon")
        self.theme_btn.tip = "დღის რეჟიმი" if dark else "ღამის რეჟიმი"

    def resizeEvent(self, e):
        """„დღეს“ ბარათი ჩანს მხოლოდ მაშინ, თუ მის გვერდით ფილები ეტევა."""
        need = self.board.sec_size()[0] + OV_W + 18 + 56
        show = self.width() >= need
        if show != self.board.show_overview:
            self.board.show_overview = show
            self.board.relayout()

    def refresh_reminders(self):
        self.board.overview.refresh(reminders.load())


__all__ = ["HomeScreen", "icons"]
