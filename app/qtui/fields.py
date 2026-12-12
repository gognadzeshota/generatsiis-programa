# -*- coding: utf-8 -*-
"""ფორმის ველები: ტექსტის ველი, მრავალხაზიანი ველი, ჩამოსაშლელი, მოსანიშნი, საფასურის ღილაკი, სტატუსის ნიშანი.

ფერები (სტატუსის ფონი) დღისაა — დახატვისას palette თარგმნის, ამიტომ რეჟიმის გადართვას დამატებითი კოდი არ სჭირდება.
Ctrl+C/V/X/A/Z/Y ქართულ განლაგებაზეც მუშაობს (კლავიში ფიზიკური კოდით ამოიცნობა)."""
import sys
import time

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPalette, QPen, QTextCursor, QTextOption
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QLineEdit, QPlainTextEdit,
                               QSizePolicy, QWidget)

from . import icons
from . import palette as P
from .widgets import font, rrect, scrolling
from .windows import PopMenu

ST = {  # სტატუსი: (ველის ფონი, ჩიპის ფონი, ჩიპის ტექსტი)
    "ok": ("#F1FAF4", "#DDF3E5", "#1E7A45"),
    "single": ("#FFFBEA", "#FFF0BF", "#7A5D00"),
    "conflict": ("#FFF3E8", "#FFDDBF", "#A34A00"),
    "missing": ("#FFF1F1", "#FDD8D8", "#B42318"),
    "manual": ("#FFFFFF", "#E4E9FF", "#3A4DB0"),
    "empty": ("#FFFFFF", P.CARD, P.MUTED),
}
GLYPHS = icons.shapes.GLYPHS
FIELD_CHARS = 22            # ველები ერთი სიგანისაა (სიმეტრია) — მისამართის გარდა

_VK = {67: "copy", 86: "paste", 88: "cut", 65: "all", 90: "undo", 89: "redo"}
_LATIN = {Qt.Key_C: "copy", Qt.Key_V: "paste", Qt.Key_X: "cut", Qt.Key_A: "all", Qt.Key_Z: "undo",
          Qt.Key_Y: "redo"}


def ctrl_action(e):
    """Ctrl + ასო → მოქმედება. ქართულ განლაგებაზე Qt.Key ქართული ასოა, ამიტომ Windows-ის ფიზიკური კოდი მოწმდება."""
    mods = e.modifiers()
    if not mods & Qt.ControlModifier or mods & Qt.AltModifier:      # AltGr (Ctrl+Alt) — ასოს აკრეფაა
        return None
    act = _LATIN.get(e.key())
    if act is None and sys.platform == "win32":
        act = _VK.get(e.nativeVirtualKey())
    if act == "undo" and mods & Qt.ShiftModifier:
        act = "redo"
    return act


class History:
    """ველის ცვლილებების ისტორია: Ctrl+Z — უკან, Ctrl+Y — წინ. სწრაფად აკრეფილი ასოები ერთ ნაბიჯად ერთიანდება.
    Qt-ის საკუთარი ისტორია არ გამოდგება: პროგრამულ ჩაწერაზე (ამოცნობა, ჩამოსაშლელი) ის იშლება."""

    def __init__(self, get, put):
        self.get, self.put, self.applying = get, put, False
        self.reset()

    def reset(self):
        self.states, self.i, self.t = [self.get()], 0, 0.0

    def record(self, *_):
        if self.applying:
            return
        val = self.get()
        if val == self.states[self.i]:
            return
        now = time.monotonic()
        del self.states[self.i + 1:]
        if now - self.t < 0.8 and self.i > 0 and abs(len(val) - len(self.states[self.i])) <= 1:
            self.states[self.i] = val          # იგივე „სიტყვის“ აკრეფა
        else:
            self.states.append(val)
            self.i += 1
        self.t = now

    def step(self, d):
        """True — ტექსტი შეიცვალა."""
        j = self.i + d
        if not 0 <= j < len(self.states):
            return False
        self.i, self.t = j, 0.0
        self.applying = True
        try:
            self.put(self.states[j])
        finally:
            self.applying = False
        return True


def reset_history(root):
    """ახალი ქეისი / დაბრუნება: ძველი ქეისის მნიშვნელობები Ctrl+Z-ით აღარ უნდა ამოტივტივდეს."""
    for w in root.findChildren(QWidget):
        h = getattr(w, "history", None)
        if isinstance(h, History):
            h.reset()


def _has_files(mime):
    return mime.hasUrls() and any(u.isLocalFile() for u in mime.urls())


def mix_day(a, b, t):
    return P.mix(a, b, max(0.0, min(1.0, t)))


