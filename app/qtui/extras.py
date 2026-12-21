# -*- coding: utf-8 -*-
"""დოკუმენტის ეკრანების საერთო ელემენტები: ქვედა გაფრთხილებების ზოლი, დოკუმენტიდან ამოჭრილი სურათი,
„დაბრუნების“ რგოლი-უკუთვლა."""
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import icons
from . import palette as P
from .widgets import IconView, Label, ScrollArea, paint_card, rrect, scrolling
from .windows import CloseButton


# ---------------------------------------------------------------- გაფრთხილებები
class _BannerHead(QWidget):
    """სათაური — ფანჯარა მისით გადაიწევა."""

    def __init__(self, banner):
        super().__init__(banner)
        self.banner, self._d = banner, None
        self.setCursor(Qt.SizeAllCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._d = e.globalPosition().toPoint() - self.banner.pos()
            self._start = e.globalPosition().toPoint()
        e.accept()

    def mouseMoveEvent(self, e):
        if self._d is not None and not self.banner.collapsed:
            self.banner.drag_to(e.globalPosition().toPoint() - self._d)
        e.accept()

    def mouseReleaseEvent(self, e):
        d, self._d = self._d, None
        e.accept()
        if d is not None and self.banner.collapsed \
                and (e.globalPosition().toPoint() - self._start).manhattanLength() < 8:
            self.banner.expand()


class _FoldButton(CloseButton):
    """„ჩაკეცვა“ (ქვემოთ ისარი) — იგივე ქცევა, რაც ✕-ს."""

    def __init__(self, cmd, parent=None):
        super().__init__(cmd, parent)
        self.tip = "ჩაკეცვა"

    def paintEvent(self, e):
        p = QPainter(self)
        icons.draw(p, "down", 4, 4, 16, P.fg("#7A4B00" if self.hover else "#B0905A", "#FFF4D6"))
        p.end()


class BottomBanner(QWidget):
    """გაფრთხილებების ცალკე ფანჯარა: სამუშაო არის ქვედა მარჯვენა ნაწილში ნელა ამოცურდება (~0.65 წმ) და ისევე
    ჩადის. ბარათებს ზემოდან ედება და მათ ზომას/მოყვანილობას არ ცვლის (ადრე გამოჩენისას ფორმა პატარავდებოდა).
    სათაურით გადაიწევა, ✕ ხურავს; ბევრი გაფრთხილება შიგნით გადაიხვევა.
    HOLD წამში თავად იკეცება პატარა ზოლად „გაფრთხილება · N“ — დაწკაპუნებით ისევ იშლება (და ღია რჩება,
    სანამ „ჩაკეცვას“ ან ✕-ს არ დააჭერენ)."""
    BG, FG, EDGE = "#FFF4D6", "#7A4B00", "#E8C36A"
    WIDTH, MAX_BODY, MS = 640, 170, 650
    PAD, MARGIN = 8, 4                  # PAD — ჩრდილის ადგილი
    HOLD = 6000                         # მწმ — ამდენ ხანს ჩანს გაშლილი ახალი გაფრთხილება

    def __init__(self, host, host_layout=None):
        super().__init__(host)
        self.host = host
        self.text = ""
        self.shown = False
        self.vis = 0.0                  # 0 — ქვემოთ დამალული, 1 — ადგილზე
        self.src = self.dst = 0.0
        self.t0 = 0.0
        self.done = None
        self.drag_off = QPoint(0, 0)    # მომხმარებლის მიერ გადაწევა საწყისი ადგილიდან
        self.items = []
        self.collapsed = False
        self.hold = QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.timeout.connect(self._auto_collapse)
        v = QVBoxLayout(self)
        v.setContentsMargins(self.PAD + 12, self.PAD + 6, self.PAD + 6, self.PAD + 8)
        v.setSpacing(4)
        self.head = _BannerHead(self)
        h = QHBoxLayout(self.head)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        h.addWidget(IconView("warn", 16, self.FG, ctx=self.BG))
        self.title = Label("", self.FG, self.BG, bold=True)
        h.addWidget(self.title)
        h.addStretch(1)
        self.fold = _FoldButton(self.collapse)
        h.addWidget(self.fold)
        self.x = x = CloseButton(self.hide_banner)
        x.tip = "დახურვა"
        x.setCursor(Qt.PointingHandCursor)
        h.addWidget(x)
        v.addWidget(self.head)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(0, 0, 6, 0)
        self.rows.setSpacing(3)
        self.rows.addStretch(1)
        self.area = ScrollArea(body, self.BG)
        v.addWidget(self.area)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        host.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj, e):
        if obj is self.host and e.type() == QEvent.Resize and self.isVisible():
            self._fit()
            self._place()
        return False

    def set_lines(self, lines):
        for w in self.items:
            w.hide()
            self.rows.removeWidget(w)
            w.deleteLater()
        self.items = []
        for line in lines:
            lb = Label("•  " + line, self.FG, self.BG, wrap=True)
            self.rows.insertWidget(self.rows.count() - 1, lb)
            self.items.append(lb)
        self.title.setText(f"გაფრთხილება  ·  {len(lines)}" if len(lines) > 1 else "გაფრთხილება")

    def _fit(self):
        if self.collapsed:
            lay = self.head.layout()
            lay.invalidate()
            self.setFixedSize(lay.sizeHint().width() + 2 * self.PAD + 30,
                              self.head.sizeHint().height() + 2 * self.PAD + 14)
            return
        w = max(260, min(self.WIDTH, self.host.width() - 2 * self.MARGIN))
        text_w = w - 2 * self.PAD - 18 - 18
        body = 0
        for lb in self.items:
            lb.setFixedWidth(text_w)
            body += lb.heightForWidth(text_w) + 3
        area = max(20, min(self.MAX_BODY, body))
        self.area.setFixedHeight(area)
        self.setFixedSize(w, area + self.head.sizeHint().height() + 4 + 2 * self.PAD + 14)

    def _rest(self):
        x = self.host.width() - self.width() - self.MARGIN + self.drag_off.x()
        y = self.host.height() - self.height() - self.MARGIN + self.drag_off.y()
        x = max(0, min(x, self.host.width() - self.width()))
        y = max(0, min(y, self.host.height() - self.height()))
        return QPoint(x, y)

    def _place(self):
        r = self._rest()
        self.move(r.x(), r.y() + round((self.host.height() - r.y()) * (1 - self.vis)))

    def drag_to(self, pos):
        if self.timer.isActive():
            return
        base = QPoint(self.host.width() - self.width() - self.MARGIN, self.host.height() - self.height() - self.MARGIN)
        self.drag_off = pos - base
        p = self._rest()
        self.drag_off = p - base
        self.move(p)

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

    def _set_collapsed(self, on):
        self.collapsed = on
        self.area.setVisible(not on)
        self.fold.setVisible(not on)
        self.x.setVisible(not on)
        self.head.setCursor(Qt.PointingHandCursor if on else Qt.SizeAllCursor)
        self._fit()
        self._place()

    def _switch(self, on):
        """ჩადის ქვემოთ და ამოდის მეორე სახით (გაშლილი ↔ ჩაკეცილი)."""
        def swap():
            if self.shown:
                self._set_collapsed(on)
                self._go(1.0)
        self._go(0.0, swap)

    def collapse(self):
        self.hold.stop()
        if self.shown and not self.collapsed:
            self._switch(True)

    def _auto_collapse(self):
        if self.underMouse():             # კითხულობენ — ცოტა ხნით კიდევ ღია
            self.hold.start(2000)
        else:
            self.collapse()

    def expand(self):
        if self.shown and self.collapsed:
            self._switch(False)

    def show_lines(self, lines):
        text = "\n".join(lines)
        if text == self.text and self.shown and not self.timer.isActive():
            return
        # გაშლილად ჩანს მხოლოდ ნამდვილად ახალი გაფრთხილება. ხაზის გაქრობა (მომხმარებელმა გაასწორა) ზოლს თავიდან
        # არ აშლის — ადრე ყოველი შესწორება ჩაკეცილ ზოლს ისევ ხსნიდა
        old_lines = set(self.text.split("\n")) if self.text else set()
        fresh = not self.shown or bool(set(lines) - old_lines)
        self.shown = True
        if text != self.text:
            self.text = text
            self.set_lines(lines)
        if not self.isVisible():
            self.vis = 0.0
        self.show()
        self.raise_()
        if fresh:
            self._set_collapsed(False)
            self.hold.start(self.HOLD)
        else:
            self._fit()
        self.area.to_top()
        self._place()
        self._go(1.0)

    def hide_banner(self):
        if not self.shown:
            return
        self.shown = False
        self.hold.stop()

        def gone():
            if not self.shown:
                self.hide()
                self.text = ""
                self.set_lines([])
        self._go(0.0, gone)

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()

    def wheelEvent(self, e):
        e.accept()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        p.setBrush(Qt.NoBrush)
        base = 40 if P.is_dark() else 22
        for i in range(1, self.PAD):
            a = round(base * (1 - i / self.PAD) ** 2)
            p.setPen(QPen(QColor(0, 0, 0, a), 1.4))
            p.drawPath(rrect(r.adjusted(-i, -i + 2, i, i + 2), 10 + i))
        p.fillPath(rrect(r, 10), QColor(P.bg(self.BG)))
        p.setPen(QPen(QColor(P.bg(self.EDGE)), 1.2))
        p.drawPath(rrect(r, 10))
        p.end()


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
    CAPTION = "თარიღი ხელშეკრულებაში / ოქმში (შესადარებლად)"

    def __init__(self, host, row_widget, used_fn):
        super().__init__(host)
        self.host, self.row, self.used_fn = host, row_widget, used_fn
        self.big = None
        self.pop = None
        self.top_fn = None              # სად მთავრდება ზემოთ მდგომი ელემენტი (სურათი მას არ უნდა დააფაროს)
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
        top = self.top_fn() if self.top_fn else 0
        self.move(end.x() - self.width() - 2, max(top, end.y() - self.height()))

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
