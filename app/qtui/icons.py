# -*- coding: utf-8 -*-
"""ხატულები Qt-ზე: icons.py-ის SHAPES (24×24 ბადე) პირდაპირ QPainter-ით, ვექტორულად.

Tk-ში ხატულა PIL-ით დიდად იხატებოდა და მცირდებოდა (რასტრი — 125%-ზე ბუნდოვანი). აქ ხაზები ეკრანის ნამდვილ
გარჩევადობაზე იხატება."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

import icons as shapes          # ფორმების მონაცემები — საერთო Tk ვერსიასთან

# მხოლოდ Qt ინტერფეისის ხატულები (icons.py საერთოა Tk ვერსიასთან — მას არ ვცვლით)
OWN = {
    # „მთავარი“ — სახლი: სახურავი, კედლები, კარი; იმავე ბადეზე და სისქით, როგორც დანარჩენი
    "home": [
        ("path", [(3, 11), (12, 3.6), (21, 11)], [0, 1.8, 0], False),
        ("path", [(5.5, 9.6), (5.5, 20.2), (18.5, 20.2), (18.5, 9.6)], [0, 2.2, 2.2, 0], False),
        ("path", [(9.8, 20.2), (9.8, 14.4), (14.2, 14.4), (14.2, 20.2)], [0, 1.2, 1.2, 0], False),
    ],
    # ძებნის ზოლი: წინა / შემდეგი
    "up": [("path", [(6, 15), (12, 9), (18, 15)], [0, 1.2, 0], False)],
    "down": [("path", [(6, 9), (12, 15), (18, 9)], [0, 1.2, 0], False)],
}

_paths = {}


def _path(name, i, el):
    key = (name, i)
    p = _paths.get(key)
    if p is None:
        pts = shapes._rounded(el[1], el[2], el[3])
        p = QPainterPath(QPointF(*pts[0]))
        for q in pts[1:]:
            p.lineTo(QPointF(*q))
        _paths[key] = p
    return p


def draw(painter, name, x, y, size, color, stroke=shapes.STROKE):
    """ხატულა (x, y) კუთხიდან, size×size ზომაში. color — უკვე საბოლოო (რეჟიმის მიხედვით ნათარგმნი) ფერი."""
    name = shapes.EMOJI.get(name, name)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(x, y)
    painter.scale(size / 24.0, size / 24.0)
    col = QColor(color)
    pen = QPen(col, stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    for i, el in enumerate(OWN.get(name) or shapes.SHAPES[name]):
        if el[0] == "fill":
            (cx, cy), r = el[1], el[2]
            painter.setPen(Qt.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
            continue
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        if el[0] == "circle":
            (cx, cy), r = el[1], el[2]
            painter.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        else:
            painter.drawPath(_path(name, i, el))
    painter.restore()


def pixmap(name, size, color, dpr=2.0, stroke=shapes.STROKE):
    """სურათად (იქ, სადაც Qt-ს QPixmap სჭირდება)."""
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    draw(p, name, 0, 0, size, color, stroke)
    p.end()
    return pm
