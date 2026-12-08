# -*- coding: utf-8 -*-
"""ქეისის ეკრანების საერთო საფუძველი: ფორმის ბარათი, „ახალი ქეისი“ რბილი გასუფთავებით და 10-წამიანი
„დაბრუნებით“, შენახვის ადგილის არჩევა. ბრძანების, ურბანულის და განმცხადებლის ეკრანები ამას იყენებს."""
import os
import traceback

from PySide6.QtCore import QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from . import palette as P
from .extras import UndoRing
from .fields import ComboField, reset_history
from .screens import StageScreen
from .widgets import Button, Card, Label, rrect
from .work import log_error

MANUAL = "✎ ხელით"


class FormCard(Card):
    """ბარათი ფერადი ზოლით და სათაურით; header — სათაურის სტრიქონი, v — შიგთავსი."""

    def __init__(self, title, color, parent=None):
        super().__init__(parent, stripe=color)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(15, 13, 15, 13)
        self.v.setSpacing(0)
        self.header = QHBoxLayout()
        self.header.setSpacing(10)
        self.title_label = Label(title, color, pt=12, bold=True)
        self.header.addWidget(self.title_label)
        self.header.addStretch(1)
        self.v.addLayout(self.header)


class PreviewBox(QWidget):
    """ცოცხალი გადახედვა — როგორ ჩაიწერება დოკუმენტში."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        self.label = Label("", P.NAVY, "#F2F6FD", wrap=True)
        v.addWidget(self.label)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 8), QColor(P.bg("#F2F6FD")))
        p.end()


def ask_docx_path(win, title, initial):
    path, _ = QFileDialog.getSaveFileName(win, title, initial, "Word (*.docx)")
    if not path:
        return ""
    path = os.path.normpath(path)
    return path if os.path.splitext(path)[1] else path + ".docx"


class CaseScreen(StageScreen):
    """ქვეკლასი აწვდის: snapshot() → {"has_files": …}, fade_items(), before_clear(), _new_case(),
    _restore_case(snap) და self.scroll-ს."""
    UNDO_SEC = 10
    CLEAR_MS = 380

    def __init__(self, win, key):
        self.clearing = False
        self.ring = None
        self._pair = None
        super().__init__(win, key)

    def head_extra(self, layout):
        layout.addSpacing(6)
        self.nc_btn = Button("ახალი ქეისი", self.new_case, "reset", bg=P.HEAD_BTN, active=P.HEAD_BTN_H, padx=12,
                             pady=6, outside=P.NAVY)
        layout.addWidget(self.nc_btn)

    # ------------------------------------------------ ქვეკლასის ნაწილი
    def snapshot(self):
        raise NotImplementedError

    def fade_items(self):
        """(ველები, ნიშნები, წარწერები, გამჭვირვალობის ეფექტები)"""
        raise NotImplementedError

    def before_clear(self):
        pass

    def _new_case(self):
        raise NotImplementedError

    def _restore_case(self, snap):
        raise NotImplementedError

    # ------------------------------------------------ „ახალი ქეისი“ / „დაბრუნება“
    def new_case(self):
        if self.clearing:
            return
        snap = self.snapshot()
        self.smooth_clear(lambda: (self._new_case(), self._offer_undo(snap)))

    def smooth_clear(self, then):
        """ჯერ ფორმა რბილად ადის თავში, შემდეგ შიგთავსი (ველები, ნიშნები, ფაილები, გადახედვა) ერთი საერთო
        ანიმაციით ქრება და მხოლოდ ამის შემდეგ სუფთავდება — „თავიდან ჩატვირთვის“ შეგრძნების გარეშე."""
        self.clearing = True
        self.before_clear()

        def fade():
            fields, chips, labels, effects = self.fade_items()
            edits = [e.edit if isinstance(e, ComboField) else e for e in fields]
            fills = [(w, w.fill) for w in fields if getattr(w, "fill", "#FFFFFF") != "#FFFFFF"]
            for w, _ in fills:
                w._tween.stop()
            an = QVariantAnimation(self)
            an.setDuration(self.CLEAR_MS)
            an.setStartValue(0.0)
            an.setEndValue(1.0)

            def step(t):
                e = t * t * (3 - 2 * t)
                alpha = int(round(255 * (1 - e)))
                for w in edits + labels:
                    pal = w.palette()
                    for role in (QPalette.Text, QPalette.WindowText):
                        c = QColor(pal.color(role))
                        c.setAlpha(alpha)
                        pal.setColor(role, c)
                    w.setPalette(pal)
                for w, c0 in fills:
                    w.set_fill(P.mix(c0, "#FFFFFF", e))
                for chip in chips:
                    chip.alpha = 1 - e
                    chip.update()
                for eff in effects:
                    eff.setOpacity(1 - e)

            def finish():
                try:
                    then()
                    reset_history(self)
                except Exception:
                    log_error(traceback.format_exc())
                finally:
                    for w in edits + labels:      # ცარიელ ველებს ტექსტის ჩვეული ფერი უბრუნდება
                        try:
                            w.retheme()
                        except RuntimeError:      # წაშლილი კონფიგურაციის ველი
                            pass
                    self.clearing = False
            an.valueChanged.connect(step)
            an.finished.connect(finish)
            an.start()

        if self.scroll.verticalScrollBar().value() > 1:
            self.scroll.scroll_to(0)

            def wait(n=0):
                if self.scroll.verticalScrollBar().value() <= 1 or n > 60:
                    self.scroll.to_top()
                    fade()
                else:
                    QTimer.singleShot(16, lambda: wait(n + 1))
            wait()
        else:
            fade()

    def _offer_undo(self, snap):
        """„ახალი ქეისის“ შემდეგ 10 წამით „დაბრუნება“. ღილაკი ადგილზე რჩება (უხილავი) — ზოლში არაფერი იძვრის."""
        self._end_undo(instant=True)
        if not snap["has_files"]:
            return

        def restore():
            self._end_undo()
            self._restore_case(snap)
            reset_history(self)
        ring = UndoRing(self.head, self.nc_btn, self.UNDO_SEC, restore, self._end_undo, tip="ქეისის დაბრუნება")
        self.ring = ring
        self.nc_btn.setEnabled(False)
        self._fade_pair(self.nc_btn.set_alpha, ring.set_alpha)

    def _fade_pair(self, out_fn, in_fn, ms=320, done=None):
        an = QVariantAnimation(self)
        an.setDuration(ms * 2)
        an.setStartValue(0.0)
        an.setEndValue(2.0)

        def step(v):
            try:
                if v < 1:
                    out_fn(1 - v)
                else:
                    out_fn(0.0)
                    in_fn(v - 1)
            except RuntimeError:                 # რგოლი უკვე წაშლილია
                an.stop()
        an.valueChanged.connect(step)
        if done:
            an.finished.connect(done)
        an.start()
        self._pair = an

    def _end_undo(self, instant=False):
        ring, self.ring = self.ring, None
        if ring is None:
            return
        if self._pair is not None:
            self._pair.stop()

        def gone():
            ring.hide()
            ring.deleteLater()
        self.nc_btn.setEnabled(True)
        if instant:
            gone()
            self.nc_btn.set_alpha(1.0)
        else:
            ring.timer.stop()
            self._fade_pair(ring.set_alpha, self.nc_btn.set_alpha, done=gone)
