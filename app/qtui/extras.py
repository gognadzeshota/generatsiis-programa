# -*- coding: utf-8 -*-
"""დოკუმენტის ეკრანების საერთო ელემენტები: ქვედა გაფრთხილებების ზოლი, დოკუმენტიდან ამოჭრილი სურათი,
„დაბრუნების“ რგოლი-უკუთვლა."""
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import icons
from . import palette as P
from .widgets import IconView, Label, paint_card, rrect, scrolling
from .windows import CloseButton


# ---------------------------------------------------------------- გაფრთხილებები
class _Banner(QWidget):
    BG, FG = "#FFF4D6", "#7A4B00"

    def __init__(self, on_close, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 8, 8)
        h.setSpacing(8)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        h.addLayout(self.rows, 1)
        self.x = CloseButton(on_close)
        self.x.tip = "დახურვა"
        h.addWidget(self.x, 0, Qt.AlignTop)
        self.items = []

    def set_lines(self, lines):
        for w in self.items:
            w.hide()
            self.rows.removeWidget(w)
            w.deleteLater()
        self.items = []
        for line in lines:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            h.addWidget(IconView("warn", 15, self.FG, ctx=self.BG), 0, Qt.AlignTop)
            h.addWidget(Label(line, self.FG, self.BG, wrap=True), 1)
            self.rows.addWidget(row)
            self.items.append(row)

    def height_for(self, width):
        text_w = max(100, width - 12 - 8 - 8 - self.x.width() - 15 - 8)
        h = 0
        for row in self.items:
            lb = row.layout().itemAt(1).widget()
            h += max(18, lb.heightForWidth(text_w)) + 2
        return h + 16

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 10), QColor(P.bg(self.BG)))
        p.end()


class BottomBanner(QWidget):
    """სამუშაო არის ქვედა ნაწილში ნელა ამოცურდება (~0.65 წმ) და ისევე ჩადის. გადახვევის არე ზოლის ზომით
    მხოლოდ მოძრაობის ბოლოს მცირდება, რომ ბოლო ველებამდე ჩასვლა შეიძლებოდეს."""
    GAP, MAX_H, MS = 10, 220, 650

    def __init__(self, host, host_layout):
        super().__init__(host)
        self.host, self.host_layout = host, host_layout
        self.banner = _Banner(self.hide_banner, self)
        self.text = ""
        self.shown = False
        self.vis = 0.0
        self.src = self.dst = 0.0
        self.t0 = 0.0
        self.done = None
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        host.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj, e):
        if obj is self.host and e.type() == QEvent.Resize and self.isVisible():
            self._place()
        return False

    def _height(self):
        return self.banner.height_for(self.host.width()) + self.GAP

    def _place(self):
        h = self._height()
        self.setGeometry(0, self.host.height() - int(round(self.vis)), self.host.width(), h)
        self.banner.setGeometry(0, self.GAP, self.host.width(), h - self.GAP)

    def _pad(self, h):
        self.host_layout.setContentsMargins(0, 0, 0, h)

    def _go(self, dst, done=None):
        self.src, self.dst, self.done = self.vis, dst, done
        self.t0 = time.perf_counter()
        self.timer.start(10)

    def _tick(self):
        t = min(1.0, (time.perf_counter() - self.t0) * 1000 / self.MS)
        e = t * t * t * (t * (6 * t - 15) + 10)              # smootherstep
        self.vis = self.src + (self.dst - self.src) * e
        self._place()
        if t >= 1:
            self.timer.stop()
            cb, self.done = self.done, None
            if cb:
                cb()

    def show_lines(self, lines):
        text = "\n".join(lines)
        if text == self.text and self.shown and not self.timer.isActive():
            return
        self.shown = True
        if text != self.text:
            self.text = text
            self.banner.set_lines(lines)
        if not self.isVisible():
            self.vis = 0.0
        self.show()
        self.raise_()
        self._place()
        target = min(self.MAX_H, self._height())
        self._go(target, lambda: self._pad(target))

    def hide_banner(self):
        if not self.shown:
            return
        self.shown = False

        def gone():
            if not self.shown:
                self._pad(0)
                self.hide()
                self.text = ""
                self.banner.set_lines([])
        self._go(0.0, gone)


