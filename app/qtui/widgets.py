# -*- coding: utf-8 -*-
"""საერთო ვიჯეტები. ყველა ფერს დახატვის მომენტში კითხულობს (palette) — რეჟიმის გადართვა ერთი გადახატვაა.
Label-ს ფერი პალიტრაში აქვს, ამიტომ მას `retheme()` სჭირდება (retheme_tree ყველას გადაუვლის)."""
import math
import os
import sys
import time

import userdata as ud
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QPainter, QPainterPath, QPalette, QPen, QPixmap,
                           QRegion)
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QApplication, QFrame, QLabel, QScrollArea,
                               QSizePolicy, QWidget)

from . import icons
from . import palette as P

FAMILY = "Sylfaen"

# გადახვევა მიმდინარეობს? — ამ დროს მაუსის „hover“ ეფექტები და მინიშნებები ჩერდება (შიგთავსი კურსორის ქვეშ
# მოძრაობს — ფილები არ უნდა „ციმციმებდეს“), როგორც ძველ პროგრამაში
SCROLL_T = [0.0]


def scrolling(grace=0.18):
    return time.perf_counter() - SCROLL_T[0] < grace


def font(pt=10, bold=False):
    f = QFont(FAMILY)
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


def retheme_tree(root, skip=()):
    """skip — ქვე-ხეები, რომლებსაც ახლა არ ვეხებით."""
    todo = [root]
    while todo:
        w = todo.pop()
        fn = getattr(w, "retheme", None)
        if fn is not None:
            fn()
        w.update()
        todo += [c for c in reversed(w.children()) if c.isWidgetType() and c not in skip]


def rrect(r, radius):
    p = QPainterPath()
    p.addRoundedRect(QRectF(r), radius, radius)
    return p


