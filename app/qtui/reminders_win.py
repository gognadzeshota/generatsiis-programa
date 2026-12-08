# -*- coding: utf-8 -*-
"""შეხსენებები — ურბანულისთვის გაგზავნილი წერილების პასუხის ვადები (reminders.py).
სტრიქონი: № | ქეისის სახელი (შესწორებადი) | განცხადების ნომერი | განცხადებაზე პასუხი | ურბანულის ვადა |
✓ პასუხი მოვიდა | წაშლა. ≤ 2 დღე — ყვითელი, ვადის დღე და შემდეგ — წითელი, მოპტიჩკული — მწვანე.
წაშლა: ფაილიდან მაშინვე; სტრიქონი 10 წამი ნაცრისფრად რჩება „დაბრუნების“ რგოლით. ლოგიკა v60-ისაა."""
import os

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

import reminders
import userdata as ud

from . import palette as P
from .extras import RCheck, UndoRing
from .fields import LineField, _transparent_base
from .widgets import Button, IconView, Label, Line, ScrollArea, font, rrect
from .windows import ModernWindow

# სტრიქონის ფერები: (სტრიქონის ფონი, ჩარჩო, დღეების აბის ფონი, აბის ტექსტი)
REM_COLORS = {
    "normal": (P.CARD, P.BORDER, P.FEE_BG, P.NAVY),
    "unknown": (P.CARD, P.BORDER, "#F3F5F8", P.MUTED),
    "yellow": ("#FFF7E0", "#F1D58E", "#F5C451", "#5C3B00"),
    "red": ("#FDECEC", "#F2B8B8", "#E5484D", "#FFFFFF"),
    "done": ("#EAF7EF", "#B9E2C8", P.GREEN, "#FFFFFF"),
    "ghost": ("#F6F7F9", "#E3E7ED", "#ECEFF3", "#A3ADBA"),
}
#   სვეტების სიგანე (სათაურშიც და სტრიქონშიც ერთი): №, სახელი (იწელება), ნომერი, პასუხი, ვადა, ✓, ნაგავი, რგოლი
W_NUM, W_QN, W_ANS, W_DAYS, W_CHECK, W_TRASH, W_RING = 40, 190, 160, 160, 52, 52, 40
UNDO_SEC = 10
MAX_ROWS = 8
SCROLLBAR_W = 10             # ScrollArea-ს ზოლის სიგანე (widgets.py-ის სტილში)