class _Tween:
    """ფერის რბილი ცვლა ვიჯეტზე: stops — საწყისი, (შუალედური,) საბოლოო დღის ფერი."""

    def __init__(self, owner, apply):
        self.owner, self.apply, self.an = owner, apply, None

    def run(self, stops, ms, delay=0, done=None):
        self.stop()
        an = QVariantAnimation(self.owner)
        total = ms + delay
        an.setDuration(total)
        an.setStartValue(0.0)
        an.setEndValue(1.0)

        def step(v):
            t = max(0.0, (v * total - delay) / ms)
            n = len(stops) - 1
            i = min(n - 1, int(t * n))
            k = t * n - i
            k = k * k * (3 - 2 * k)
            self.apply(mix_day(stops[i], stops[i + 1], k))

        def end():
            self.apply(stops[-1])
            self.an = None
            if done:
                done()
        an.valueChanged.connect(step)
        an.finished.connect(end)
        self.an = an
        an.start()

    def stop(self):
        if self.an is not None:
            self.an.stop()
            self.an = None


def _transparent_base(w, text_color):
    pal = w.palette()
    pal.setColor(QPalette.Base, QColor(0, 0, 0, 0))
    pal.setColor(QPalette.Text, QColor(text_color))
    pal.setColor(QPalette.PlaceholderText, QColor(P.fg(P.MUTED, P.CARD)))
    pal.setColor(QPalette.Highlight, QColor(P.BLUE))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    w.setPalette(pal)


def edit_menu(w, global_pos):
    """მარჯვენა ღილაკის მენიუ პროგრამის სტილში."""
    win = w.window()
    menu = PopMenu(win)
    for label, act, key in (("ამოჭრა", "cut", "Ctrl+X"), ("კოპირება", "copy", "Ctrl+C"),
                            ("ჩასმა", "paste", "Ctrl+V"), (None, None, None),
                            ("ყველას მონიშვნა", "all", "Ctrl+A"), (None, None, None),
                            ("დაბრუნება", "undo", "Ctrl+Z"), ("გამეორება", "redo", "Ctrl+Y")):
        if label is None:
            menu.add_separator()
        else:
            menu.add_command(label, lambda a=act: (w.setFocus(), w.do(a)), shortcut=key)
    menu.popup_under(win.mapFromGlobal(global_pos))        # წერტილი — ModernWindow ორივეს იღებს


class LineField(QLineEdit):
    """ერთხაზიანი ველი: მომრგვალებული, სტატუსის ფონით. edited — მხოლოდ მომხმარებლის ცვლილება."""
    edited = Signal()
    PADX = 7

    def __init__(self, chars=FIELD_CHARS, pt=11, expand=False, parent=None):
        super().__init__(parent)
        self.fill = "#FFFFFF"
        self.red = False
        self._tween = _Tween(self, self.set_fill)
        self.setFont(font(pt))
        self.setFrame(False)
        self.setTextMargins(self.PADX - 2, 0, self.PADX - 2, 0)
        fm = QFontMetrics(self.font())
        self._w = fm.horizontalAdvance("0") * chars + 2 * self.PADX
        self.setFixedHeight(fm.height() + 10)
        if expand:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setMinimumWidth(80)
        else:
            self.setFixedWidth(self._w)
        self.textEdited.connect(lambda _t: self.edited.emit())
        self.history = History(self.text, self._put_history)
        self.textChanged.connect(self.history.record)
        self.retheme()

    def _put_history(self, text):
        self.setText(text)                      # კურსორი ბოლოშია

    def retheme(self):
        _transparent_base(self, P.fg(P.TEXT, P.CARD))
        self.update()

    def set_fill(self, color):
        self.fill = color
        self.update()

    def animate_fill(self, stops, ms, delay=0):
        self._tween.run([self.fill] + list(stops), ms, delay)

    def set_value(self, text):
        self.setText(text or "")
        self.setCursorPosition(0)              # გრძელი ტექსტი თავიდან ჩანს

    def do(self, act):
        before = self.text()
        if act in ("undo", "redo"):
            if not self.isReadOnly():
                self.history.step(-1 if act == "undo" else 1)
        else:
            {"copy": self.copy, "paste": self.paste, "cut": self.cut, "all": self.selectAll}[act]()
        if self.text() != before:               # ცარიელმა Ctrl+Z-მა ველი „ხელით“ შეცვლილად არ უნდა მონიშნოს
            self.edited.emit()

    def keyPressEvent(self, e):
        act = ctrl_action(e)
        if act:
            self.do(act)
            e.accept()
            return
        super().keyPressEvent(e)

    def dragEnterEvent(self, e):
        if _has_files(e.mimeData()):
            e.ignore()                          # ფაილი ველში მისამართად არ ჩაიწერება
        else:
            super().dragEnterEvent(e)

    def contextMenuEvent(self, e):
        edit_menu(self, e.globalPos())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillPath(rrect(r, 5), QColor(P.bg(self.fill if self.isEnabled() else "#F3F5F9")))
        border = "#D92D20" if self.red else (P.BLUE if self.hasFocus() else P.BORDER)
        p.setPen(QPen(QColor(P.bg(border)), 1))
        p.drawPath(rrect(r, 5))
        p.end()
        super().paintEvent(e)


