# -*- coding: utf-8 -*-
"""მთავარი ეკრანი: ზედა ზოლი, „დღეს“ ბარათი, განყოფილებები (გადათრევით), ფილები."""
import datetime as _dt
import math
import time

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import reminders
import userdata as ud

from . import icons
from . import palette as P
from .fields import LineField
from .stages import HOME_SECTIONS, LEGACY_SECTION_IDS
from .tiles import HomeTile
from .widgets import (Button, Card, IconView, Label, Line, Pill, ScrollArea, Surface, dwm_flush, elide, font,
                      light_btn, paint_card, rrect)
from .windows import ModernWindow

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
        self.board = parent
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
        # გადასათრევი სახელური — მარჯვენა კუთხეში (როგორც სხვა განყოფილებებს)
        grip = IconView("grip", 18, "#A3ADBA")
        grip.tip = "გადაათრიეთ — ბარათი კონფიგურაციისგან განცალკევდება (და ისევ მის წინ დადგება)"
        top.addWidget(grip, 0, Qt.AlignTop)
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

    def mousePressEvent(self, e):
        """ზედა ნაწილით გადაითრევა (ბარათი დამოუკიდებლად გადაიტანება)."""
        if e.button() == Qt.LeftButton and e.position().y() <= 100:
            p = e.globalPosition()
            self.board.press(Board.TODAY, p.x(), p.y())
        e.accept()

    def mouseMoveEvent(self, e):
        p = e.globalPosition()
        self.board.motion(p.x(), p.y())

    def mouseReleaseEvent(self, e):
        self.board.release()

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


class _EditBtn(_Clickable):
    """ხატულა განყოფილების სათაურის შესაცვლელად. მაუსის მიტანისას ფონი ჩნდება."""

    def __init__(self, cmd, parent=None):
        super().__init__(cmd, parent)
        self.setFixedSize(26, 26)
        self.hv = False

    def enterEvent(self, e):
        self.hv = True
        self.update()

    def leaveEvent(self, e):
        self.hv = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.hv:
            p.fillPath(rrect(QRectF(self.rect()), 7), QColor(P.bg(P.LIGHT_BTN[1])))
        icons.draw(p, "edit", 4, 4, 18, P.fg(P.BLUE if self.hv else P.MUTED, P.LIGHT_BTN[1] if self.hv else P.CARD))
        p.end()


class _DragHeader(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.SizeAllCursor)


class TitleDialog(ModernWindow):
    """განყოფილების სათაურის შეცვლა. ცარიელი სათაურიც დასაშვებია — განყოფილება უსათაუროდ გამოჩნდება."""

    def __init__(self, win, board, sid, current, default):
        super().__init__(win, "განყოფილების სათაური", "edit", P.BLUE, width=460)
        self.board, self.sid = board, sid
        foot = self.footer()
        foot.addWidget(light_btn("ნაგულისხმევი", self.reset, padx=14, pady=7))
        foot.addStretch(1)
        foot.addWidget(light_btn("გაუქმება", self.close_window, padx=16, pady=7))
        foot.addWidget(Button("შენახვა", self.save, "check", pt=12, bold=True, padx=24, pady=7))
        b = self.body_layout
        b.addSpacing(2)
        b.addWidget(Label(f"ნაგულისხმევი: {default}" if default else "ნაგულისხმევი: უსათაურო", P.MUTED, pt=9))
        b.addSpacing(6)
        self.field = LineField(40, pt=11, expand=True)
        self.field.setText(current)
        self.field.returnPressed.connect(self.save)
        b.addWidget(self.field)
        b.addSpacing(4)
        self.show_window()
        QTimer.singleShot(80, lambda: None if self.closing else self.field.setFocus())

    def reset(self):
        self.board.set_title(self.sid, None)
        self.close_window()

    def save(self):
        self.board.set_title(self.sid, self.field.text().strip()[:80])
        self.close_window()