# ---------------------------------------------------------------- ამოჭრილი სურათი
def pil_pixmap(img):
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    q = QImage(data, rgb.width, rgb.height, 3 * rgb.width, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(q)


class _Picture(QWidget):
    """სურათი გლუვი მომრგვალებით და 1px ჩარჩოთი. პიქსელები სრული გარჩევადობით ინახება — 125%-ზეც მკვეთრია."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pm = None

    def set_image(self, img, max_w, max_h):
        k = min(1.0, max_w / img.width, max_h / img.height)
        self.pm = pil_pixmap(img)
        self.setFixedSize(max(1, round(img.width * k)) + 2, max(1, round(img.height * k)) + 2)
        self.update()

    def paintEvent(self, e):
        if self.pm is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.save()
        p.setClipPath(rrect(r, 8))
        p.drawPixmap(r.adjusted(0.5, 0.5, -0.5, -0.5), self.pm, QRectF(self.pm.rect()))
        p.restore()
        p.setPen(QPen(QColor(P.bg(P.BORDER)), 1))
        p.drawPath(rrect(r, 8))
        p.end()


class _BigCrop(QWidget):
    def __init__(self, img, caption):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        v = QVBoxLayout(self)
        v.setContentsMargins(9, 7, 9, 9)
        v.setSpacing(4)
        v.addWidget(Label(caption, P.MUTED, pt=9))
        pic = _Picture()
        pic.set_image(img, 480, 180)
        v.addWidget(pic)
        self.adjustSize()

    def paintEvent(self, e):
        p = QPainter(self)
        paint_card(p, self.rect(), 8, P.CARD, P.BORDER)
        p.end()


class SideCrop(_Picture):
    """ხელშეკრულებაში კალმით ჩაწერილი თარიღის სურათი — ველის გვერდით, სტრიქონის ცარიელ ნაწილში (განლაგება
    არ იცვლება). მაუსის მიტანისას დიდი ვერსია ამოხტება."""
    H = 54
    CAPTION = "ხელშეკრულებაში ხელით ჩაწერილი თარიღი (შესადარებლად)"

    def __init__(self, host, row_widget, used_fn):
        super().__init__(host)
        self.host, self.row, self.used_fn = host, row_widget, used_fn
        self.big = None
        self.pop = None
        host.installEventFilter(self)
        self.setCursor(Qt.PointingHandCursor)
        self.hide()

    def show_crop(self, img):
        # თეთრი კიდეები იჭრება — პატარა სურათში ხელნაწერი ციფრები მაქსიმალურად დიდი ჩანს
        box = img.convert("L").point(lambda v: 255 if v < 150 else 0).getbbox()
        if box:
            m = 6
            img = img.crop((max(0, box[0] - m), max(0, box[1] - m), min(img.width, box[2] + m),
                            min(img.height, box[3] + m)))
        self.big = img
        self.show()
        self.raise_()
        self._place()

    def _place(self):
        if self.big is None:
            return
        room = max(80, min(300, self.row.width() - self.used_fn() - 24))
        self.set_image(self.big, room, self.H)
        end = self.row.mapTo(self.host, QPoint(self.row.width(), self.row.height()))
        self.move(end.x() - self.width() - 2, end.y() - self.height())

    def eventFilter(self, obj, e):
        if obj is self.host and e.type() in (QEvent.Resize, QEvent.LayoutRequest) and self.isVisible():
            QTimer.singleShot(0, self._place)
        return False

    def clear(self):
        self._close_pop()
        self.big = None
        self.pm = None
        self.hide()

    def _close_pop(self):
        if self.pop is not None:
            self.pop.hide()
            self.pop.deleteLater()
            self.pop = None

    def enterEvent(self, e):
        if self.big is None or scrolling():
            return
        self._close_pop()
        self.pop = _BigCrop(self.big, self.CAPTION)
        g = self.mapToGlobal(QPoint(self.width(), self.height() + 6))
        self.pop.move(max(0, g.x() - self.pop.width()), g.y())
        self.pop.show()

    def leaveEvent(self, e):
        self._close_pop()

    def hideEvent(self, e):
        self._close_pop()


Picture = _Picture


# ---------------------------------------------------------------- „დაბრუნება“
class UndoRing(QWidget):
    """პატარა ხატულა წარწერის გარეშე; გარშემო რგოლი, რომელიც უკუთვლით ილევა. anchor-ის ცენტრზე დგას."""
    SIZE = 30

    def __init__(self, parent, anchor, secs, on_undo, on_expire, tip="დაბრუნება", total=None,
                 colors=("#4A6488", "#E3EDFF", "#FFFFFF")):
        """anchor=None — ადგილს განლაგება განსაზღვრავს; total — სრული ვადა (თუ რგოლი შუიდან გრძელდება);
        colors — (რგოლის ფონი, რკალი, ხატულა); საწყისი ფერები მუქი სათაურის ზოლისაა."""
        super().__init__(parent)
        self.anchor, self.secs, self.on_undo, self.on_expire = anchor, secs, on_undo, on_expire
        self.total = total or secs
        self.colors = colors
        self.tip = tip
        self.alpha = 0.0
        self.t0 = time.perf_counter()
        self.done = False
        self._down = False
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.PointingHandCursor)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(30)
        self._place()
        self.show()
        self.raise_()

    def _place(self):
        if self.anchor is None:
            return
        c = self.anchor.geometry().center()
        self.move(c.x() - self.SIZE // 2, c.y() - self.SIZE // 2 + 1)

    def set_alpha(self, a):
        self.alpha = a
        self.update()

    def left(self):
        return max(0.0, self.secs - (time.perf_counter() - self.t0))

    def _tick(self):
        self._place()
        self.update()
        if not self.done and self.left() <= 0:
            self.done = True
            self.on_expire()

    def mousePressEvent(self, e):
        self._down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self._down = self._down, False
        e.accept()
        if down and not self.done and self.rect().contains(e.position().toPoint()):
            self.done = True
            self.on_undo()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        track, arc, ink = self.colors
        p.setPen(QPen(QColor(track), 2.2))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(arc), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 90 * 16, -int(360 * 16 * self.left() / self.total))
        s = self.SIZE // 2
        icons.draw(p, "undo", (self.SIZE - s) / 2, (self.SIZE - s) / 2, s, ink)
        p.end()


# ---------------------------------------------------------------- მოსანიშნი კვადრატი
class RCheck(QWidget):
    """მომრგვალებული კვადრატი: მონიშნული — მწვანე, თეთრი ✓-ით. command(ახალი მნიშვნელობა)."""
    SIZE = 22

    def __init__(self, value, command=None, color=P.GREEN, parent=None):
        super().__init__(parent)
        self.value, self.command, self.color = bool(value), command, color
        self.tip = ""
        self._hover = self._down = False
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.PointingHandCursor)

    def set_value(self, value):
        self.value = bool(value)
        self.update()

    def flip(self):
        self.set_value(not self.value)
        if self.command:
            self.command(self.value)

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        self._down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self._down = self._down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            self.flip()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = self.SIZE
        r = QRectF(1, 1, n - 2, n - 2)
        if self.value:
            fill = P.mix(self.color, "#000000", 0.1) if self._hover else self.color
            p.fillPath(rrect(r, 6), QColor(P.bg(fill)))
            p.setPen(QPen(QColor("#FFFFFF"), 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(6.2, 11.4), QPointF(9.6, 14.8), QPointF(15.8, 7.6)])
        else:
            p.fillPath(rrect(r, 6), QColor(P.bg("#FFFFFF")))
            p.setPen(QPen(QColor(P.bg(self.color if self._hover else "#9AA9BC")), 1.7))
            p.drawPath(rrect(r.adjusted(0.5, 0.5, -0.5, -0.5), 6))
        p.end()
