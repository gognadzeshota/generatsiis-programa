# -*- coding: utf-8 -*-
"""docflow-ის მომზადების მიმდინარეობა: პატარა ბარათი პროგრამის შიგნით (Chrome ამ დროს ფონურად მუშაობს).
ბარათი პროგრამას არ ბლოკავს, სათაურით გადაიწევა; ✕ — იმალება, მომზადება გრძელდება."""
import math
import threading
import time

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QVBoxLayout, QWidget

from . import palette as P
from . import winutil
from .widgets import Button, IconView, Label, font, paint_card, rrect
from .windows import CloseButton, Toast

RED = "#B4232A"


class _BusyBar(QWidget):
    """განუსაზღვრელი ხანგრძლივობის ზოლი."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(4)
        self.t0 = time.perf_counter()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(16)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.fillPath(rrect(r, 2), QColor(P.bg(P.mix(P.BLUE, "#FFFFFF", 0.82))))
        t = ((time.perf_counter() - self.t0) / 1.4) % 1.0
        k = 0.5 - 0.5 * math.cos(math.pi * t)
        w = r.width() * 0.28
        x = -w + (r.width() + w) * k
        p.setClipPath(rrect(r, 2))
        p.fillPath(rrect(QRectF(x, 0, w, r.height()), 2), QColor(P.bg(P.BLUE)))
        p.end()


class _Head(QWidget):
    """სათაური, რომლითაც ბარათი გადაიწევა."""

    def __init__(self, card):
        super().__init__(card)
        self.card, self._d = card, None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._d = e.globalPosition().toPoint() - self.card.pos()
        e.accept()

    def mouseMoveEvent(self, e):
        if self._d is not None:
            self.card.moved = True
            self.card.move(self.card.clamp(e.globalPosition().toPoint() - self._d))

    def mouseReleaseEvent(self, e):
        self._d = None
        e.accept()


class DocflowProgress(QWidget):
    REVEAL_SEC = 2               # რამდენ წამში იხსნება Chrome დასრულების შემდეგ
    W = 470
    S = 14                       # ჩრდილის ადგილი ბარათის გარშემო

    def __init__(self, win, number, steps):
        super().__init__(win)
        self.win, self.number = win, number
        self.on_stop = None
        self.on_restart = None
        self.dead = False
        self.moved = False
        self.cur = -1
        self._reveal_fn = None
        self._count = 0
        self._counter = QTimer(self)
        self._counter.timeout.connect(self._tick)

        self.box = QWidget(self)
        self.box.paintEvent = self._paint_box
        v = QVBoxLayout(self.box)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        head = _Head(self)
        h = QHBoxLayout(head)
        h.setContentsMargins(16, 14, 14, 8)
        h.setSpacing(10)
        self.icon = IconView("upload", 18, P.BLUE, badge=P.mix(P.BLUE, P.CARD, 0.88), pad=6)
        h.addWidget(self.icon)
        self.title = Label(f"docflow-ში მზადდება: {number}", P.NAVY, pt=12, bold=True)
        h.addWidget(self.title)
        h.addStretch(1)
        x = CloseButton(self.hide)
        x.tip = "დამალვა (მომზადება გაგრძელდება)"
        h.addWidget(x)
        v.addWidget(head)

        body = QVBoxLayout()
        body.setContentsMargins(18, 0, 18, 14)
        body.setSpacing(0)
        self.rows = []
        for t in steps:
            r = QHBoxLayout()
            r.setContentsMargins(0, 2, 0, 2)
            r.setSpacing(8)
            ic = IconView("ring", 14, P.MUTED)
            lb = Label(t, P.MUTED)
            r.addWidget(ic)
            r.addWidget(lb)
            r.addStretch(1)
            body.addLayout(r)
            self.rows.append((ic, lb))
        body.addSpacing(12)
        self.bar = _BusyBar()
        body.addWidget(self.bar)
        body.addSpacing(6)
        text_w = self.W - 38
        self.msg = Label("იწყება…", P.MUTED, pt=9, wrap=True)
        self.msg.setFixedWidth(text_w)
        body.addWidget(self.msg)
        body.addSpacing(6)
        self.note = Label("შეგიძლიათ პროგრამა ჩაკეცოთ და სხვა საქმე გააკეთოთ — დასრულებისას შეგატყობინებთ.", P.MUTED,
                          pt=8, wrap=True)
        self.note.setFixedWidth(text_w)
        body.addWidget(self.note)
        body.addSpacing(12)
        self.btns = QHBoxLayout()
        self.btns.setSpacing(8)
        self.btns.addStretch(1)
        body.addLayout(self.btns)
        v.addLayout(body)
        self._buttons = []
        self._set_buttons([("შეჩერება", self._stop, "x", "#9AA9BC"), ("თავიდან", self._restart, "reset", "#2C4D78"),
                           ("ჩაკეცვა", self.win.showMinimized, "download", "#2C4D78")])
        win.installEventFilter(self)
        self.show()
        self.raise_()
        self.fit()
        eff = QGraphicsOpacityEffect(self.box)
        self.box.setGraphicsEffect(eff)
        an = QVariantAnimation(self)
        an.setDuration(180)
        an.setStartValue(0.0)
        an.setEndValue(1.0)
        an.valueChanged.connect(eff.setOpacity)
        an.finished.connect(lambda: self.box.setGraphicsEffect(None))
        eff.setOpacity(0.0)
        an.start()

    # ------------------------------------------------ ზომა / მდებარეობა / ხატვა
    def fit(self):
        if self.dead:
            return
        lay = self.box.layout()
        self.box.setFixedWidth(self.W)
        # გადატანილი ტექსტის სიმაღლე ხელით: განლაგება მას ტექსტის შეცვლისას ვერ ითვლიდა და ბოლო ხაზი იჭრებოდა
        for lb in (self.msg, self.note):
            lb.setMinimumHeight(0)
            lb.setMaximumHeight(16777215)
            lb.setFixedHeight(lb.heightForWidth(self.W - 38))
        lay.activate()
        h = lay.heightForWidth(self.W) if lay.hasHeightForWidth() else lay.sizeHint().height()
        self.box.setFixedHeight(h)
        self.box.move(self.S, self.S)
        self.resize(self.W + 2 * self.S, h + 2 * self.S)
        if self.moved:
            self.move(self.clamp(self.pos()))
        else:
            self.move(max(0, (self.win.width() - self.width()) // 2), max(0, (self.win.height() - self.height()) // 3))
        self.update()

    def clamp(self, p):
        return QPoint(max(-self.S + 4, min(p.x(), self.win.width() - self.width() + self.S - 4)),
                      max(-self.S + 4, min(p.y(), self.win.height() - self.height() + self.S - 4)))

    def eventFilter(self, obj, e):
        if obj is self.win and e.type() == QEvent.Resize and not self.dead:
            QTimer.singleShot(0, self.fit)
        return False

    def _paint_box(self, e):
        p = QPainter(self.box)
        paint_card(p, self.box.rect(), 12, P.CARD, P.POP_BORDER)
        p.end()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QRectF(self.box.geometry())
        base = 22 if P.is_dark() else 11
        p.setBrush(Qt.NoBrush)
        for i in range(1, 13):
            p.setPen(QPen(QColor(0, 0, 0, round(base * (1 - i / 13) ** 2)), 1.6))
            p.drawPath(rrect(g.adjusted(-i, -i + 4, i, i + 4), 12 + i))
        p.end()

    def mousePressEvent(self, e):
        e.accept()

    def wheelEvent(self, e):
        e.accept()

    def reopen(self):
        if not self.dead:
            self.show()
            self.raise_()
            self.fit()

    def close_card(self):
        if self.dead:
            return
        self.dead = True
        self._counter.stop()
        self.bar.timer.stop()
        self.win.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    # ------------------------------------------------ ღილაკები
    def _set_buttons(self, items):
        """items — მარცხნიდან მარჯვნივ: (წარწერა, მოქმედება, ხატულა, ფერი)."""
        for b in self._buttons:
            b.hide()
            self.btns.removeWidget(b)
            b.deleteLater()
        self._buttons = []
        for text, cmd, icon, color in items:
            b = Button(text, cmd, icon, bg=color, active=P.mix(color, "#000000", 0.1), padx=14, pady=6)
            self.btns.addWidget(b)
            b.show()          # მაშინვე — თორემ განლაგება ზომის დათვლისას ახალ ღილაკს ვერ ხედავს და მერე „ჭყლეტს“
            self._buttons.append(b)

    def _stop(self):
        if self.on_stop:
            self.on_stop()
        self.message("ვაჩერებ…")

    def _restart(self):
        if self.on_restart:
            self.on_restart()

    # ------------------------------------------------ მიმდინარეობა
    def step(self, i):
        if self.dead:
            return
        for j, (ic, lb) in enumerate(self.rows):
            if j < i:
                ic.name, ic.color = "check", P.GREEN
                lb.setFont(font(10))
                lb.set_color(P.TEXT)
            elif j == i:
                ic.name, ic.color = "clock", P.BLUE
                lb.setFont(font(10, True))
                lb.set_color(P.NAVY)
            ic.update()
        self.cur = i

    def message(self, m):
        if self.dead:
            return
        if m.startswith("LOGIN:"):               # საჭიროა მომხმარებელი — ყურადღება
            self.msg.set_color(RED)
            self.msg.setText("➜ " + m[6:])
            self._attention()
        else:
            self.msg.set_color(P.MUTED)
            self.msg.setText(m)
        self.fit()

    def _attention(self):
        winutil.bring_up(self.win)
        self.reopen()
        winutil.beep()
        winutil.flash(self.win)

    def _finish(self, color, title):
        self.bar.timer.stop()
        self.bar.hide()
        self.title.set_color(color)
        self.title.setText(title)
        self.icon.name = "check" if color == P.GREEN else "x_circle"
        self.icon.color, self.icon.badge = color, P.mix(color, P.CARD, 0.88)
        self.icon.update()

    def done(self, report, reveal):
        """დასრულება. მომხმარებელი პროგრამაშია → მოკლე ათვლა და Chrome თავად იხსნება (გაუქმება შეიძლება).
        სხვა საქმითაა დაკავებული → კუთხეში შეტყობინება „გახსნა“ ღილაკით: Chrome მხოლოდ მისი სურვილით იხსნება."""
        if self.dead:
            return
        self.step(len(self.rows))
        self._finish(P.GREEN, "docflow მზადაა")
        # ანგარიშის გაფრთხილებები (⚠ რამდენიმე ჩანაწერი, ⚠ ფაილის სახელი) — ბარათში რჩება
        warns = "\n".join(x for x in (report or "").splitlines() if x.startswith("⚠"))
        if warns:
            self.msg.set_color("#A34A00")
            self.msg.setText(warns)
        else:
            self.msg.hide()
        self._reveal_fn = reveal
        self._count = self.REVEAL_SEC
        here = winutil.user_here(self.win)
        winutil.beep()
        winutil.flash(self.win)
        self.reopen()
        if here:
            self._set_buttons([("არა, მოგვიანებით", self._cancel_count, None, "#9AA9BC"),
                               ("Chrome ახლავე", self._reveal, "open", P.BLUE)])
            self._tick()
            self._counter.start(1000)
        else:
            self._note("Chrome გაიხსნება, როცა „გახსნას“ დააჭერთ.")
            self._set_buttons([("დახურვა", self.close_card, None, "#9AA9BC"),
                               ("Chrome-ში გახსნა", self._reveal, "open", P.BLUE)])
            Toast("✔  docflow მზადაა", f"{self.number} — შეამოწმეთ და „დაფიქსირება“ თავად დააჭირეთ.", P.GREEN,
                  "გახსნა", self._reveal, action_icon="open")
        self.fit()

    def _note(self, text, color=P.MUTED):
        self.note.set_color(color)
        self.note.setText(text)
        self.fit()

    def _cancel_count(self):
        self._counter.stop()
        self._note("Chrome-ს მაშინ გავხსნი, როცა „Chrome ახლავე“-ს დააჭერთ.")
        self._set_buttons([("დახურვა", self.close_card, None, "#9AA9BC"),
                           ("Chrome ახლავე", self._reveal, "open", P.BLUE)])

    def _tick(self):
        if self.dead:
            return
        if self._count <= 0:
            self._reveal()
            return
        self._note(f"Chrome გაიხსნება {self._count} წამში…", P.BLUE)
        self._count -= 1

    def _reveal(self):
        self._counter.stop()
        fn = self._reveal_fn
        if fn is None:
            return
        if not self.dead:
            self._note("Chrome-ის ფანჯარა გაიხსნა.")
            self._set_buttons([("დახურვა", self.close_card, None, "#9AA9BC"),
                               ("Chrome ახლავე", self._reveal, "open", P.BLUE)])
        winutil.allow_any_foreground()
        win = self.win

        def run():
            try:
                fn()
            except Exception as e:
                win.after(0, lambda e=e: None if self.dead else self._note(f"Chrome ვერ გამოვაჩინე: {e}", RED))
        threading.Thread(target=run, daemon=True).start()

    def show_me(self):
        winutil.bring_up(self.win)
        self.reopen()

    def failed(self, err, reveal):
        if self.dead:
            return
        if 0 <= self.cur < len(self.rows):
            ic = self.rows[self.cur][0]
            ic.name, ic.color = "x_circle", RED
            ic.update()
        self._finish(RED, "docflow — ვერ დასრულდა")
        self.msg.set_color(RED)
        self.msg.setText(err)
        self._reveal_fn = reveal
        self._note("„თავიდან“ — Chrome ითიშება და მომზადება სუფთად იწყება (პროგრამის დახურვა საჭირო არ არის).")
        self._set_buttons([("დახურვა", self.close_card, None, "#9AA9BC"),
                           ("Chrome-ის ჩვენება", self._reveal, "open", "#2C4D78"),
                           ("თავიდან", self._restart, "reset", P.BLUE)])
        here = winutil.user_here(self.win)
        winutil.beep()
        winutil.flash(self.win)
        self.reopen()
        if not here:
            Toast("✖  docflow — ვერ დასრულდა", f"{self.number} — დეტალები პროგრამაშია.", RED, "ნახვა",
                  self.show_me)