class Section(Card):
    """განყოფილება: ბარათი ფერადი ზოლით, სათაური (შესაცვლელი) და ფილები. სათაურის ზოლით (⠿) გადაითრევა."""
    TITLE_PX = 420               # გრძელი სათაური ამ სიგანემდე ჩანს, დანარჩენი — „…“

    def __init__(self, board, sid, keys, parent=None):
        super().__init__(parent, stripe=P.NAVY)
        self.board, self.sid = board, sid
        v = QVBoxLayout(self)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        hdr = _DragHeader()
        h = QHBoxLayout(hdr)
        h.setContentsMargins(16, 16, 16, 8)
        self.lbl = Label("", P.NAVY, pt=12, bold=True)
        h.addWidget(self.lbl)
        h.addSpacing(8)
        h.addStretch(1)
        edit = _EditBtn(lambda: board.edit_title(sid))
        edit.tip = "სათაურის შეცვლა"
        h.addWidget(edit)
        h.addSpacing(4)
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
        v.addLayout(row)
        self.set_title(board.title_of(sid))

    def set_title(self, text):
        self.lbl.setText(elide(text, font(12, True), self.TITLE_PX))
        self.lbl.tip = text or ""

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() <= self.header.geometry().bottom():
            p = e.globalPosition()
            self.board.press(self.sid, p.x(), p.y())

    def mouseMoveEvent(self, e):
        p = e.globalPosition()
        self.board.motion(p.x(), p.y())

    def mouseReleaseEvent(self, e):
        self.board.release()