def paint_card(p, rect, radius=10, fill=P.CARD, border=P.BORDER, stripe=None, stripe_h=5, ctx=None):
    """მომრგვალებული ბარათი 1px ჩარჩოთი და (სურვილისამებრ) ფერადი ზედა ზოლით."""
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    path = rrect(r, radius)
    p.fillPath(path, QColor(P.bg(fill)))
    if stripe:
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(r.x(), r.y(), r.width(), stripe_h + 0.5), QColor(P.bg(stripe)))
        p.restore()
    if border:
        p.setPen(QPen(QColor(P.bg(border)), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


# ---------------------------------------------------------------- ფონი / ბარათი / ხაზი
class Surface(QWidget):
    """ერთფეროვანი ფონი (გვერდი, ზედა ზოლი)."""

    def __init__(self, color=P.BG, parent=None):
        super().__init__(parent)
        self.color = color

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(e.rect(), QColor(P.bg(self.color)))
        p.end()


class Card(QWidget):
    def __init__(self, parent=None, radius=10, stripe=None, fill=P.CARD, border=P.BORDER):
        super().__init__(parent)
        self.radius, self.stripe, self.fill, self.border = radius, stripe, fill, border

    def paintEvent(self, e):
        p = QPainter(self)
        paint_card(p, self.rect(), self.radius, self.fill, self.border, self.stripe)
        p.end()


class Line(QWidget):
    def __init__(self, color=P.BORDER, parent=None):
        super().__init__(parent)
        self.color = color
        self.setFixedHeight(1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(P.bg(self.color)))
        p.end()


class Label(QLabel):
    def __init__(self, text="", color=P.TEXT, ctx=P.CARD, pt=10, bold=False, wrap=False, parent=None):
        super().__init__(text, parent)
        self.color, self.ctx = color, ctx
        self.setTextFormat(Qt.PlainText)
        self.setFont(font(pt, bold))
        self.setWordWrap(wrap)
        self.retheme()

    def set_color(self, color, ctx=None):
        self.color = color
        if ctx:
            self.ctx = ctx
        self.retheme()

    def retheme(self):
        pal = self.palette()
        pal.setColor(QPalette.WindowText, QColor(P.fg(self.color, self.ctx)))
        self.setPalette(pal)


class IconView(QWidget):
    """ხატულა; badge — ფერადი მომრგვალებული კვადრატი ხატულის უკან (pad — დაშორება)."""

    def __init__(self, name, size, color, ctx=P.CARD, badge=None, pad=0, radius=8, parent=None):
        super().__init__(parent)
        self.name, self.size_, self.color, self.ctx = name, size, color, ctx
        self.badge, self.pad, self.radius = badge, pad, radius
        self.setFixedSize(size + 2 * pad, size + 2 * pad)

    def set_icon(self, name):
        self.name = name
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.badge:
            p.fillPath(rrect(self.rect(), self.radius), QColor(P.bg(self.badge)))
        icons.draw(p, self.name, self.pad, self.pad, self.size_,
                   P.fg(self.color, self.badge or self.ctx))
        p.end()


# ---------------------------------------------------------------- ღილაკი
class Button(QAbstractButton):
    """პროგრამის ღილაკი: მომრგვალებული, ხატულით; სურვილისამებრ წითელი რიცხვი ზედა მარჯვენა კუთხეში (ზარი).
    QAbstractButton მოქმედებს მხოლოდ მაშინ, თუ დაჭერაც და აშვებაც ღილაკზეა."""
    BADGE_M = 7

    def __init__(self, text="", cmd=None, icon=None, bg=P.BLUE, active=P.BLUE_D, fg="#FFFFFF", pt=10, bold=False,
                 padx=12, pady=6, radius=None, outside=P.CARD, badge=False, parent=None, align=Qt.AlignHCenter):
        super().__init__(parent)
        self.setText(text)
        self.icon_name, self.bg, self.active, self.fg = icon, bg, active, fg
        self.padx, self.pady, self.radius, self.outside = padx, pady, radius, outside
        self.badge_mode, self.count, self.align = badge, 0, align
        self._hover = False
        self.alpha = 1.0           # რბილი გამოჩენა/გაქრობა (ზომა და ადგილი არ იცვლება)
        self.setFont(font(pt, bold))
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        if cmd:
            self.clicked.connect(lambda _=False: cmd())

    def set_icon_name(self, name):
        self.icon_name = name
        self.updateGeometry()
        self.update()

    def set_alpha(self, a):
        self.alpha = a
        self.update()

    def set_count(self, n):
        self.count = max(0, int(n))
        self.update()

    def _metrics(self):
        fm = QFontMetrics(self.font())
        isz = max(14, round(fm.height() * 0.85)) if self.icon_name else 0
        text = self.text()
        gap = 7 if (isz and text) else 0
        tw = fm.horizontalAdvance(text)
        return fm, isz, gap, tw

    def sizeHint(self):
        fm, isz, gap, tw = self._metrics()
        h = max(fm.height(), isz) + 2 * self.pady
        # მხოლოდ-ხატულიანი ღილაკი — კვადრატი
        w = isz + gap + tw + 2 * self.padx if self.text() else h
        m = self.BADGE_M if self.badge_mode else 0
        return QSize(w + m, h + m)

    def minimumSizeHint(self):
        return self.sizeHint()

    def rehover(self, inside):
        if inside != self._hover:
            self._hover = inside
            self.update()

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
        p.setOpacity(self.alpha)
        m = self.BADGE_M if self.badge_mode else 0
        r = QRectF(self.rect()).adjusted(0, m, -m, 0)
        fill = self.bg
        if self.isEnabled():
            if self.isDown():
                fill = P.mix(self.active, "#000000", 0.08)
            elif self._hover:
                fill = self.active
        rad = self.radius if self.radius is not None else max(4, min(12, r.height() / 3))
        p.fillPath(rrect(r, rad), QColor(P.bg(fill)))
        fg = P.fg(self.fg, fill)
        if not self.isEnabled():
            fg = P.mix(P.bg(fill), fg, 0.45)
        fm, isz, gap, tw = self._metrics()
        total = isz + gap + tw
        x = r.x() + (r.width() - total) / 2 if self.align == Qt.AlignHCenter else r.x() + self.padx
        p.setFont(self.font())
        if isz:
            icons.draw(p, self.icon_name, x, r.y() + (r.height() - isz) / 2, isz, fg)
        if self.text():
            p.setPen(QColor(fg))
            p.drawText(QRectF(x + isz + gap, r.y(), tw + 2, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.count:
            bw = 18 if self.count < 10 else 24
            cx, cy = self.width() - m - 3, m + 2
            br = QRectF(cx - bw / 2, cy - 9, bw, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(P.bg(self.outside)))
            p.drawRoundedRect(br.adjusted(-2, -2, 2, 2), 11, 11)
            p.setBrush(QColor("#E5484D"))
            p.drawRoundedRect(br, 9, 9)
            p.setPen(QColor("#FFFFFF"))
            p.setFont(font(8, True))
            p.drawText(br, Qt.AlignCenter, str(self.count) if self.count < 100 else "99+")
        p.end()


def light_btn(text, cmd=None, icon=None, fg=P.TEXT, padx=12, pady=6, **kw):
    return Button(text, cmd, icon, bg=P.LIGHT_BTN[0], active=P.LIGHT_BTN[1], fg=fg, padx=padx, pady=pady, **kw)


# ---------------------------------------------------------------- „აბი“
class Pill(QWidget):
    def __init__(self, text, bg, fg, pt=9, bold=True, minw=0, padx=9, parent=None):
        super().__init__(parent)
        self.text, self.bg, self.fg = text, bg, fg
        self.f = font(pt, bold)
        fm = QFontMetrics(self.f)
        self.setFixedSize(max(minw, fm.horizontalAdvance(text) + 2 * padx), fm.height() + 4)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 8), QColor(P.bg(self.bg)))
        p.setFont(self.f)
        p.setPen(QColor(P.fg(self.fg, self.bg)))
        p.drawText(self.rect(), Qt.AlignCenter, self.text)
        p.end()


# ---------------------------------------------------------------- გადახვევადი არე
def dwm_flush():
    """ეკრანის განახლების მოლოდინი (Windows) — კადრები თანაბარი ტემპით გამოდის."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.dwmapi.DwmFlush()
            return True
        except Exception:
            pass
    return False


class _ScrollLayer(QWidget):
    """გადახვევისას შიგთავსის სურათი, ეკრანის **ნამდვილ** პიქსელებში გადაადგილებული.

    რატომ: 125%-ზე ვიჯეტის მდებარეობა მხოლოდ მთელი ლოგიკური px-ია (= 1.25 ეკრანის px), ამიტომ ყოველი ვიჯეტი
    თავისებურად მრგვალდებოდა და ელემენტები ერთმანეთის მიმართ 1px-ით „ირხეოდა“ (გადახვევისას მცირე „გაჭედვის“
    შეგრძნება). ერთიანი სურათი 1px ბიჯით და თანაბრად მოძრაობს. დგას მხოლოდ მოძრაობისას; მაუსს არ იჭერს."""

    def __init__(self, area):
        super().__init__(area.viewport())
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.area, self.pm, self.off = area, None, 0
        self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(P.bg(self.area.color)))     # კიდის მიღმა (რეზინა) ფონი
        p.drawPixmap(QPointF(0, -self.off / self.devicePixelRatioF()), self.pm)
        p.end()


class ScrollArea(QScrollArea):
    """გადახვევადი არე თხელი ზოლით. ფიზიკა — ძველი (Tk) პროგრამისა, iPhone-ის მსგავსი:
      • რგოლი — ზამბარა (critically damped): რბილად იწყებს და რბილად ჩერდება. ერთი ნაბიჯი = Windows-ის „ხაზების
        რაოდენობა“ × 100/3 px (ჩვეულებრივ 100px, როგორც Chrome-ში), აჩქარების გარეშე; settings → "scroll_speed";
      • თაჩპადი — თითს უშუალოდ მიჰყვება (ინერციას Windows თავად აგზავნის — საკუთარი რომ დაემატოს, შორს „გარბის“);
      • კიდეზე — iOS-ის რეზინა, შემდეგ ზამბარით ბრუნდება;
      • კადრი ეკრანის განახლებას ემთხვევა; გადახვევისას hover/მინიშნებები ჩერდება (scrolling())."""
    W_WHEEL = 17.0           # რგოლის ზამბარის სიხისტე (რად/წმ): ~0.3 წმ რბილი სვლა
    W_BACK = 15.0            # კიდიდან დაბრუნების ზამბარა
    RUBBER_C = 0.55          # iOS-ის რეზინის კოეფიციენტი
    HOLD = 0.06              # თაჩპადი: ამდენი წამი მოვლენის გარეშე = თითი აშვებულია
    WHEEL_HOLD = 0.12        # რგოლი კიდეზე: ამდენ ხანში იწყება დაბრუნება
    ARROW = 40               # კლავიატურის ისარი

    def __init__(self, body, color=P.BG, parent=None):
        super().__init__(parent)
        self.color = color
        self.p = 0.0              # ხილული პოზიცია (px); კიდის მიღმა = რეზინა
        self.v = 0.0              # სიჩქარე (px/წმ)
        self.mode = None          # None | "wheel" | "finger" | "back"
        self.goal = 0.0           # რგოლის სამიზნე
        self.raw = 0.0            # თითის „ნამდვილი“ პოზიცია (რეზინამდე)
        self._t = self._last_in = self._fine_t = 0.0
        self._own = False         # ზოლს ჩვენ ვცვლით (და არა მომხმარებელი)
        self._line = None
        self._stats = None
        self._layer = None
        self.use_layer = True     # გაზომვისთვის გამორთვადი
        self.last_stats = None    # (კადრი, საშ. ინტერვალი მწმ, მაქს. მწმ, ხატვა მწმ) — გაზომვისთვის
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._frame)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(body)
        body.setAutoFillBackground(False)
        sb = self.verticalScrollBar()
        sb.setSingleStep(self.ARROW)
        sb.valueChanged.connect(self._sb_moved)
        sb.actionTriggered.connect(self._sb_action)
        sb.installEventFilter(self)          # რგოლი ზოლზეც იმავენაირად მუშაობს
        self.retheme()

    def retheme(self):
        col = P.bg(self.color)
        pal = self.viewport().palette()
        pal.setColor(QPalette.Window, QColor(col))
        self.viewport().setPalette(pal)
        self.viewport().setAutoFillBackground(True)
        handle = P.bg("#C9D2DE")
        self.verticalScrollBar().setStyleSheet(
            f"QScrollBar:vertical {{ background: {col}; width: 10px; margin: 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {handle}; border-radius: 3px; min-height: 40px; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }")

    # ------------------------------------------------ ეკრანის პიქსელების ბადე
    def grid(self):
        """რამდენი ლოგიკური px უდრის ეკრანის მთელ პიქსელებს (125% → 4). გაჩერება ამ ბადეზე ხდება — იქ ვიჯეტები
        და გადახვევის სურათი პიქსელ-პიქსელ ემთხვევა და გაჩერებისას არაფერი „ხტება“."""
        dpr = self.devicePixelRatioF()
        for n in (1, 2, 4, 5, 8, 10, 20):
            if abs(n * dpr - round(n * dpr)) < 1e-4:
                return n
        return 1

    def _snap(self, y):
        q = self.grid()
        return float(round(y / q) * q)

    # ------------------------------------------------ რეზინა
    def _mx(self):
        mx = self.verticalScrollBar().maximum()
        return mx - mx % self.grid()

    def _dim(self):
        return float(max(120, min(260, self.viewport().height() // 3)))

    def _rubber(self, x):
        """iOS: f(x) = (1 − 1/(x·c/D + 1))·D — გაწელვა თითის გადაადგილებაზე ნაკლებია და D-ს უახლოვდება."""
        d, s = self._dim(), 1 if x >= 0 else -1
        return s * (1 - 1 / (abs(x) * self.RUBBER_C / d + 1)) * d

    def _unrubber(self, y):
        d, s = self._dim(), 1 if y >= 0 else -1
        y = min(abs(y), d * 0.999)
        return s * (1 / (1 - y / d) - 1) * d / self.RUBBER_C

    def _vis_from_raw(self, raw, mx):
        if raw < 0:
            return self._rubber(raw)
        return mx + self._rubber(raw - mx) if raw > mx else raw

    def _raw_from_vis(self, p, mx):
        if p < 0:
            return self._unrubber(p)
        return mx + self._unrubber(p - mx) if p > mx else p

    # ------------------------------------------------ შეყვანა
    def line_px(self):
        """რგოლის ერთი ნაბიჯი (delta 120) პიქსელებში."""
        if self._line is None:
            lines = 3
            if sys.platform == "win32":
                try:
                    import ctypes
                    n = ctypes.c_uint(3)
                    if ctypes.windll.user32.SystemParametersInfoW(0x0068, 0, ctypes.byref(n), 0):  # SPI_GETWHEELSCROLLLINES
                        lines = int(n.value)
                except Exception:
                    pass
            if not 1 <= lines <= 20:             # „მთელი გვერდი“ ან 0 — ჩვეულებრივი მნიშვნელობა
                lines = 3
            k = ud.load_settings().get("scroll_speed", 1.0)
            k = float(k) if isinstance(k, (int, float)) and 0.2 <= k <= 3 else 1.0
            self._line = lines * 100 / 3 * k
        return self._line

    def wheelEvent(self, e):
        e.accept()
        dy = e.angleDelta().y()
        if not dy:
            return
        now = time.perf_counter()
        # თაჩპადი მცირე ნაწილებს აგზავნის (არა 120-ის ჯერადს); მისი ნაკადის შიგნით 120-იც თაჩპადია
        touch = dy % 120 != 0 or now - self._fine_t < 0.25
        if touch:
            self._fine_t = now
        self.scroll_by(-dy / 120 * self.line_px(), smooth=not touch)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Wheel and obj is self.verticalScrollBar():
            self.wheelEvent(e)
            return True
        return super().eventFilter(obj, e)

    def scroll_by(self, px, smooth=True):
        now = time.perf_counter()
        SCROLL_T[0] = now
        mx = self._mx()
        if smooth:                                        # რგოლი
            if self.mode != "wheel":
                self.goal = min(max(0.0, self.p), float(mx)) if self.mode in (None, "back") else self.p
            g = self.goal + px
            if g < 0:                                     # კიდის მიღმა — რეზინით, მერე ბრუნდება
                g = self._rubber(min(0.0, self._unrubber(min(0.0, self.goal)) + px * 0.3))
            elif g > mx:
                g = mx + self._rubber(max(0.0, self._unrubber(max(0.0, self.goal - mx)) + px * 0.3))
            self.goal = min(max(self._snap(g), 0.0), float(mx)) if 0 <= g <= mx else g
            self.mode = "wheel"
        else:                                             # თაჩპადი
            if self.mode != "finger":
                self.raw = self._raw_from_vis(self.p, mx)
                self.v = 0.0
            self.raw += px
            self.p = self._vis_from_raw(self.raw, mx)
            self.mode = "finger"
        self._last_in = now
        self._run()

    def to_top(self):
        """მაშინვე თავში (ახალი შედეგი ჩაიწერა)."""
        self._stop()
        self.p = 0.0
        self._place()

    def scroll_to(self, y):
        self.goal = min(max(0.0, self._snap(y)), float(self._mx()))
        self.mode = "wheel"
        self._last_in = time.perf_counter() - 1
        self._run()

    def _sb_moved(self, value):
        if not self._own:                                 # ზოლის გადათრევა — პირდაპირ, ანიმაციის გარეშე
            self._stop()
            self.p = min(self._snap(value), float(self._mx()))
            body = self.widget()
            body.move(body.x(), -int(self.p))
            SCROLL_T[0] = time.perf_counter()

    def _sb_action(self, action):
        """ზოლის ცარიელ ადგილზე დაწკაპუნება / ისრები — რბილად, არა ნახტომით."""
        sb = self.verticalScrollBar()
        page = self.viewport().height() * 0.9
        step = {QAbstractSlider.SliderPageStepAdd.value: page, QAbstractSlider.SliderPageStepSub.value: -page,
                QAbstractSlider.SliderSingleStepAdd.value: self.ARROW,
                QAbstractSlider.SliderSingleStepSub.value: -self.ARROW}.get(int(action))
        if step is None:
            return
        base = self.goal if self.mode == "wheel" else self.p
        sb.setSliderPosition(sb.value())                  # Qt-ის ნახტომი გაუქმებულია
        self.scroll_to(base + step)

    # ------------------------------------------------ კადრი
    def _run(self):
        if not self._timer.isActive():
            self._t = time.perf_counter()
            self._stats = [0, 0.0, 0.0, 0.0]              # კადრები, ჯამი dt, max dt, ჯამი ხატვა
            self._layer_on()
            self._timer.start(0)

    def _layer_on(self):
        """შიგთავსი ერთხელ იხატება სურათად — მოძრაობისას მხოლოდ ის გადაადგილდება (მთელრიცხვიან მასშტაბზე არ სჭირდება)."""
        dpr = self.devicePixelRatioF()
        if not self.use_layer or self.grid() == 1:
            return
        if QApplication.mouseButtons() != Qt.NoButton and not self.verticalScrollBar().underMouse():
            return                  # შიგთავსში რაღაც გადაითრევა (განყოფილება) — სურათი მას „გააყინავდა“
        body = self.widget()
        pm = QPixmap(math.ceil(body.width() * dpr), math.ceil(body.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QColor(P.bg(self.color)))
        body.render(pm, QPoint(), QRegion(), QWidget.DrawChildren)
        if self._layer is None:
            self._layer = _ScrollLayer(self)
        self._layer.pm = pm
        self._layer.off = round(self.p * dpr)
        self._layer.setGeometry(self.viewport().rect())
        self._layer.show()
        self._layer.raise_()

    def _layer_off(self):
        if self._layer is not None and self._layer.isVisible():
            self._layer.hide()
            self._layer.pm = None

    def _stop(self):
        self._timer.stop()
        self.mode, self.v = None, 0.0
        self._layer_off()

    def _step(self, dt, now, mx):
        """ფიზიკის ერთი ნაბიჯი. False — მოძრაობა დასრულდა."""
        m = self.mode
        if m == "finger":
            if now - self._last_in < self.HOLD:
                return True
            if self.p < 0 or self.p > mx:                 # აშვებისას კიდის მიღმაა — ზამბარა აბრუნებს
                self.v = 0.0
                self.mode = m = "back"
            else:                                         # ≤2px-ით ბადეზე „ჩაჯდება“
                self.goal, self.v = min(self._snap(self.p), float(mx)), 0.0
                self.mode = m = "wheel"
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

    def _place(self):
        sb, body = self.verticalScrollBar(), self.widget()
        self._own = True
        sb.setValue(int(round(min(max(0.0, self.p), sb.maximum()))))
        self._own = False
        y = -int(round(self.p))
        if body.y() != y:                                 # კიდის მიღმა (რეზინა) — შიგთავსს თავად ვაადგილებთ
            body.move(body.x(), y)
        if self._layer is not None and self._layer.isVisible():
            self._layer.off = round(self.p * self.devicePixelRatioF())
            self._layer.update()

    def _frame(self):
        synced = dwm_flush()
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._t))
        self._t = SCROLL_T[0] = now
        going = self._step(dt, now, self._mx())
        self._place()
        QApplication.sendPostedEvents(self.window(), QEvent.UpdateRequest)     # დახატვა ახლავე, ამ კადრში
        if self._stats:
            st = self._stats
            st[0] += 1
            st[1] += dt
            st[2] = max(st[2], dt)
            st[3] += time.perf_counter() - now
        if going or self.mode is not None:
            self._timer.start(0 if synced and dt > 0.006 else 12)
        else:
            self._finished()

    def _finished(self):
        self._layer_off()
        st, self._stats = self._stats, None
        if st and st[0] >= 3:
            n = st[0]
            self.last_stats = (n, st[1] / n * 1000, st[2] * 1000, st[3] / n * 1000)
            try:
                path = os.path.join(ud.DATA_DIR, "scroll.log")
                if os.path.exists(path) and os.path.getsize(path) > 200_000:
                    os.replace(path, path + ".old")
                with open(path, "a", encoding="utf-8") as f:
                    f.write("%s qt frames=%d avg_dt=%.1fms max_dt=%.1fms paint=%.1fms\n"
                            % ((time.strftime("%H:%M:%S"),) + self.last_stats))
            except Exception:
                pass
        QTimer.singleShot(200, self._rehover)

    def _rehover(self):
        """გადახვევა დასრულდა — რაც ახლა კურსორის ქვეშაა, ის „აინთოს“."""
        if scrolling() or not self.isVisible():
            return
        hit = QApplication.widgetAt(QCursor.pos())
        for w in self.widget().findChildren(QWidget):
            fn = getattr(w, "rehover", None)
            if fn is not None:
                fn(w is hit)

    # ------------------------------------------------ ზომა / დამალვა
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._layer is not None and self._layer.isVisible():
            self._layer_on()                              # ზომა შეიცვალა — სურათი თავიდან
        if self.mode is None:
            self.p = float(self.verticalScrollBar().value())

    def hideEvent(self, e):
        super().hideEvent(e)
        if self.mode is not None:                         # სხვა ეკრანზე გადავიდა — მოძრაობა წყდება
            self._stop()
            self.p = min(max(0.0, self.p), float(self._mx()))
            self._place()


# ---------------------------------------------------------------- მინიშნება
class _Tip(QWidget):
    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.text = ""
        self.f = font(10)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._watch)

    def popup(self, owner, text, pos, below=False):
        """pos — წერტილი ეკრანზე. below=True: ღილაკის ქვეშ, ცენტრში (მაუსს არ მისდევს)."""
        self.text, self.owner = text, owner
        fm = QFontMetrics(self.f)
        br = fm.boundingRect(0, 0, 420, 2000, Qt.TextWordWrap, text)
        self.resize(br.width() + 20, br.height() + 12)
        scr = QApplication.screenAt(pos) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        if below:
            x = max(g.left(), min(pos.x() - self.width() // 2, g.right() - self.width()))
            y = pos.y() + 6
        else:
            x = max(g.left(), min(pos.x() + 10, g.right() - self.width()))
            y = pos.y() + 18
        if y + self.height() > g.bottom():
            y = pos.y() - self.height() - 8
        self.move(x, y)
        self.show()
        self.update()
        self.timer.start(150)

    def _watch(self):
        o = self.owner
        try:
            if not o.isVisible() or not o.rect().contains(o.mapFromGlobal(QCursor.pos())) \
                    or QApplication.mouseButtons() != Qt.NoButton:
                self.close_tip()
        except RuntimeError:                 # ვიჯეტი უკვე წაშლილია
            self.close_tip()

    def close_tip(self):
        self.timer.stop()
        self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        paint_card(p, self.rect(), 7, "#FFFFF0", "#D8D2A8")
        p.setFont(self.f)
        p.setPen(QColor(P.fg(P.TEXT, "#FFFFF0")))
        p.drawText(self.rect().adjusted(10, 6, -10, -6), Qt.TextWordWrap, self.text)
        p.end()


class _TipFilter(QObject):
    """ვიჯეტის `tip` ატრიბუტი → პროგრამის სტილის მინიშნება (Windows-ის ოთხკუთხა ყვითელის ნაცვლად).
    `tip_at(pos)` — თუ ერთ ვიჯეტში რამდენიმე ადგილს თავისი მინიშნება აქვს (ფილა)."""
    box = None

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.ToolTip and isinstance(obj, QWidget):
            if scrolling():
                return True
            at = getattr(obj, "tip_at", None)
            text = at(e.pos()) if at else getattr(obj, "tip", "")
            if text:
                if _TipFilter.box is None:
                    _TipFilter.box = _Tip()
                box = _TipFilter.box
                if at is None:
                    # ერთი ღილაკის მინიშნება — ღილაკის ქვეშ, ერთხელ; მოძრავი მაუსი მას არ ეხება (არ „ჭედავს“)
                    if box.isVisible() and box.owner is obj:
                        return True
                    box.popup(obj, text, obj.mapToGlobal(QPoint(obj.width() // 2, obj.height())), below=True)
                else:
                    box.popup(obj, text, e.globalPos())
                return True
        elif t in (QEvent.MouseButtonPress, QEvent.Wheel, QEvent.WindowDeactivate):
            if _TipFilter.box is not None and _TipFilter.box.isVisible():
                _TipFilter.box.close_tip()
        return False


def install_tooltips(app):
    app._tip_filter = _TipFilter(app)
    app.installEventFilter(app._tip_filter)


def elide(text, f, px):
    return QFontMetrics(f).elidedText(text, Qt.ElideRight, px)


def global_pos(w, x=0, y=0):
    return w.mapToGlobal(QPoint(x, y))
