# -*- coding: utf-8 -*-
"""დამატებითი ფანჯრები: ModernWindow, MsgDialog, PopMenu, Toast.

ფანჯარა მთავარი ფანჯრის **შიგნით** იხსნება: გამჭვირვალე ფენა მთელ პროგრამას ფარავს და მასზე ბარათი დევს.
რატომ: (1) ცალკე Windows-ის ფანჯარა არ იქმნება — არც ციმციმი, არც ფოკუსის ბრძოლა; (2) გარეთ დაწკაპუნებას და
✕-ს ფენა თავად იღებს, აშვებისას ხურავს და ის დაწკაპუნება ქვემოთ მდგარ ფილას აღარ გადაეცემა (v57-ის ხარვეზი
აქ პრინციპულად ვერ გაჩნდება).
"""
import math
import time

from PySide6.QtCore import QEasingCurve, QEvent, QEventLoop, QPoint, QRect, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QVBoxLayout, QWidget)

from . import icons
from . import palette as P
from .widgets import Button, IconView, Label, Line, font, light_btn, paint_card, rrect


class CloseButton(QWidget):
    """✕ — მოქმედებს აშვებისას, თუ დაჭერაც მასზე იყო."""

    def __init__(self, cmd, parent=None):
        super().__init__(parent)
        self.cmd = cmd
        self.hover = self.down = False
        self.setFixedSize(24, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.tip = "დახურვა (Esc)"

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
        icons.draw(p, "x", 4, 4, 16, P.fg("#C0392B" if self.hover else "#B0B8C4", P.CARD))
        p.end()


class _CardBox(QWidget):
    """ფანჯრის ბარათი: მომრგვალებული, ჩარჩოთი. დაწკაპუნებას „ყლაპავს“ — ფენამდე არ უნდა ავიდეს."""

    def __init__(self, radius, parent):
        super().__init__(parent)
        self.radius = radius

    def paintEvent(self, e):
        p = QPainter(self)
        paint_card(p, self.rect(), self.radius, P.CARD, P.POP_BORDER)
        p.end()

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()


class _Header(QWidget):
    """სათაური, რომლითაც ფანჯარა გადაიწევა."""

    def __init__(self, box, drag):
        super().__init__(box)
        self.box, self.drag, self._d = box, drag, None
        if drag:
            self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if self.drag and e.button() == Qt.LeftButton:
            self._d = e.globalPosition().toPoint() - self.box.pos()
        e.accept()

    def mouseMoveEvent(self, e):
        if self._d is not None:
            ov = self.box.parentWidget()
            q = e.globalPosition().toPoint() - self._d
            x = max(4, min(q.x(), ov.width() - self.box.width() - 4))
            y = max(4, min(q.y(), ov.height() - self.box.height() - 4))
            self.box.move(x, y)
            ov.moved = True
            ov.update()

    def mouseReleaseEvent(self, e):
        self._d = None
        e.accept()


class ModernWindow(QWidget):
    """ყველა დამატებითი ფანჯრის საფუძველი. anchor (ვიჯეტი ან წერტილი მთავარი ფანჯრის კოორდინატებში) —
    ჩამოსაშლელი; anchor=None — ცენტრში, სათაურით გადასაწევი. აგება: footer() → self.body → show_window()."""
    open_windows = []

    def __init__(self, win, title="", icon=None, color=P.BLUE, width=440, anchor=None, align="left",
                 header=True, subtitle=None, on_close=None, radius=12, closable=True):
        super().__init__(win)
        self.hide()
        self.win, self.anchor, self.align, self.on_close = win, anchor, align, on_close
        self.W = width
        self.radius = radius
        self.result = None
        self.closing = False
        self.moved = False
        self._press_out = False
        self._t = 0.0
        self._loop = None
        self._prev_focus = None
        self._anim = None
        self._shot = None          # ბარათის სურათი, სანამ ფანჯარა ამოდის/ქრება
        self._card = QRect()       # ბარათის ადგილი (ანიმაციისას თავად ბარათი ეკრანს მიღმაა)
        self._born = 0.0
        self.is_open = False       # ამოსვლის ანიმაცია დასრულდა
        self.setFocusPolicy(Qt.StrongFocus)
        self.box = _CardBox(radius, self)
        v = QVBoxLayout(self.box)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        if header:
            hd = _Header(self.box, anchor is None)
            h = QHBoxLayout(hd)
            h.setContentsMargins(16, 14, 16, 8)
            h.setSpacing(0)
            if icon:
                h.addWidget(IconView(icon, 18, color, badge=P.mix(color, P.CARD, 0.88), pad=6))
                h.addSpacing(10)
            h.addWidget(Label(title, P.NAVY, pt=12, bold=True))
            if subtitle:
                h.addSpacing(10)
                h.addWidget(Label(subtitle, P.MUTED, pt=9))
            h.addStretch(1)
            if closable:
                h.addWidget(CloseButton(self.close_window))
            v.addWidget(hd)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(16, 0 if header else 6, 16, 12)
        self.body_layout.setSpacing(0)
        if not header:
            self.body_layout.setContentsMargins(6, 6, 6, 6)
        v.addWidget(self.body)
        self.card_layout = v
        self.foot_layout = None
        win.installEventFilter(self)

    def footer(self):
        if self.foot_layout is None:
            wrap = QWidget()
            w = QVBoxLayout(wrap)
            w.setContentsMargins(16, 0, 16, 14)
            w.setSpacing(10)
            w.addWidget(Line())
            row = QWidget()
            self.foot_layout = QHBoxLayout(row)
            self.foot_layout.setContentsMargins(0, 0, 0, 0)
            self.foot_layout.setSpacing(8)
            w.addWidget(row)
            self.card_layout.addWidget(wrap)
        return self.foot_layout

    # ------------------------------------------------ მდებარეობა
    def _place(self):
        if self._shot is not None and not self.closing:
            self._stop_anim()          # ზომა ანიმაციის შუაში შეიცვალა — ბარათი მაშინვე ადგილზე ჩნდება
            self._settle()
        self.setGeometry(self.win.rect())
        self.update()          # ბარათი თუ დაპატარავდა/გადაიწია, ძველი ჩრდილის კვალიც უნდა წაიშალოს
        # ორჯერ: სიტყვების გადატანიან წარწერებს სიმაღლე მხოლოდ სიგანის დადგენის შემდეგ აქვთ
        self.box.setFixedWidth(self.W or max(210, self.box.sizeHint().width()))
        lay = self.box.layout()
        lay.activate()
        w = self.box.width()
        h = lay.heightForWidth(w) if lay.hasHeightForWidth() else self.box.sizeHint().height()
        h = min(h, self.height() - 16)
        self.box.setFixedHeight(h)
        if self.moved:
            return
        a = self.anchor
        if a is None:
            x = (self.width() - w) // 2
            y = max(8, (self.height() - h) // 2 - 20)
        elif isinstance(a, QPoint):
            x, y = a.x(), a.y()
            if x + w > self.width() - 4:
                x -= w
            if y + h > self.height() - 4:
                y -= h
        else:
            tl = a.mapTo(self.win, QPoint(0, 0))
            x = tl.x() + a.width() - w if self.align == "right" else tl.x()
            if x + w > self.width() - 4:
                x = tl.x() + a.width() - w
            y = tl.y() + a.height() + 8
            if y + h > self.height() - 4 and tl.y() - h - 8 > 0:
                y = tl.y() - h - 8
        self._pos = QPoint(max(4, min(x, self.width() - w - 4)), max(4, min(y, self.height() - h - 4)))
        self.box.move(self._pos)

    def show_window(self, instant=False):
        self._prev_focus = QApplication.focusWidget()
        ModernWindow.open_windows.append(self)
        self.show()
        self.raise_()
        self._place()
        self.setFocus()
        self._born = time.perf_counter()
        if instant:
            self._t = 1.0
            self._settle()
        else:
            self._animate(0.0, 1.0, 170)
        return self

    def opened(self):
        """ფანჯარა ბოლომდე გამოჩნდა — მძიმე საქმე (სიის შევსება) აქედან იწყება."""

    def _stop_anim(self):
        an, self._anim = self._anim, None
        if an is not None:
            an.stop()          # ადრე ძველი ანიმაცია მუშაობას აგრძელებდა და შეცდომა ცვიოდა (სწრაფი დახურვისას)

    def _snapshot(self):
        """ბარათი ერთხელ იხატება სურათად. ადრე გამჭვირვალობის ეფექტი ყოველ კადრზე თავიდან ხატავდა მთელ
        ფანჯარას (სია, გვერდები) — ლექსიკონი და გვერდების რედაქტორი „ცუდად იხსნებოდა“ და ციმციმებდა."""
        dpr = self.devicePixelRatioF()
        pm = QPixmap(math.ceil(self.box.width() * dpr), math.ceil(self.box.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        self.box.render(pm, QPoint(), QRegion(), QWidget.DrawChildren)
        return pm

    def _animate(self, a, b, ms, done=None):
        self._stop_anim()
        if self._shot is None:
            self._card = QRect(self.box.geometry())
            self._shot = self._snapshot()
            self.box.move(-self.box.width() - 4000, self._card.y())     # ნამდვილი ბარათი დროებით ეკრანს მიღმა
        slide = -8 if self.anchor is not None else 10
        self._slide = slide if b > a else 0
        an = QVariantAnimation(self)
        an.setDuration(ms)
        an.setStartValue(float(a))
        an.setEndValue(float(b))
        an.setEasingCurve(QEasingCurve.OutCubic)

        def step(v):
            self._t = v
            self.update(self._card.adjusted(-18, -22, 18, 26))     # მხოლოდ ბარათის არე — დანარჩენი არ იხატება

        def end():
            self._anim = None
            if b >= 1:
                self._settle()
            if done:
                done()
        an.valueChanged.connect(step)
        an.finished.connect(end)
        step(float(a))
        an.start()
        self._anim = an

    def _settle(self):
        """ამოსვლა დასრულდა — სურათის ადგილას ნამდვილი ბარათი."""
        if self._shot is not None:
            self._shot = None
            self.box.move(self._card.topLeft())
        self.update()
        if not self.is_open and not self.closing:
            self.is_open = True
            self.opened()

    def _card_rect(self):
        return self._card if self._shot is not None else self.box.geometry()

    def close_window(self, result=None, instant=False):
        if self.closing:
            return
        self.closing = True
        if result is not None:
            self.result = result
        if self in ModernWindow.open_windows:
            ModernWindow.open_windows.remove(self)
        self.win.removeEventFilter(self)
        # ქრობისას ფენა დაწკაპუნებას აღარ იჭერს — პროგრამა მაშინვე მუშაობს
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if ModernWindow.open_windows:
            ModernWindow.open_windows[-1].setFocus()
        elif self._prev_focus is not None:
            try:
                self._prev_focus.setFocus()
            except RuntimeError:
                pass

        def kill():
            self.hide()
            self.deleteLater()
        if instant:
            self._stop_anim()
            kill()
        else:
            self._animate(self._t, 0.0, 130, kill)
        if self._loop is not None:
            self._loop.quit()
        cb, self.on_close = self.on_close, None
        if cb:
            cb()

    def wait(self):
        """modal: ბრუნდება მხოლოდ დახურვის შემდეგ (messagebox-ის მსგავსად)."""
        if not self.closing:
            self._loop = QEventLoop()
            self._loop.exec()
            self._loop = None
        return self.result

    # ------------------------------------------------ მოვლენები
    def eventFilter(self, obj, e):
        if obj is self.win and e.type() == QEvent.Resize and not self.closing:
            self._place()
        return False

    def mousePressEvent(self, e):
        # ახლად გახსნილ ფანჯარას გარეთ დაწკაპუნება არ ხურავს: ორმაგი დაწკაპუნების მეორე ნაწილი მას
        # გახსნისთანავე თიშავდა
        self._press_out = (not self._card_rect().contains(e.position().toPoint())
                           and time.perf_counter() - self._born > 0.5)
        e.accept()

    def mouseReleaseEvent(self, e):
        out, self._press_out = self._press_out, False
        e.accept()
        if out and not self._card_rect().contains(e.position().toPoint()):
            self.close_window()

    def wheelEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_window()
        e.accept()

    def paintEvent(self, e):
        """რბილი ჩრდილი ბარათის გარშემო (რამდენიმე ნახევრად გამჭვირვალე რგოლი)."""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QRectF(self._card_rect())
        if self._shot is not None:
            g.translate(0, round(self._slide * (1 - self._t)))
        p.setBrush(Qt.NoBrush)
        base = 22 if P.is_dark() else 11
        for i in range(1, 13):
            a = round(base * self._t * (1 - i / 13) ** 2)
            p.setPen(QPen(QColor(0, 0, 0, a), 1.6))
            p.drawPath(rrect(g.adjusted(-i, -i + 4, i, i + 4), self.radius + i))
        if self._shot is not None:
            p.setOpacity(max(0.0, min(1.0, self._t)))
            p.drawPixmap(g.topLeft(), self._shot)
        p.end()


# ---------------------------------------------------------------- შეტყობინებები (messagebox-ის ნაცვლად)
class MsgDialog(ModernWindow):
    KINDS = {"info": ("info", P.BLUE), "warning": ("warn", "#D9822B"), "error": ("x_circle", "#D92D20"),
             "question": ("help", P.BLUE)}

    def __init__(self, win, kind, title, message, yesno=False):
        icon, color = self.KINDS.get(kind, self.KINDS["info"])
        super().__init__(win, title or "გენერაცია", icon, color, width=500)
        foot = self.footer()
        foot.addStretch(1)
        if yesno:
            self.result = False
            foot.addWidget(light_btn("არა", lambda: self.close_window(False), padx=20, pady=7))
            foot.addWidget(Button("კი", lambda: self.close_window(True), pt=12, bold=True, padx=26, pady=7))
        else:
            foot.addWidget(Button("კარგი", lambda: self.close_window(True), pt=12, bold=True, padx=26, pady=7))
        lb = Label(str(message or ""), wrap=True)
        lb.setFixedWidth(466)
        self.body_layout.addSpacing(2)
        self.body_layout.addWidget(lb)
        self.body_layout.addSpacing(6)
        self.show_window()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.close_window(True)
        else:
            super().keyPressEvent(e)


def show_info(win, title, message):
    MsgDialog(win, "info", title, message).wait()


def show_error(win, title, message):
    MsgDialog(win, "error", title, message).wait()


def show_warning(win, title, message):
    MsgDialog(win, "warning", title, message).wait()


def ask_yes_no(win, title, message):
    return bool(MsgDialog(win, "question", title, message, yesno=True).wait())


# ---------------------------------------------------------------- მენიუ
class _MenuRow(QWidget):
    def __init__(self, text, icon, color, has_icon, fire, parent=None, shortcut=None):
        super().__init__(parent)
        self.fire = fire
        self.hover = self.down = False
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 6, 12, 6)
        h.setSpacing(10)
        if has_icon:
            iv = IconView(icon or "dot", 16, color or P.NAVY)
            if not icon:
                iv.setVisible(False)
                h.addSpacing(16)
            h.addWidget(iv)
        h.addWidget(Label(text), 1)
        if shortcut:
            h.addSpacing(18)
            h.addWidget(Label(shortcut, P.MUTED, pt=9))

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        self.down = True
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self.down = self.down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            self.fire()

    def paintEvent(self, e):
        if self.hover:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.fillPath(rrect(self.rect(), 7), QColor(P.bg(P.HOVER_BG)))
            p.end()


class PopMenu:
    """ჩამოსაშლელი მენიუ პროგრამის სტილში. ფანჯარა იქმნება მხოლოდ გახსნისას."""

    def __init__(self, win):
        self.win = win
        self.items = []
        self.box = None

    def add_command(self, label, command, icon=None, color=None, shortcut=None):
        self.items.append((label, command, icon, color, shortcut))

    def add_separator(self):
        self.items.append(None)

    def popup_under(self, anchor):
        if self.box is not None and not self.box.closing:
            self.box.close_window()
            return
        m = ModernWindow(self.win, header=False, anchor=anchor, width=None, radius=10, closable=False)
        self.box = m
        has_icon = any(it and it[2] for it in self.items)
        for it in self.items:
            if it is None:
                m.body_layout.addSpacing(4)
                m.body_layout.addWidget(Line())
                m.body_layout.addSpacing(4)
                continue
            label, cmd, icon, color, shortcut = it

            def fire(cmd=cmd):
                m.close_window()
                QTimer.singleShot(20, cmd)
            m.body_layout.addWidget(_MenuRow(label, icon, color, has_icon, fire, shortcut=shortcut))
        m.show_window()


# ---------------------------------------------------------------- კუთხის შეტყობინება
class Toast(QWidget):
    """ეკრანის ქვედა მარჯვენა კუთხის შეტყობინება: ამოცურდება, ფოკუსს არ იპარავს, რჩება მანამ, სანამ მომხმარებელი
    არ დააჭერს (ან auto_close წამი). ცალკე ფანჯარაა — ჩაკეცილი პროგრამის დროსაც ჩანს."""
    W = 380
    alive = []

    GLYPH = {"✔": "check", "✖": "x_circle", "⚠": "warn", "✍": "edit"}

    def __init__(self, title, text, color, action_text=None, action=None, auto_close=0, action_icon=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.color = color
        self.closing = False
        self.setFixedWidth(self.W)
        v = QVBoxLayout(self)
        v.setContentsMargins(13, 11, 13, 11)
        v.setSpacing(4)
        top = QHBoxLayout()
        if title and title[0] in self.GLYPH:       # სათაურის სიმბოლო — ხაზოვანი ხატულით
            top.addWidget(IconView(self.GLYPH[title[0]], 18, color))
            top.addSpacing(4)
            title = title[1:].strip()
        top.addWidget(Label(title, color, pt=12, bold=True))
        top.addStretch(1)
        top.addWidget(CloseButton(self.close_toast))
        v.addLayout(top)
        lb = Label(text, P.MUTED, pt=9, wrap=True)
        lb.setFixedWidth(self.W - 26)
        v.addWidget(lb)
        v.addSpacing(4)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)
        grey = dict(bg="#E6EBF2", active="#D5DCE6", fg=P.TEXT, pady=4)
        if action_text and action:
            btns.addWidget(Button("მოგვიანებით", self.close_toast, padx=10, **grey))

            def run():
                self.close_toast()
                action()
            btns.addWidget(Button(action_text, run, action_icon, bg=color, active=P.mix(color, "#000000", 0.12),
                                  padx=14, pady=4))
        else:
            btns.addWidget(Button("კარგი", self.close_toast, padx=14, **grey))
        v.addLayout(btns)
        self.adjustSize()
        g = QApplication.primaryScreen().availableGeometry()
        self._rest = QRect(g.right() - self.W - 18, g.bottom() - self.height() - 16, self.W, self.height())
        self.setWindowOpacity(0.0)
        self.move(self._rest.x(), self._rest.y() + 40)
        self.show()
        Toast.alive.append(self)
        self._fade(0.0, 1.0, 220)
        if auto_close:
            QTimer.singleShot(int(auto_close * 1000), self.close_toast)

    def _fade(self, a, b, ms, done=None):
        an = QVariantAnimation(self)
        an.setDuration(ms)
        an.setStartValue(float(a))
        an.setEndValue(float(b))
        an.setEasingCurve(QEasingCurve.OutCubic)

        def step(v):
            self.setWindowOpacity(v)
            if b > a:
                self.move(self._rest.x(), self._rest.y() + round(40 * (1 - v)))
        an.valueChanged.connect(step)
        if done:
            an.finished.connect(done)
        an.start()
        self._anim = an

    def close_toast(self):
        if self.closing:
            return
        self.closing = True

        def kill():
            self.hide()
            if self in Toast.alive:
                Toast.alive.remove(self)
            self.deleteLater()
        self._fade(self.windowOpacity(), 0.0, 160, kill)

    def paintEvent(self, e):
        p = QPainter(self)
        paint_card(p, self.rect(), 12, P.CARD, self.color)
        p.end()


__all__ = ["ModernWindow", "MsgDialog", "PopMenu", "Toast", "show_info", "show_error", "ask_yes_no", "font"]