class Board(QWidget):
    """დაფა ორი ზოლით. მარცხენა ზოლში — „დღეს“ ბარათი; მარჯვენა ზოლში — განყოფილებები, სიგანით სამ ფილამდე.

    ბარათი ნაგულისხმევად კონფიგურაციის განყოფილების სიმაღლეზეა და მასთან ერთად მოძრაობს. მის გადატანას
    მხოლოდ ვერტიკალურად შეიძლება მარცხენა ზოლში; კონფიგურაციის სიმაღლესთან ახლოს აშვებისას ისევ მიმაგრდება.
    განყოფილებები მხოლოდ მარჯვენა ზოლში იწყობა რიგებად და ერთმანეთს ანაცვლებენ, მაუსს რბილად მისდევენ."""
    GAP = 18
    PAD = 12                 # ზედა/ქვედა სათადარიგო ადგილი — გადათრეული კიდეზე არ იჭრება
    FOLLOW = 0.045           # გადაწეული ელემენტი მაუსს მისდევს (წმ, რბილი „მიწევა“)
    SETTLE_MS = 230
    SNAP = 40                # ბარათი კონფიგურაციის სიმაღლიდან ამ ზღვარში მიმაგრდება
    TODAY = "today"
    CONFIG = HOME_SECTIONS[0][0]

    def __init__(self, screen):
        super().__init__()
        self.screen_ = screen
        self.settings = screen.win.settings
        self.overview = Overview(screen.win, self)
        self.default_title = {sid: title for sid, title, _keys in HOME_SECTIONS}
        self.secs = {sid: Section(self, sid, keys, self) for sid, _title, keys in HOME_SECTIONS}
        self.order = self._load_order()
        self.card_y = self._load_card_y()        # None — ბარათი კონფიგურაციასთან არის მიმაგრებული
        self.sz = {}             # sid → (სიგანე, სიმაღლე)
        self.pos = {}            # sid → (x, y) ზოლის კოორდინატებში (მარჯვენა ზოლისთვის x0-ის გარეშე)
        self.tw = {}             # sid → (ax, ay, bx, by, t0, ms): აშვებისას „დაჯდომის“ ანიმაცია
        self.drag = None
        self.sizes()
        self.lane = max(w for s, (w, _h) in self.sz.items() if s != self.TODAY)   # მარჯვენა ზოლი: სამი ფილა
        self.x0 = OV_W + self.GAP                 # მარჯვენა ზოლის დასაწყისი (ბარათის ზოლის შემდეგ)
        self.show_card = True
        self._bottom = 0                          # განყოფილებების ქვედა კიდე
        self._last_tick = 0.0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)
        self.relayout()

    # ------------------------------------------------ თანმიმდევრობა, სათაურები, პარამეტრები
    def _load_order(self):
        ids = []
        for x in self.settings.get("home_order") or []:
            sid = LEGACY_SECTION_IDS.get(x, x)
            if sid in self.secs and sid not in ids:       # ძველი „დღეს“ ჩანაწერი აქ აღარ ინახება
                ids.append(sid)
        ids += [sid for sid in self.secs if sid not in ids]
        return ids

    def _load_card_y(self):
        v = self.settings.get("home_card_y")
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    def title_of(self, sid):
        t = (self.settings.get("section_titles") or {}).get(sid)
        return t if isinstance(t, str) else self.default_title[sid]

    def edit_title(self, sid):
        TitleDialog(self.screen_.win, self, sid, self.title_of(sid), self.default_title[sid])

    def set_title(self, sid, text):
        """text=None — ნაგულისხმევი სათაური; სტრიქონი (შეიძლება ცარიელი) — ახალი სათაური."""
        titles = dict(self.settings.get("section_titles") or {})
        if text is None:
            titles.pop(sid, None)
        else:
            titles[sid] = text
        self.settings["section_titles"] = titles
        ud.save_settings(self.settings)
        self.secs[sid].set_title(self.title_of(sid))
        self.relayout()

    # ------------------------------------------------ ზომები და განლაგება
    def sizes(self):
        self.sz = {}
        for sid, s in self.secs.items():
            hint = s.sizeHint()
            self.sz[sid] = (hint.width(), hint.height())
        self.sz[self.TODAY] = (OV_W, self.sz[self.CONFIG][1])      # „დღეს“ — კონფიგურაციის სიმაღლის
        return self.sz

    def _units(self, order):
        """განყოფილებები ერთეულებად: თითო ერთეული — თითო განყოფილება (ბარათი ამ დაფაზე ცალკე ზოლშია)."""
        return [[sid] for sid in order]

    def _unit_size(self, unit):
        w = sum(self.sz[m][0] for m in unit) + self.GAP * (len(unit) - 1)
        return w, max(self.sz[m][1] for m in unit)

    def layout_units(self, units, avail):
        """ერთეულები რიგებად (ზოლის კოორდინატებში) → ({sid: (x, y)}, სიგანე, სიმაღლე)."""
        pos, width = {}, 0
        x = y = rowh = 0
        for unit in units:
            uw, uh = self._unit_size(unit)
            if x and x + uw > avail:
                y += rowh + self.GAP
                x, rowh = 0, 0
            cx = x
            for m in unit:
                pos[m] = (cx, y)
                cx += self.sz[m][0] + self.GAP
            x += uw + self.GAP
            rowh = max(rowh, uh)
            width = max(width, x - self.GAP)
        return pos, width, y + rowh

    def layout(self, order, avail):
        return self.layout_units(self._units(order), avail)

    def set_viewport(self, vw):
        """ფანჯრის სიგანისგან: „დღეს“ ზოლი მხოლოდ მაშინ ჩანს, თუ მისთვის და სამი ფილისთვის ადგილი ეყოფა."""
        self.sizes()
        lane = max(w for s, (w, _h) in self.sz.items() if s != self.TODAY)
        show = vw >= OV_W + self.GAP + lane + 56
        x0 = OV_W + self.GAP if show else 0
        if show != self.show_card or lane != self.lane or x0 != self.x0:
            self.show_card, self.lane, self.x0 = show, lane, x0
            self.relayout()

    def relayout(self):
        """ყველა ადგილი თავიდან, ანიმაციის გარეშე (ფანჯრის ან სათაურის შეცვლისას)."""
        self.tw.clear()
        self.sizes()
        pos, _width, bottom = self.layout(self.order, self.lane)
        keep = set(self.drag["members"]) if self.drag and self.drag.get("on") and self.drag["kind"] == "sec" else set()
        for sid, (x, y) in pos.items():
            if sid not in keep:
                self._put_sec(sid, x, y)
        self._bottom = bottom
        self._place_card()
        self.overview.setVisible(self.show_card)
        self._size()

    def _size(self):
        bottom = self._bottom
        if self.show_card:
            bottom = max(bottom, self.pos.get(self.TODAY, (0, 0))[1] + self.sz[self.TODAY][1])
        self.setFixedSize(max(1, self.x0 + self.lane), max(1, round(bottom) + 2 * self.PAD))

    def _card_max(self):
        """ბარათის ყველაზე დაბალი შესაძლო ადგილი მარცხენა ზოლში."""
        return max(0, self._bottom - self.sz[self.TODAY][1])

    def _card_target_y(self):
        cfg_y = self.pos.get(self.CONFIG, (0, 0))[1]
        if self.card_y is None:
            return cfg_y
        return min(max(0, self.card_y), self._card_max())

    def _put_sec(self, sid, x, y):
        self.pos[sid] = (x, y)
        w, h = self.sz[sid]
        self.secs[sid].setGeometry(round(self.x0 + x), round(self.PAD + y), w, h)

    def _set_card_y(self, y):
        self.pos[self.TODAY] = (0, y)
        if self.show_card:
            self.overview.setGeometry(0, round(self.PAD + y), OV_W, self.sz[self.TODAY][1])

    def _place_card(self):
        if self.drag and self.drag.get("kind") == "card" and self.drag.get("on"):
            return                                # გადატანისას ბარათს თავად მართავს დრაივერი
        self._set_card_y(self._card_target_y())

    def _apply(self, sid, x, y):
        if sid == self.TODAY:
            self._set_card_y(y)
        else:
            self._put_sec(sid, x, y)

    # ------------------------------------------------ გადათრევა
    def press(self, sid, gx, gy):
        """sid — ბარათი (TODAY) ან განყოფილება. ბარათი მხოლოდ ვერტიკალურად გადაიტანება."""
        local = self.mapFromGlobal(QPoint(round(gx), round(gy)))
        ox, oy = self.pos.get(sid, (0, 0))
        if sid == self.TODAY:
            self.drag = {"kind": "card", "sid": sid, "members": [sid], "gx": gx, "gy": gy, "on": False,
                         "grab_y": local.y() - (self.PAD + oy)}
        else:
            self.drag = {"kind": "sec", "sid": sid, "members": [sid], "gx": gx, "gy": gy, "on": False,
                         "grab": (local.x() - self.x0 - ox, local.y() - (self.PAD + oy)), "rel": {sid: 0}}

    def motion(self, gx, gy):
        d = self.drag
        if not d:
            return
        if not d["on"]:
            if abs(gx - d["gx"]) + abs(gy - d["gy"]) < 6:           # მცირე ძვრა — ჯერ არ ითვლება გადათრევად
                return
            d["on"] = True
            d["tt"] = time.perf_counter()
            self.tw.clear()
            if d["kind"] == "sec":
                d["base"] = self._units([s for s in self.order if s not in d["members"]])
                self.secs[d["sid"]].raise_()
            else:
                self.overview.raise_()
        local = self.mapFromGlobal(QPoint(round(gx), round(gy)))
        if d["kind"] == "card":
            room = self._card_max()
            d["fy"] = min(max(local.y() - d["grab_y"] - self.PAD, -24), room + 24)   # მხოლოდ ვერტიკალურად
        else:
            w, h = self._unit_size(d["members"])
            room_x = max(0, self.lane - w)
            room_y = max(0, self.height() - 2 * self.PAD - h)
            gx_, gy_ = d["grab"]
            d["fx"] = min(max(local.x() - self.x0 - gx_, -24), room_x + 24)
            d["fy"] = min(max(local.y() - gy_ - self.PAD, -24), room_y + 24)
        self._kick()

    def _targets(self, d):
        """გადათრეული განყოფილება იმ ადგილზე ჩაჯდება, სადაც მისი ზედა-მარცხენა კუთხე ყველაზე ახლოსაა.
        ყველა შესაძლო ჩასმისთვის ვითვლით განლაგებას და ვირჩევთ უახლოესს."""
        members = d["members"]
        first = members[0]
        base = d["base"]
        best = None
        for k in range(len(base) + 1):
            cand = base[:k] + [members] + base[k:]
            pos, width, bottom = self.layout_units(cand, self.lane)
            x, y = pos[first]
            dist = (x - d["fx"]) ** 2 + (y - d["fy"]) ** 2
            if best is None or dist < best[0]:
                best = (dist, cand, pos, width, bottom)
        _dist, cand, pos, width, bottom = best
        d["cand"] = cand
        out = dict(pos)
        for m in members:                          # გადათრეული — მაუსთან, ადგილს არ ელოდება
            out[m] = (d["fx"] + d["rel"][m], d["fy"])
        return out, width, bottom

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
            dt = max(0.001, now - d["tt"])
            d["tt"] = now
            k = 1 - math.exp(-dt / self.FOLLOW)
            if d["kind"] == "sec":
                targets, _width, bottom = self._targets(d)
                for sid, (tx, ty) in targets.items():
                    if sid in d["members"]:
                        self._put_sec(sid, tx, ty)
                    else:
                        cx, cy = self.pos.get(sid, (tx, ty))
                        self._put_sec(sid, tx if abs(tx - cx) < 0.5 else cx + (tx - cx) * k,
                                      ty if abs(ty - cy) < 0.5 else cy + (ty - cy) * k)
                self._bottom = max(self._bottom, bottom)     # გადათრევისას დაფა იზრდება, აშვებისას ზომას ისევ დააყენებს
                self._size()
            else:
                cur = self.pos.get(self.TODAY, (0, d["fy"]))[1]
                fy = d["fy"]
                self._set_card_y(fy if abs(fy - cur) < 0.5 else cur + (fy - cur) * k)
        for sid, (ax, ay, bx, by, t0, ms) in list(self.tw.items()):
            kk = min(1.0, (now - t0) * 1000 / ms)
            e = 1 - (1 - kk) ** 3
            self._apply(sid, ax + (bx - ax) * e, ay + (by - ay) * e)
            if kk >= 1:
                del self.tw[sid]
        if self.card_y is None and self.TODAY not in self.tw and not (d and d.get("kind") == "card" and d.get("on")):
            self._set_card_y(self.pos.get(self.CONFIG, (0, 0))[1])     # ბარათი კონფიგურაციას მისდევს
        if busy or self.tw:
            # dwm_flush თავად ელოდება ეკრანს; დამატებითი პაუზა მხოლოდ მაშინ, თუ ის არ ელოდა
            self.timer.start(0 if synced and gap > 0.006 else 12)

    def release(self):
        d, self.drag = self.drag, None
        if not d or not d.get("on"):
            return
        now = time.perf_counter()
        if d["kind"] == "card":
            cfg_y = self.pos.get(self.CONFIG, (0, 0))[1]
            fy = d.get("fy", self.pos.get(self.TODAY, (0, cfg_y))[1])
            if abs(fy - cfg_y) <= self.SNAP:
                self.card_y = None                          # კონფიგურაციას მიუბრუნდა
                target = cfg_y
            else:
                self.card_y = round(min(max(0, fy), self._card_max()))
                target = self.card_y
            cur = self.pos.get(self.TODAY, (0, target))
            if cur[1] != target:
                self.tw[self.TODAY] = (cur[0], cur[1], 0, target, now, self.SETTLE_MS)
            self.settings["home_card_y"] = self.card_y
            ud.save_settings(self.settings)
            self._kick()
            return
        if "cand" not in d:                         # აშვება ჯერ კადრის გაანგარიშებამდე — ადგილს ახლავე ვიანგარიშებთ
            self._targets(d)
        cand = d["cand"]
        self.order = [m for unit in cand for m in unit]
        pos, _width, bottom = self.layout_units(cand, self.lane)
        self._bottom = bottom
        for sid, (x, y) in pos.items():
            cur = self.pos.get(sid, (x, y))
            if cur != (x, y):
                self.tw[sid] = (cur[0], cur[1], x, y, now, self.SETTLE_MS)
        self._size()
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
        """„დღეს“ ბარათი ჩანს მხოლოდ მაშინ, თუ მის გვერდით ფილები ეტევა; დარჩენილ სივრცეში განყოფილებები იშლება."""
        self.board.set_viewport(self.width() - 46 - 14)      # მარცხენა/მარჯვენა ველი და გადახვევის ზოლი

    def refresh_reminders(self):
        self.board.overview.refresh(reminders.load())


__all__ = ["HomeScreen", "icons"]