def _ring(slot, secs, on_undo, on_expire, bg):
    ring = UndoRing(slot, None, secs, on_undo, on_expire,
                    colors=(P.bg("#D6E2F5"), P.fg(P.BLUE, bg), P.fg(P.BLUE, bg)))
    ring.move((slot.width() - ring.width()) // 2, (slot.height() - ring.height()) // 2)
    ring.set_alpha(1.0)
    return ring


def _drop(widget):
    if widget is not None:
        widget.hide()
        widget.deleteLater()


def _centered(w, widget):
    box = QWidget()
    box.setFixedWidth(w)
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.addStretch(1)
    h.addWidget(widget)
    h.addStretch(1)
    return box


def _cell(text, w, color=P.TEXT, pt=10, bold=False, align=Qt.AlignCenter):
    lb = Label(text, color, pt=pt, bold=bold)
    lb.setFixedWidth(w)
    lb.setAlignment(align | Qt.AlignVCenter)
    return lb


class _DaysPill(QWidget):
    """„N დღე / ხვალ / დღეს / გასულია…“ — ტექსტი და ფერი ადგილზე იცვლება."""

    def __init__(self):
        super().__init__()
        self.text, self.pbg, self.pfg, self.tip = "", P.FEE_BG, P.NAVY, ""
        self.setFixedSize(150, 22)

    def set(self, text, bg, fg):
        self.text, self.pbg, self.pfg = text, bg, fg
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(font(9, True))
        w = max(118, p.fontMetrics().horizontalAdvance(self.text) + 18)
        r = QRectF((self.width() - w) / 2, 1, w, self.height() - 2)
        p.fillPath(rrect(r, 8), QColor(P.bg(self.pbg)))
        p.setPen(QColor(P.fg(self.pfg, self.pbg)))
        p.drawText(r, Qt.AlignCenter, self.text)
        p.end()


class _NameField(LineField):
    """ქეისის სახელი: ჩარჩო მხოლოდ აკრეფისას, ფონი — სტრიქონის ფერი."""

    def __init__(self):
        super().__init__(10, expand=True)
        self.color = P.TEXT

    def set_look(self, fill, color):
        self.fill, self.color = fill, color
        self.retheme()

    def retheme(self):
        _transparent_base(self, P.fg(getattr(self, "color", P.TEXT), getattr(self, "fill", P.CARD)))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillPath(rrect(r, 5), QColor(P.bg(self.fill)))
        if self.hasFocus() and not self.isReadOnly():
            p.setPen(QPen(QColor(P.bg(P.BLUE)), 1))
            p.drawPath(rrect(r, 5))
        p.end()
        QLineEdit.paintEvent(self, e)


class RemRow(QWidget):
    """ერთი შეხსენების სტრიქონი. ფერი იცვლება ადგილზე (ხელახლა აგების გარეშე — მოპტიჩკვისას არაფერი ხტება)."""

    def __init__(self, dlg, idx, item):
        super().__init__()
        self.dlg, self.item = dlg, item
        self.ghost = False
        self.ring = None
        self.row_bg, self.row_bd = P.CARD, P.BORDER
        h = QHBoxLayout(self)
        h.setContentsMargins(1, 7, 1, 7)
        h.setSpacing(0)
        self.num = _cell(str(idx), W_NUM, P.MUTED, pt=9, bold=True)
        h.addWidget(self.num)
        h.addSpacing(4)
        self.ent = _NameField()
        self.ent.set_value(item.get("name", ""))
        self.ent.history.reset()
        self.ent.editingFinished.connect(self.save_name)
        self.ent.returnPressed.connect(self.ent.clearFocus)
        h.addWidget(self.ent, 1)
        h.addSpacing(10)
        self.qn = _cell(item.get("qn", "") or "—", W_QN)
        h.addWidget(self.qn)
        self.ans = _cell(item.get("answer_by") or "—", W_ANS, P.NAVY)
        self.ans.tip = "განცხადებას პასუხი ამ დღემდე უნდა გაეცეს (საფასურის მიხედვით, სამუშაო დღეებით)"
        h.addWidget(self.ans)
        self.pill = _DaysPill()
        h.addWidget(_centered(W_DAYS, self.pill))
        self.chk = RCheck(bool(item.get("done")), self._toggle)
        self.chk.tip = "პასუხი მოვიდა"
        h.addWidget(_centered(W_CHECK, self.chk))
        self.trash = Button("", self._delete, "trash", bg="#F3F5F9", active="#FBE4E4", fg="#B42318", padx=6, pady=5)
        self.trash.tip = "წაშლა"
        h.addWidget(_centered(W_TRASH, self.trash))
        self.slot = QWidget()
        self.slot.setFixedSize(W_RING, UndoRing.SIZE)
        h.addWidget(self.slot)
        self.apply()

    def set_number(self, n):
        self.num.setText(str(n))

    def state(self):
        return "ghost" if self.ghost else reminders.state(self.item)

    def apply(self):
        st = self.state()
        bg, bd, pb, pf = REM_COLORS[st]
        self.row_bg, self.row_bd = bg, bd
        grey = "#A3ADBA"
        self.num.set_color("#B5BEC9" if self.ghost else P.MUTED, bg)
        self.qn.set_color(grey if self.ghost else P.TEXT, bg)
        self.ans.setText(self.item.get("answer_by") or "—")
        self.ans.set_color(grey if self.ghost else P.NAVY, bg)
        self.ent.set_look(bg, grey if self.ghost else P.TEXT)
        self.ent.setReadOnly(self.ghost)
        self.pill.set(reminders.days_text(self.item), pb, pf)
        self.pill.tip = f"ურბანულისთვის მიცემული ვადა (წერილში): {self.item.get('deadline') or '—'}"
        self.trash.bg = P.mix(bg, "#000000", 0.035) if bg != P.CARD else "#F3F5F9"
        self.trash.outside = bg
        self.trash.setEnabled(not self.ghost)
        self.update()

    def retheme(self):
        self.apply()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillPath(rrect(r, 10), QColor(P.bg(self.row_bg)))
        p.setPen(QPen(QColor(P.bg(self.row_bd)), 1))
        p.drawPath(rrect(r, 10))
        p.end()

    def mouseDoubleClickEvent(self, e):
        path = self.item.get("path")
        if e.button() == Qt.LeftButton and path and os.path.isfile(path):
            ud.open_path(path)

    def save_name(self):
        v = self.ent.text().strip()
        if self.ghost or v == (self.item.get("name") or ""):
            return
        self.item["name"] = v
        self.item["name_manual"] = True
        reminders.update(self.item["id"], name=v, name_manual=True)
        self.dlg.win.reminders_changed(skip=self.dlg)

    def _toggle(self, val):
        if self.ghost:
            self.chk.set_value(bool(self.item.get("done")))
            return
        self.item["done"] = bool(val)
        reminders.update(self.item["id"], done=bool(val))
        self.apply()
        self.dlg.win.reminders_changed(skip=self.dlg)

    def _delete(self):
        if not self.ghost:
            self.dlg.delete_row(self)

    def set_ghost(self, on):
        self.ghost = on
        self.apply()

    def show_ring(self, on_undo, on_expire):
        self.hide_ring()
        self.ring = _ring(self.slot, UNDO_SEC, on_undo, on_expire, self.row_bg)

    def hide_ring(self):
        ring, self.ring = self.ring, None
        if ring is not None:
            ring.timer.stop()
            _drop(ring)


class RemindersWindow(ModernWindow):
    def __init__(self, win):
        super().__init__(win, "შეხსენებები", "bell", "#E5484D", width=1000, subtitle="ურბანულის პასუხის ვადები")
        foot = self.footer()
        for st, text in (("yellow", "2 დღე ან ნაკლები"), ("red", "ვადის დღე"), ("done", "პასუხი მოვიდა")):
            dot = QWidget()
            dot.setFixedSize(16, 12)
            dot.paintEvent = lambda e, w=dot, c=REM_COLORS[st][2]: self._dot(w, c)
            foot.addWidget(dot)
            foot.addWidget(Label(text, P.MUTED, pt=9))
            foot.addSpacing(10)
        foot.addStretch(1)
        foot.addWidget(Label("ორმაგი დაწკაპუნება — წერილის გახსნა", P.MUTED, pt=9))

        b = self.body_layout
        # სათაურები — ზუსტად სტრიქონის სვეტების თავზე (სიმეტრია); ბოლოს — „ყველას წაშლა“ + დაბრუნება
        head = QWidget()
        h = QHBoxLayout(head)
        self.head_layout = h
        h.setContentsMargins(1, 0, 1, 0)
        h.setSpacing(0)
        h.addWidget(_cell("№", W_NUM, P.MUTED, pt=9, bold=True))
        h.addSpacing(4 + LineField.PADX)
        name = Label("ქეისის სახელი", P.MUTED, pt=9, bold=True)
        h.addWidget(name, 1)
        h.addSpacing(10 - LineField.PADX)
        for text, w in (("განცხადების ნომერი", W_QN), ("განცხადებაზე პასუხი", W_ANS), ("ურბანულის ვადა", W_DAYS)):
            h.addWidget(_cell(text, w, P.MUTED, pt=9, bold=True))
        ok = IconView("check", 16, P.MUTED)
        ok.tip = "პასუხი მოვიდა"
        h.addWidget(_centered(W_CHECK, ok))
        self.trash_all = Button("", self.delete_all, "trash", bg="#F3F5F9", active="#FBE4E4", fg="#B42318",
                                padx=6, pady=5)
        self.trash_all.tip = "ყველას წაშლა"
        h.addWidget(_centered(W_TRASH, self.trash_all))
        self.all_slot = QWidget()
        self.all_slot.setFixedSize(W_RING, UndoRing.SIZE)
        h.addWidget(self.all_slot)
        b.addWidget(head)
        b.addSpacing(6)
        b.addWidget(Line())
        b.addSpacing(6)
        self.holder = QWidget()
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        self.holder_layout.setSpacing(0)
        b.addWidget(self.holder)
        self.content = None          # სიის (ან ცარიელი მდგომარეობის) ვიჯეტი
        self.rows = []
        self.list = None
        self.sa = None
        self.pending = {}            # id → (წაშლილი, სტრიქონი)
        self.pending_all = None      # (წაშლილი, სტრიქონები)
        self.all_ring = None
        self.build()
        self.show_window()
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: [r.apply() for r in self.rows])
        self.timer.start(30000)

    @staticmethod
    def _dot(w, color):
        p = QPainter(w)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(w.rect(), 4), QColor(P.bg(color)))
        p.end()

    # ------------------------------------------------ აგება
    def build(self):
        for r in self.rows:
            r.hide_ring()
        if self.content is not None:
            self.holder_layout.removeWidget(self.content)
            _drop(self.content)
        self.rows, self.sa = [], None
        self.pending, self.pending_all = {}, None
        self._hide_all_ring()
        items = reminders.load()
        self.trash_all.setEnabled(bool(items))
        if not items:
            empty = QWidget()
            v = QVBoxLayout(empty)
            v.setContentsMargins(0, 18, 0, 22)
            v.setSpacing(0)
            v.addWidget(IconView("bell", 34, "#B7C2D0"), 0, Qt.AlignHCenter)
            v.addSpacing(8)
            v.addWidget(Label("შეხსენებები ჯერ არ არის", P.NAVY, pt=12, bold=True), 0, Qt.AlignHCenter)
            v.addSpacing(2)
            v.addWidget(Label("ურბანულისთვის წერილის შექმნისას ვადა აქ ავტომატურად დაემატება.", P.MUTED, pt=9),
                        0, Qt.AlignHCenter)
            self.content = empty
            self.holder_layout.addWidget(empty)
            self._align_head()
            return
        inner = QWidget()
        self.list = QVBoxLayout(inner)
        self.list.setSpacing(6)
        for i, it in enumerate(items, 1):
            r = RemRow(self, i, it)
            self.list.addWidget(r)
            self.rows.append(r)
        if len(items) > MAX_ROWS:
            self.list.setContentsMargins(0, 3, 6, 3)
            self.list.addStretch(1)
            self.sa = ScrollArea(inner, P.CARD)
            row_h = self.rows[0].sizeHint().height() + 6
            self.sa.setFixedHeight(min(row_h * MAX_ROWS, max(200, self.win.height() - 220)))
            self.content = self.sa
        else:
            self.list.setContentsMargins(0, 3, 0, 3)
            self.content = inner
        self.holder_layout.addWidget(self.content)
        self._align_head()

    def _align_head(self):
        """გადახვევადი სიის სტრიქონები ზოლისა და მისი ზღვრის სიგანით ვიწროა — სათაურიც ამდენით იწევს (სიმეტრია)."""
        extra = 0
        if self.sa is not None:
            row_h = self.rows[0].sizeHint().height() + 6
            bar = SCROLLBAR_W if len(self.rows) * row_h > self.sa.maximumHeight() else 0
            extra = self.list.contentsMargins().right() + bar
        self.head_layout.setContentsMargins(1, 0, 1 + extra, 0)

    def relayout(self):
        """სტრიქონები დაემატა/მოაკლდა — ბარათის სიმაღლე თავიდან."""
        def go():
            if not self.closing:
                self._place()
        QTimer.singleShot(0, go)

    def refresh(self):
        """გარედან შეიცვალა (ახალი წერილი, შუაღამე) — ფერები/დღეები; შემადგენლობა შეიცვალა → თავიდან აგება."""
        if self.closing:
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

    # ------------------------------------------------ წაშლა / დაბრუნება
    def delete_row(self, r):
        gone = reminders.remove([r.item["id"]])
        r.set_ghost(True)
        self.pending[r.item["id"]] = (gone, r)
        r.show_ring(lambda r=r: self._undo_row(r), lambda r=r: self._expire_row(r))
        self.win.reminders_changed(skip=self)

    def _undo_row(self, r):
        gone, _ = self.pending.pop(r.item["id"], (None, None))
        if gone:
            reminders.restore(gone)
        r.hide_ring()
        r.set_ghost(False)
        self.win.reminders_changed(skip=self)

    def _expire_row(self, r):
        self.pending.pop(r.item["id"], None)
        r.hide_ring()
        self._drop_rows([r])

    def _drop_rows(self, rows):
        for r in rows:
            if r in self.rows:
                self.rows.remove(r)
                self.list.removeWidget(r)
                _drop(r)
        if not self.rows:
            self.build()
        else:
            for i, r in enumerate(self.rows, 1):
                r.set_number(i)
            if self.sa is not None and len(self.rows) <= MAX_ROWS:
                self.list.setContentsMargins(0, 3, 0, 3)
                self.sa.setFixedHeight(len(self.rows) * (self.rows[0].sizeHint().height() + 6))
            self._align_head()
        self.relayout()

    def delete_all(self):
        rows = [r for r in self.rows if not r.ghost]
        if not rows or self.pending_all:
            return
        gone = reminders.remove([r.item["id"] for r in rows])
        for r in rows:
            r.set_ghost(True)
        self.pending_all = (gone, rows)
        self._hide_all_ring()
        self.all_ring = _ring(self.all_slot, UNDO_SEC, self._undo_all, self._expire_all, P.CARD)
        self.win.reminders_changed(skip=self)

    def _hide_all_ring(self):
        ring, self.all_ring = self.all_ring, None
        if ring is not None:
            ring.timer.stop()
            _drop(ring)

    def _undo_all(self):
        pa, self.pending_all = self.pending_all, None
        self._hide_all_ring()
        if pa:
            gone, rows = pa
            reminders.restore(gone)
            for r in rows:
                if r.item["id"] not in self.pending:
                    r.set_ghost(False)
        self.win.reminders_changed(skip=self)

    def _expire_all(self):
        pa, self.pending_all = self.pending_all, None
        self._hide_all_ring()
        if pa:
            self._drop_rows([r for r in pa[1] if r.item["id"] not in self.pending])

    def close_window(self, result=None, instant=False):
        if not self.closing:
            # ბოლო ცვლილება (ველში აკრეფილი სახელი) ინახება; წაშლა უკვე ფაილშია — დაბრუნების ვადა აღარ გრძელდება
            for r in self.rows:
                r.save_name()
                if r.ring is not None:
                    r.ring.timer.stop()
            if self.all_ring is not None:
                self.all_ring.timer.stop()
        super().close_window(result, instant)
