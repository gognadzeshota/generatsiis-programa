# -*- coding: utf-8 -*-
"""ფილები: მთავარი ეკრანის დიდი ფილა, ეტაპების ზოლის პატარა ფილა, ცარიელი ადგილი.

თითო ფილა ერთი ვიჯეტია საკუთარი დახატვით (Tk-ში ~10 ცალკე ფანჯარა იყო). ჩრდილის გარეშე."""
import math

from PySide6.QtCore import QEasingCurve, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import icons
from . import palette as P
from .stages import STAGES
from .widgets import font, paint_card, rrect, scrolling

TILE_W, TILE_H = 276, 262


class LiftTile(QWidget):
    """მაუსის მიტანისას ამოიწევა და ჩარჩო ფილის ფერს იღებს, დაჭერისას ოდნავ „ჩაიწევა“. მოქმედებს მხოლოდ მაშინ,
    თუ დაჭერაც და აშვებაც ფილაზეა."""

    backdrop = None           # ფილის უკან ფონი; მითითებისას ფილის სახე ერთხელ იხატება და ინახება (გადახვევისთვის)

    def __init__(self, w, h, lift, color, cmd=None, selected=False, radius=12, parent=None):
        super().__init__(parent)
        self._face = (None, None)
        self.w_, self.h_, self.lift, self.color, self.cmd = w, h, lift, color, cmd
        self.selected, self.radius = selected, radius
        self.up = 0.0
        self.hover = self.down = False
        self.setFixedSize(w + 9, h + lift + 8)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(110)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_up)
        if cmd:
            self.setCursor(Qt.PointingHandCursor)

    def _set_up(self, v):
        self.up = v
        self.update()

    def _go(self):
        if not self.cmd:
            return
        to = max(1, self.lift // 3) if self.down else (self.lift if self.hover else 0)
        self._anim.stop()
        self._anim.setStartValue(float(self.up))
        self._anim.setEndValue(float(to))
        self._anim.start()
        self.update()

    def rest(self):
        self.hover = self.down = False
        self._anim.stop()
        self.up = 0.0
        self.update()

    def hideEvent(self, e):
        self.rest()                       # სხვა ეკრანზე გადასვლისას ფილა ამოწეული არ უნდა დარჩეს

    def enterEvent(self, e):
        if not scrolling():              # გადახვევისას ფილები კურსორის ქვეშ ჩარბის — არ აიწიოს
            self.hover = True
            self._go()

    def rehover(self, inside):
        if inside != self.hover:
            self.hover = inside
            self._go()

    def leaveEvent(self, e):
        self.hover = False
        self._go()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.down = True
            self._go()
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self.down = self.down, False
        inside = self.rect().contains(e.position().toPoint())
        self.hover = inside
        self._go()
        e.accept()
        if down and inside and self.cmd and e.button() == Qt.LeftButton:
            self.cmd()

    def outer_rect(self):
        return QRectF(2, self.lift - self.up, self.w_ + 2, self.h_ + 2)

    def paintEvent(self, e):
        p = QPainter(self)
        r = self.outer_rect()
        active = bool(self.cmd) and (self.hover or self.down)
        border = self.color if (active or self.selected) else P.BORDER
        if self.backdrop is None:
            self._paint_face(p, r, border)
        else:
            p.drawPixmap(r.topLeft(), self._face_pixmap(r, border))
        p.end()

    def _face_pixmap(self, r, border):
        """ფილის სახე სურათად (მხოლოდ რეჟიმის/ჩარჩოს/მასშტაბის შეცვლისას იხატება თავიდან). 125%-ზე Qt გადახვევისას
        მთელ ხილულ არეს ხატავს — ფილების ტექსტი/ხატულები ყოველ კადრზე თავიდან ნელი იყო."""
        dpr = self.devicePixelRatioF()
        key = (P.is_dark(), border, dpr)
        if self._face[0] != key:
            pm = QPixmap(math.ceil(r.width() * dpr) + 1, math.ceil(r.height() * dpr) + 1)
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor(P.bg(self.backdrop)))      # გაუმჭვირვალე — ტექსტი ისეთივე მკვეთრია, როგორც პირდაპირ
            q = QPainter(pm)
            self._paint_face(q, QRectF(0, 0, r.width(), r.height()), border)
            q.end()
            self._face = (key, pm)
        return self._face[1]

    def _paint_face(self, p, r, border):
        p.setRenderHint(QPainter.Antialiasing)
        path = rrect(r.adjusted(0.5, 0.5, -0.5, -0.5), self.radius)
        p.fillPath(path, QColor(P.bg(self.fill())))
        p.save()
        p.setClipPath(path)
        p.translate(r.x() + 1, r.y() + 1)
        self.paint_content(p, self.w_, self.h_)
        p.restore()
        p.setPen(QPen(QColor(P.bg(border)), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def fill(self):
        return P.CARD

    def paint_content(self, p, w, h):
        raise NotImplementedError


class HomeTile(LiftTile):
    """ფერადი ზოლი, ხატულა, სათაური, თემატიკა/ადრესატი. მთელი ფილა დასაწკაპუნებელია."""

    backdrop = P.CARD

    def __init__(self, key, cmd, parent=None):
        self.icon, self.title, self.topic, self.addressee, color = STAGES[key]
        super().__init__(TILE_W, TILE_H, 6, color, cmd, parent=parent)
        self._tips = []                   # [(ადგილი, ტექსტი)] — ხატულების მინიშნებები

    def tip_at(self, pos):
        for rect, text in self._tips:
            if rect.translated(0, -int(self.up)).contains(pos):
                return text
        return ""

    def paint_content(self, p, w, h):
        col = self.color
        p.fillRect(QRectF(-1, -1, w + 2, 8), QColor(P.bg(col)))
        y = 7 + 18
        icons.draw(p, self.icon, (w - 46) / 2, y, 46, P.fg(col, P.CARD))
        y += 46 + 6
        f = font(17, True)
        th = QFontMetrics(f).height()
        p.setFont(f)
        p.setPen(QColor(P.fg(col, P.CARD)))
        p.drawText(QRectF(0, y, w, th), Qt.AlignCenter, self.title)
        y += th + 10
        small = font(9)
        fm = QFontMetrics(small)
        rows = [("topic", "თემატიკა", self.topic)]
        if self.addressee:
            rows.append((self.addressee[0], "ადრესატი", self.addressee[1]))
        tips = []
        for j, (ic, tip, val) in enumerate(rows):
            if j:
                y += 7
                p.fillRect(QRectF(20, y, w - 40, 1), QColor(P.bg(P.BORDER)))
                y += 8
            y += 3
            icons.draw(p, ic, 20, y + 1, 18, P.fg(col, P.CARD))
            tips.append((QRect(23, int(self.lift + y + 1), 18, 20), tip))
            tw = w - 40 - 26
            br = fm.boundingRect(0, 0, tw, 400, Qt.TextWordWrap, val)
            p.setFont(small)
            p.setPen(QColor(P.fg(P.MUTED, P.CARD)))
            p.drawText(QRectF(46, y, tw, br.height()), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, val)
            y += max(20, br.height())
        self._tips = tips


class NavTile(LiftTile):
    """ეტაპების ზოლის პატარა ფილა. მიმდინარე ეტაპი — მთლიანად თავის ფერში."""

    def __init__(self, key, cmd, current=False, parent=None):
        self.icon, self.title, self.topic, _addr, color = STAGES[key]
        super().__init__(350, 52, 3, color, None if current else cmd, selected=current, radius=8, parent=parent)
        self.current = current

    def fill(self):
        return self.color if self.current else P.CARD

    def paint_content(self, p, w, h):
        col, cur = self.color, self.current
        p.fillRect(QRectF(-1, -1, w + 2, 5), QColor(P.bg(P.mix(col, "#000000", 0.25) if cur else col)))
        bg = self.fill()
        icons.draw(p, self.icon, 12, 4 + (h - 4 - 22) / 2, 22, P.fg("#FFFFFF" if cur else col, bg))
        tf, sf = font(10, True), font(8)
        a, b = QFontMetrics(tf).height(), QFontMetrics(sf).height()
        y = 4 + (h - 4 - a - b) / 2
        p.setFont(tf)
        p.setPen(QColor(P.fg("#FFFFFF" if cur else col, bg)))
        p.drawText(QRectF(44, y, w - 52, a), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(sf)
        p.setPen(QColor(P.fg("#F1F4FA" if cur else P.MUTED, bg)))
        p.drawText(QRectF(44, y + a, w - 52, b), Qt.AlignLeft | Qt.AlignVCenter, self.topic)


class GhostTile(QWidget):
    """ცარიელი ფილის ადგილი: წყვეტილი ჩარჩო ფილის ზომით, რბილ წრეში „+“ და წარწერა."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(TILE_W + 9, TILE_H + 6 + 8)

    def mousePressEvent(self, e):
        e.accept()                        # ცარიელი ადგილით განყოფილება არ გადაითრევა

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        r = QRectF(2, 6, w - 9, h - 8)
        path = rrect(r, 12)
        p.fillPath(path, QColor(P.bg("#F7F9FC")))
        pen = QPen(QColor(P.bg("#C3CEDD")), 1.4)
        pen.setDashPattern([6, 4.5])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        cx, cy = r.center().x(), r.center().y() - 14
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P.bg("#E6EEFB")))
        p.drawEllipse(QRectF(cx - 17, cy - 17, 34, 34))
        icons.draw(p, "plus", cx - 9, cy - 9, 18, P.fg(P.BLUE, "#E6EEFB"))
        p.setFont(font(9))
        p.setPen(QColor(P.fg("#8A97A8", "#F7F9FC")))
        p.drawText(QRectF(r.x(), cy + 24, r.width(), 22), Qt.AlignCenter, "ახალი დოკუმენტი — მალე")
        p.end()


__all__ = ["HomeTile", "NavTile", "GhostTile", "LiftTile", "TILE_W", "TILE_H", "paint_card"]