class TextArea(QPlainTextEdit):
    """მრავალხაზიანი ველი (პირები)."""

    def __init__(self, lines=3, pt=11, parent=None):
        super().__init__(parent)
        self.setFont(font(pt))
        self.setFrameShape(QFrame.NoFrame)
        self.setWordWrapMode(QTextOption.NoWrap)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setViewportMargins(4, 2, 4, 2)
        self.setFixedHeight(QFontMetrics(self.font()).lineSpacing() * lines + 16)
        self.setUndoRedoEnabled(False)
        self.history = History(self.toPlainText, self._put_history)
        self.textChanged.connect(self.history.record)
        self.retheme()

    def _put_history(self, text):
        self.setPlainText(text)
        self.moveCursor(QTextCursor.End)

    def retheme(self):
        _transparent_base(self, P.fg(P.TEXT, P.CARD))
        self.viewport().setAutoFillBackground(False)
        handle = P.bg("#C9D2DE")
        self.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }"
            f"QScrollBar::handle:vertical {{ background: {handle}; border-radius: 2px; min-height: 20px; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }")
        self.viewport().update()

    def do(self, act):
        if act in ("undo", "redo"):
            if not self.isReadOnly():
                self.history.step(-1 if act == "undo" else 1)
            return
        {"copy": self.copy, "paste": self.paste, "cut": self.cut, "all": self.selectAll}[act]()

    def keyPressEvent(self, e):
        act = ctrl_action(e)
        if act:
            self.do(act)
            e.accept()
            return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        if self.verticalScrollBar().maximum():
            super().wheelEvent(e)
        else:
            e.ignore()                       # ყველაფერი ჩანს — რგოლი ფორმას გადაახვევს

    def dragEnterEvent(self, e):
        if _has_files(e.mimeData()):
            e.ignore()
        else:
            super().dragEnterEvent(e)

    def contextMenuEvent(self, e):
        edit_menu(self, e.globalPos())

    def event(self, e):
        # ჩარჩო თავად ველზე იხატება და არა viewport-ზე: viewport მინდვრების შიგნით დგას და მის გარეთ
        # დახატული ხაზი იჭრება
        if e.type() == QEvent.Paint:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            p.fillPath(rrect(r, 5), QColor(P.bg("#FFFFFF")))
            p.setPen(QPen(QColor(P.bg(P.BLUE if self.hasFocus() else P.BORDER)), 1))
            p.drawPath(rrect(r, 5))
            p.end()
            return True
        return super().event(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()


class _ComboEdit(LineField):
    """ჩამოსაშლელის შიდა ტექსტი — ფონს თავად ჩამოსაშლელი ხატავს."""

    def paintEvent(self, e):
        QLineEdit.paintEvent(self, e)


class ComboField(QWidget):
    """ველი ისრით: ასარჩევი ვარიანტები პროგრამის სტილის მენიუში. readonly — მხოლოდ არჩევა.
    რგოლი მნიშვნელობას არ ცვლის (გადახვევისას შემთხვევით არ შეიცვალოს)."""
    edited = Signal()
    picked = Signal(str)
    ARROW_W = 24

    def __init__(self, chars=FIELD_CHARS, readonly=False, pt=11, parent=None):
        super().__init__(parent)
        self.values = []
        self.readonly = readonly
        self.fill = "#FFFFFF"
        self._tween = _Tween(self, self.set_fill)
        self.edit = _ComboEdit(chars, pt, expand=True, parent=self)
        self.edit.setReadOnly(readonly)
        self.edit.edited.connect(self.edited.emit)
        self.edit.installEventFilter(self)
        fm = QFontMetrics(self.edit.font())
        self.setFixedSize(fm.horizontalAdvance("0") * chars + 2 * LineField.PADX + self.ARROW_W, self.edit.height())
        self.setCursor(Qt.PointingHandCursor)

    def resizeEvent(self, e):
        self.edit.setGeometry(0, 0, self.width() - self.ARROW_W, self.height())

    def eventFilter(self, obj, e):
        if obj is self.edit:
            if e.type() in (QEvent.FocusIn, QEvent.FocusOut):
                self.update()
            elif self.readonly and e.type() == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton:
                self.popup()
        return False

    def text(self):
        return self.edit.text()

    def set_value(self, text):
        self.edit.set_value(text)

    def set_values(self, values):
        self.values = list(values or [])
        self.update()

    def set_fill(self, color):
        self.fill = color
        self.update()

    def animate_fill(self, stops, ms, delay=0):
        self._tween.run([self.fill] + list(stops), ms, delay)

    def retheme(self):
        self.update()

    def popup(self):
        if not self.values:
            return
        menu = PopMenu(self.window())
        for v in self.values:
            menu.add_command(v, lambda v=v: self._choose(v))
        menu.popup_under(self)

    def _choose(self, v):
        self.edit.set_value(v)
        self.picked.emit(v)
        if not self.readonly:
            self.edited.emit()

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.popup()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillPath(rrect(r, 5), QColor(P.bg(self.fill)))
        p.setPen(QPen(QColor(P.bg(P.BLUE if self.edit.hasFocus() else P.BORDER)), 1))
        p.drawPath(rrect(r, 5))
        color = P.fg(P.TEXT if self.values else "#B0B8C4", self.fill)
        p.setPen(QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy = self.width() - 13, self.height() / 2
        p.drawPolyline([QPointF(cx - 4, cy - 2), QPointF(cx, cy + 2), QPointF(cx + 4, cy - 2)])
        p.end()


class Check(QAbstractButton):
    """მოსანიშნი — მომრგვალებული კვადრატი და წარწერა."""
    BOX = 17

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setText(text)
        self.setFont(font(10))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        return QSize(self.BOX + (8 + fm.horizontalAdvance(self.text()) if self.text() else 0) + 2,
                     max(fm.height(), self.BOX) + 4)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = (self.height() - self.BOX) / 2
        r = QRectF(0.5, y + 0.5, self.BOX - 1, self.BOX - 1)
        if self.isChecked():
            p.fillPath(rrect(r, 4), QColor(P.bg(P.BLUE)))
            icons.draw(p, "check", 2, y + 2, self.BOX - 4, "#FFFFFF")
        else:
            p.fillPath(rrect(r, 4), QColor(P.bg("#FFFFFF")))
            p.setPen(QPen(QColor(P.bg("#9AA8BA")), 1.3))
            p.drawPath(rrect(r, 4))
        if self.text():
            p.setFont(self.font())
            p.setPen(QColor(P.fg(P.TEXT, P.CARD)))
            p.drawText(QRectF(self.BOX + 8, 0, self.width(), self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                       self.text())
        p.end()


class ChoiceButton(QAbstractButton):
    """საფასურის ასარჩევი ღილაკი (ორხაზიანი)."""

    def __init__(self, text, value, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.value = value
        self.setCheckable(True)
        self.setFont(font(11, True))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._hover = False

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        return QSize(110, fm.lineSpacing() * 2 + 16)

    def minimumSizeHint(self):
        return self.sizeHint()

    def event(self, e):
        if e.type() == QEvent.Enter and not scrolling():
            self._hover = True
            self.update()
        elif e.type() in (QEvent.Leave, QEvent.Hide):
            self._hover = False
            self.update()
        return super().event(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fill = "#A9C7FF" if self.isChecked() else ("#DDE5F0" if self._hover or self.isDown() else P.FEE_BG)
        p.fillPath(rrect(self.rect(), 10), QColor(P.bg(fill)))
        p.setFont(self.font())
        p.setPen(QColor(P.fg(P.TEXT, fill)))
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.end()


class Chip(QWidget):
    """სტატუსის ნიშანი: „✔ 2 წყარო“ — პირველი სიმბოლო ხატულად იხატება; text ორიგინალს ინახავს.
    source — ველი, რომლის მნიშვნელობასაც ნიშანი ეკუთვნის (set_status სვამს): ნიშანზე დაწკაპუნება ამ მნიშვნელობას
    ბუფერში აკოპირებს (Ctrl+F-ით ხელშეკრულებაში სწრაფად შესამოწმებლად); მინიშნება წყაროებს აჩვენებს."""
    PADX = 7
    COPY_HINT = "დაწკაპუნება — ველის მნიშვნელობის კოპირება"
    COPIED_MS = 900

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ""
        self._tip = ""
        self.source = None
        self.copied = False
        self.color = P.MUTED
        self.fill = P.CARD
        self.alpha = 1.0
        self.f = font(9, True)
        self._tween = _Tween(self, self.set_fill)
        fm = QFontMetrics(self.f)
        self.setFixedHeight(fm.height() + 6)
        self._resize()

    @property
    def tip(self):
        """მინიშნება = წყაროები (გარედან იწერება) + მოქმედების შეხსენება, თუ ველის კოპირება შესაძლებელია."""
        if self.source is None or not self.text:
            return self._tip
        return (self._tip + "\n\n" if self._tip else "") + "⧉ " + self.COPY_HINT

    @tip.setter
    def tip(self, value):
        self._tip = value

    def _value(self):
        try:
            return (self.source.text() or "").strip() if self.source is not None else ""
        except RuntimeError:                     # ველი უკვე წაშლილია
            return ""

    def _update_cursor(self):
        self.setCursor(Qt.PointingHandCursor if self.source is not None and self.text else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if self.source is not None and self.text:
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.source is None or not self.text:
            return super().mouseReleaseEvent(e)
        e.accept()
        value = self._value()
        if not value or not self.rect().contains(e.position().toPoint()):
            return                               # ცარიელი ველი ან დაჭერა ნიშნის გარეთ აშვებული — არაფერი
        QApplication.clipboard().setText(value)
        self.copied = True
        self.update()
        QTimer.singleShot(self.COPIED_MS, self._copied_off)

    def _copied_off(self):
        try:
            self.copied = False
            self.update()
        except RuntimeError:                     # ნიშანი ამასობაში წაიშალა (ახალი ქეისი)
            pass

    def _parts(self):
        t = self.text
        if t and t[0] in GLYPHS:
            return GLYPHS[t[0]], t[1:].strip()
        return None, t

    def _resize(self):
        icon, rest = self._parts()
        fm = QFontMetrics(self.f)
        w = 0 if not self.text else 2 * self.PADX + fm.horizontalAdvance(rest) + (fm.height() if icon else 0)
        self.setFixedWidth(w)

    def set_text(self, text, color):
        old, self.text, self.color, self.alpha = self.text, text, color, 1.0
        if old != text:
            self._resize()
        self._update_cursor()
        self.update()
        return old

    def set_fill(self, color):
        self.fill = color
        self.update()

    def animate_fill(self, to, ms, delay=0):
        self._tween.run([self.fill, to], ms, delay)

    def retheme(self):
        self.update()

    def paintEvent(self, e):
        if not self.text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        if self.copied:                           # კოპირების დადასტურება: ზომა იგივეა, განლაგება არ იძვრის
            p.fillPath(rrect(self.rect(), 8), QColor(P.bg("#1E7A45")))
            s = QFontMetrics(self.f).height() - 1
            icons.draw(p, "check", (self.width() - s) / 2, (self.height() - s) / 2, s, "#FFFFFF")
            p.end()
            return
        p.fillPath(rrect(self.rect(), 8), QColor(P.bg(self.fill)))
        icon, rest = self._parts()
        color = P.fg(self.color, self.fill)
        x = self.PADX
        fm = QFontMetrics(self.f)
        if icon:
            s = fm.height() - 3
            icons.draw(p, icon, x, (self.height() - s) / 2, s, color)
            x += fm.height()
        p.setFont(self.f)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, 0, self.width() - x + 2, self.height()), Qt.AlignVCenter | Qt.AlignLeft, rest)
        p.end()


_wave = [0.0, 0]


def set_status(field, chip, st, txt):
    """ველი „აინთება“ სტატუსის ფერით და თანდათან ღიავდება; რამდენიმე ველი ერთად — მცირე ტალღით."""
    import time
    fbg, cbg, cfg = ST[st]
    chip.source = field                          # ნიშანზე დაწკაპუნება ველის მნიშვნელობას აკოპირებს
    now = time.perf_counter()
    _wave[1] = _wave[1] + 1 if now - _wave[0] < 0.06 else 0
    _wave[0] = now
    delay = min(_wave[1] * 40, 900)
    chip_bg = cbg if st != "empty" else P.CARD
    if isinstance(field, ComboField) or st in ("empty", "manual"):
        if field.fill != fbg:
            field.animate_fill([fbg], 300)
        else:
            field._tween.stop()
    else:
        field.animate_fill([cbg, fbg], 950, delay)
    if chip.text == txt:
        chip._update_cursor()
        chip.color = cfg
        chip.animate_fill(chip_bg, 300)
        return
    old = chip.set_text(txt, cfg)
    if not txt:
        chip._tween.stop()
        chip.set_fill(P.CARD)
        return
    if not old:
        chip.set_fill(P.CARD)
    chip.animate_fill(chip_bg, 450, delay)
